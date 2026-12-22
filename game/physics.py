"""Movement, gravity and collisions."""
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from . import config as C

Rect = Tuple[float, float, float, float]  # x, y, w, h


LAND_TOLERANCE = 6.0


def rect_overlap(a: Rect, b: Rect) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def point_in_rect(px: float, py: float, r: Rect) -> bool:
    return r[0] <= px <= r[0] + r[2] and r[1] <= py <= r[1] + r[3]


@dataclass
class Surface:
    """A one-way walkable poly-line."""
    id: str
    pts: List[Tuple[float, float]]
    droppable: bool = False
    enabled_if: Optional[str] = None     # flag expression, evaluated by the level
    enabled: bool = True
    # Moving platforms re-use this interface:
    moving = False

    @property
    def x0(self):
        return self.pts[0][0]

    @property
    def x1(self):
        return self.pts[-1][0]

    def y_at(self, x: float) -> Optional[float]:
        pts = self.pts
        if x < pts[0][0] or x > pts[-1][0]:
            return None
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            if xa <= x <= xb:
                if xb == xa:
                    return ya
                return ya + (yb - ya) * (x - xa) / (xb - xa)
        return pts[-1][1]

    def dx_dy(self):
        return 0.0, 0.0


@dataclass
class Wall:
    id: str
    rect: Rect
    enabled_if: Optional[str] = None
    enabled: bool = True
    message: str = ""        # shown by Nir when the player pushes against it
    stop: bool = False


@dataclass
class Body:
    """Physical state of the player."""
    x: float = 0.0
    y: float = 0.0               # feet
    vx: float = 0.0
    vy: float = 0.0
    w: float = C.PLAYER_W
    h: float = C.PLAYER_H
    grounded: bool = False
    support: Optional[object] = None
    facing: int = 1
    coyote: float = 0.0
    jump_buffer: float = 0.0
    ignore_id: Optional[str] = None
    ignore_timer: float = 0.0
    control_lock: float = 0.0
    climbing: bool = False
    # events (cleared by the owner every frame)
    landed_speed: float = 0.0
    jumped: bool = False
    hit_wall: Optional[Wall] = None
    air_time: float = 0.0
    last_support_id: Optional[str] = None

    def hitbox(self) -> Rect:
        return (self.x - self.w / 2, self.y - self.h, self.w, self.h)

    def place(self, x: float, y: float):
        self.x, self.y = x, y
        self.vx = self.vy = 0.0
        self.grounded = False
        self.support = None
        self.coyote = 0.0
        self.jump_buffer = 0.0
        self.control_lock = 0.0
        self.air_time = 0.0


@dataclass
class Intent:
    """What the player wants this tick (filled from the keyboard)."""
    move: int = 0
    jump_pressed: bool = False     # edge: pressed since last tick
    jump_held: bool = False
    down_held: bool = False
    climb: int = 0                 # -1 up, +1 down, 0 none (only used near ladders)


@dataclass
class PhysicsWorld:
    surfaces: Sequence[Surface] = field(default_factory=list)
    walls: Sequence[Wall] = field(default_factory=list)
    platforms: Sequence[object] = field(default_factory=list)
    ladders: Sequence[Rect] = field(default_factory=list)     # x, top, w, h
    min_x: float = 0.0
    max_x: float = 1e9
    kill_y: float = 1e9

    def active_surfaces(self):
        return [s for s in self.surfaces if s.enabled] + [p for p in self.platforms if p.solid]

    def active_walls(self):
        return [w for w in self.walls if w.enabled]


def _ladder_span(b: Body, world: PhysicsWorld) -> Optional[Rect]:
    """The ladder whose column holds the body's centre and whose span covers its feet."""
    for lad in world.ladders:
        x, top, w, h = lad
        if x - 6 <= b.x <= x + w + 6 and top - 6 <= b.y <= top + h + 6:
            return lad
    return None


def _climb(b: Body, inp: Intent, lad: Rect, dt: float) -> bool:
    """Move along a ladder."""
    x, top, w, h = lad
    b.x = x + w / 2
    b.vx = b.vy = 0.0
    b.grounded = False
    b.support = None
    b.coyote = 0.0
    b.y = max(top, min(top + h, b.y + inp.climb * C.CLIMB_SPEED * dt))
    if (b.y <= top and inp.climb < 0) or (b.y >= top + h and inp.climb > 0):
        return False
    return True


def _approach(v: float, target: float, delta: float) -> float:
    if v < target:
        return min(v + delta, target)
    return max(v - delta, target)


def step(b: Body, inp: Intent, world: PhysicsWorld, dt: float) -> None:
    """Advance the body by dt seconds."""
    # Timers
    b.coyote = max(0.0, b.coyote - dt)
    b.jump_buffer = max(0.0, b.jump_buffer - dt)
    b.control_lock = max(0.0, b.control_lock - dt)
    if b.ignore_timer > 0:
        b.ignore_timer -= dt
        if b.ignore_timer <= 0:
            b.ignore_id = None
    if inp.jump_pressed:
        b.jump_buffer = C.JUMP_BUFFER

    # Ride the platform we are standing on
    if b.grounded and b.support is not None and getattr(b.support, "moving", False):
        ty = b.support.y_at(b.x)
        if ty is not None:
            b.y = ty
            ddx, _ = b.support.dx_dy()
            b.x += ddx

    # Ladders
    if world.ladders:
        lad = _ladder_span(b, world)
        if b.climbing:
            if lad is None or inp.move != 0:
                b.climbing = False
            elif inp.jump_pressed:
                b.climbing = False           # jump off the ladder
                b.jump_buffer = 0.0
                b.vy = C.JUMP_VELOCITY
                b.jumped = True
            elif _climb(b, inp, lad, dt):
                return
            else:
                b.climbing = False           # at the top or bottom: land on it
        elif lad is not None and inp.climb != 0 and inp.move == 0:
            b.climbing = True                # grab the ladder (suppresses a jump this tick)
            b.jump_buffer = 0.0
            if _climb(b, inp, lad, dt):
                return
            b.climbing = False

    # Horizontal movement
    move = 0 if b.control_lock > 0 else inp.move
    accel = C.GROUND_ACCEL if b.grounded else C.AIR_ACCEL
    if move != 0:
        b.vx = _approach(b.vx, move * C.MOVE_SPEED, accel * dt)
        b.facing = move
    else:
        b.vx = _approach(b.vx, 0.0, (C.GROUND_FRICTION if b.grounded else C.AIR_ACCEL * 0.5) * dt)

    prev_x = b.x
    b.x += b.vx * dt
    b.x = max(world.min_x, min(world.max_x, b.x))
    b.hit_wall = None
    for wall in world.active_walls():
        hb = b.hitbox()
        if rect_overlap(hb, wall.rect):
            if wall.stop:
                b.x = prev_x
                b.vx = 0.0
                b.hit_wall = wall
                continue
            wx, wy, ww, wh = wall.rect
            left, right = b.x - b.w / 2, b.x + b.w / 2
            prev_left, prev_right = prev_x - b.w / 2, prev_x + b.w / 2
            if prev_right <= wx + 0.5 or (prev_x < wx + ww / 2 and prev_left < wx):
                b.x = wx - b.w / 2
            elif prev_left >= wx + ww - 0.5 or prev_x >= wx + ww / 2:
                b.x = wx + ww + b.w / 2
            else:
                b.x = prev_x
            b.vx = 0.0
            b.hit_wall = wall

    # Jumping
    can_jump = b.grounded or b.coyote > 0
    if b.jump_buffer > 0 and can_jump and b.control_lock <= 0:
        if (inp.down_held and b.grounded and b.support is not None
                and getattr(b.support, "droppable", False)):
            b.ignore_id = b.support.id
            b.ignore_timer = C.DROP_IGNORE_TIME
            b.grounded = False
            b.support = None
            b.vy = 80.0
            b.coyote = 0.0
        else:
            b.vy = C.JUMP_VELOCITY
            b.grounded = False
            b.support = None
            b.coyote = 0.0
            b.jumped = True
        b.jump_buffer = 0.0
    if b.vy < C.JUMP_CUT_VELOCITY and not inp.jump_held and not b.grounded:
        b.vy = C.JUMP_CUT_VELOCITY


    prev_y = b.y
    was_grounded = b.grounded
    if not was_grounded:
        b.vy = min(C.MAX_FALL_SPEED, b.vy + C.GRAVITY * dt)
        b.air_time += dt
    new_y = prev_y + (0.0 if was_grounded else b.vy * dt)

    found = None
    found_y = None
    if b.vy >= 0.0:
        for s in world.active_surfaces():
            if b.ignore_id is not None and s.id == b.ignore_id:
                continue
            sy = s.y_at(b.x)
            if sy is None:
                continue
            if was_grounded:
                ok = (prev_y - C.STEP_UP) <= sy <= (prev_y + C.STEP_DOWN)
                score = abs(sy - prev_y)
            else:

                prev_top = sy - (s.top_delta() if getattr(s, "moving", False) else 0.0)
                ok = prev_y <= prev_top + LAND_TOLERANCE and new_y >= sy - 1e-6
                score = sy
            if ok and (found is None or score < found_y):
                found, found_y = s, score
    if found is not None:
        sy = found.y_at(b.x)
        if not was_grounded and b.vy > 0:
            b.landed_speed = b.vy
        b.y = sy
        b.vy = 0.0
        b.grounded = True
        b.support = found
        b.last_support_id = found.id
        b.air_time = 0.0
    else:
        if was_grounded:
            b.coyote = C.COYOTE_TIME
            b.vy = 0.0
        b.grounded = False
        b.support = None
        b.y = new_y


def max_jump_height() -> float:
    return C.JUMP_VELOCITY ** 2 / (2 * C.GRAVITY)


def max_jump_range_same_level() -> float:
    air = 2 * -C.JUMP_VELOCITY / C.GRAVITY
    return C.MOVE_SPEED * air
