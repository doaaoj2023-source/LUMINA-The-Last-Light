"""Power Tower gameplay."""
import math
from typing import Dict, List, Optional

from . import config as C
from . import physics as P
from . import tower_layout as T
from .state import LevelState

KNOCK_DIST = 60.0
KNOCK_SPEED = 300.0    # px/s
KNOCK_TIME = 0.3
FLASH_TIME = 0.7       # s of damage flashing / shaking

ROOM_TOWER = "tower"
CHAMBER_NAMES = {"mechanical": "Mechanical Chamber", "shadow": "Shadow Chamber",
                 "safety": "Safety Chamber"}
GUARD_PATROL, GUARD_HOVER, GUARD_CHASE, GUARD_RETREAT, GUARD_DISSOLVE = (
    "patrol", "hover", "chase", "retreat", "dissolve")
GEN_SEQUENCE_TIME = 5.5
SUMMIT_DELAY = 0.7
CONTROLLER_REACH = (110.0, 100.0)


# Helpers
def smoothstep(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def lantern_anchor(px: float, py: float, facing: int):
    """World position of the lantern flame for a body whose feet are at (px, py)."""
    hx, hy = C.LANTERN_HAND["right" if facing >= 0 else "left"]
    s = C.LUMINA_SCALE
    return (px - C.LUMINA_PIVOT[0] * s + hx * s, py - C.LUMINA_PIVOT[1] * s + hy * s)


def _in_box(px, py, x, y, rx, ry):
    return abs(px - x) <= rx and abs(py - y) <= ry


class Trigger:
    """A world interaction: prompt + action, shown only when its condition holds."""

    def __init__(self, tid: str, pos, label: str, action: str, rx: float = 110.0, ry: float = 120.0,
                 visible=None, on_surface=None):
        self.id = tid
        self.pos = (float(pos[0]), float(pos[1]))
        self.label = label
        self.action = action
        self.rx = rx
        self.ry = ry
        self.visible = visible          # callable () -> bool
        self.on_surface = on_surface


# Tower
class Cabin:
    """The lift cabin: a moving floor for physics (same interface as a Surface)."""
    moving = True
    droppable = False
    solid = True
    id = "cabin"

    def __init__(self):
        self.stop = 0
        self.y = T.STOP_Y[0]
        self.prev_y = self.y
        self.target: Optional[int] = None
        self.enabled = True
        self.v = 0.0

    @property
    def x0(self):
        return T.CABIN_CX - T.CABIN_W / 2

    @property
    def x1(self):
        return T.CABIN_CX + T.CABIN_W / 2

    def y_at(self, x: float) -> Optional[float]:
        if self.x0 - 2 <= x <= self.x1 + 2:
            return self.y
        return None

    def top_delta(self) -> float:
        return self.y - self.prev_y

    def dx_dy(self):
        return 0.0, self.y - self.prev_y

    @property
    def moving_now(self) -> bool:
        return self.target is not None

    def go(self, target: int):
        self.target = target

    def update(self, dt: float) -> Optional[int]:
        """Returns the stop index when the cabin arrives, otherwise None."""
        self.prev_y = self.y
        if self.target is None:
            self.v = 0.0
            return None
        goal = T.STOP_Y[self.target]
        d = goal - self.y
        dist = abs(d)
        direction = 1.0 if d >= 0 else -1.0

        braking = math.sqrt(2.0 * T.CABIN_ACCEL * max(0.0, dist - abs(self.v) * dt * 8))
        want = direction * min(T.CABIN_SPEED, braking)
        dv = max(-T.CABIN_ACCEL * dt, min(T.CABIN_ACCEL * dt, want - self.v))
        self.v += dv                                              # smooth start, cruise, braking
        step = self.v * dt
        if dist <= abs(step) or dist < 0.5:                      # docked: exactly on the landing line
            self.y = goal
            self.v = 0.0
            self.stop = self.target
            self.target = None
            return self.stop
        self.y += step
        return None


# Mechanical
class Piston:
    """Fixed cap (painted) + extendable shaft + moving head."""

    def __init__(self, x: float, offset: float):
        self.x = x
        self.offset = offset
        self.inert = False
        self.phase = "raised"
        self.progress = 0.0
        self.park_y = None            # head top while shutting down (None = running)
        self._running_top = T.PISTON_RAISED_TOP
        self.hit_cycle = None

    def state_name(self, t: float) -> str:
        """RETRACTED_SAFE / WARNING / EXTENDING / EXTENDED / RETRACTING / DISABLED."""
        if self.inert:
            return "DISABLED"
        name, _ = self.phase_at(t)
        return {"raised": "RETRACTED_SAFE", "warning": "WARNING", "extend": "EXTENDING",
                "hold": "EXTENDED", "retract": "RETRACTING"}[name]

    def cycle_id(self, t: float) -> int:
        return int((t + self.offset) // T.PISTON_CYCLE)

    def _local(self, t: float):
        return (t + self.offset) % T.PISTON_CYCLE

    def phase_at(self, t: float):
        """Phase name and progress 0..1 inside it."""
        if self.inert:
            return "raised", 0.0
        u = self._local(t)
        for name, dur in T.PISTON_PHASES:
            if u < dur:
                return name, u / dur
            u -= dur
        return "raised", 0.0

    def settle(self, dt: float):
        """Shutdown: the head glides back to the raised position instead of snapping."""
        if not self.inert:
            self.park_y = None
            return
        if self.park_y is None:
            self.park_y = self._running_top
        self.park_y = max(T.PISTON_RAISED_TOP, self.park_y - T.PISTON_SETTLE_SPEED * dt)

    def head_top(self, t: float) -> float:
        if self.inert:

            return self.park_y if self.park_y is not None else self._running_top
        top = self._running_top_at(t)
        self._running_top = top
        return top

    def _running_top_at(self, t: float) -> float:
        name, p = self.phase_at(t)
        raised, ext = T.PISTON_RAISED_TOP, T.PISTON_EXTENDED_TOP
        if name in ("raised", "warning"):
            return raised
        if name == "extend":
            return raised + (ext - raised) * smoothstep(p)
        if name == "hold":
            return ext
        return ext - (ext - raised) * smoothstep(p)     # retract

    def head_rect(self, t: float):
        top = self.head_top(t)
        return (self.x - T.PISTON_HEAD_W / 2 + 14, top + 8, T.PISTON_HEAD_W - 28, T.PISTON_HEAD_H - 16)

    def solid_active(self, t: float) -> bool:
        """Solid only while lowered, or while retracting with the head still low."""
        state = self.state_name(t)
        if state == "EXTENDED":
            return True
        if state == "RETRACTING":
            r = self.solid_rect(t)
            return r[1] + r[3] > 330.0          # head bottom still above the standing height
        return False

    def solid_rect(self, t: float):
        """Physical barrier: the visible head (inset a few px), solid except while it is striking."""
        top = self.head_top(t)
        return (self.x - T.PISTON_HEAD_W / 2 + 6, top + 4, T.PISTON_HEAD_W - 12, T.PISTON_HEAD_H - 8)

    def hits(self, t: float, hitbox) -> bool:
        r = self.head_rect(t)
        return (r[0] < hitbox[0] + hitbox[2] and hitbox[0] < r[0] + r[2]
                and r[1] < hitbox[1] + hitbox[3] and hitbox[1] < r[1] + r[3])


# Shadow
class ShadowGuard:
    """A purple shadow creature."""

    def __init__(self, zone):
        self.zone = zone
        self.x0, self.x1 = zone[0], zone[1]
        self.home_y = zone[2] if len(zone) > 2 else T.GUARD_HOME_Y   # each guard hovers at its own height
        self.reset()

    def reset(self):
        self.x = (self.x0 + self.x1) / 2
        self.y = self.home_y
        self.vx = 0.0
        self.facing = 1
        self.state = GUARD_PATROL
        self.hover_t = 0.0
        self.dissolve_t = 0.0
        self.removed = False
        self.patrol_dir = 1
        self.bob = 0.0

    @property
    def body_rect(self):
        h = T.GUARD_HITBOX
        return (self.x - h / 2, self.y - h / 2, h, h)

    def dissolve(self):
        if self.state != GUARD_DISSOLVE and not self.removed:
            self.state = GUARD_DISSOLVE
            self.dissolve_t = 0.0
            self.vx = 0.0

    def touches(self, px, py, pw, ph) -> bool:
        if self.state != GUARD_CHASE or self.removed:
            return False
        return abs(px - self.x) < pw / 2 + T.GUARD_HITBOX / 2 and abs(py - self.y) < ph / 2 + T.GUARD_HITBOX / 2

    def update(self, dt: float, player_c, light: float, lantern_pos, room_w: float) -> List[str]:
        """Advance one tick."""
        out: List[str] = []
        self.bob += dt
        if self.removed:
            return out
        if self.state == GUARD_DISSOLVE:
            self.dissolve_t += dt
            if self.dissolve_t >= T.GUARD_DISSOLVE_TIME:
                self.removed = True
                out.append("dissolved")
            return out


        if self.state != GUARD_RETREAT and light >= T.GUARD_LIGHT_ENTER:
            self.state = GUARD_RETREAT
            out.append("retreat")
        elif self.state == GUARD_RETREAT and light < T.GUARD_LIGHT_EXIT:
            self.state = GUARD_HOVER
            self.hover_t = 0.0

        px, py = player_c
        near = abs(px - self.x) <= T.GUARD_DETECT_X and abs(py - self.y) <= T.GUARD_DETECT_Y
        if self.state in (GUARD_PATROL, GUARD_HOVER) and near and light < T.GUARD_LIGHT_ENTER:
            self.state = GUARD_CHASE
            out.append("chase")
        elif self.state == GUARD_CHASE:
            if not near and light < T.GUARD_LIGHT_ENTER and abs(px - self.x) > T.GUARD_DETECT_X * 1.5:
                self.state = GUARD_PATROL

        lo, hi = max(0.0, self.x0 - T.GUARD_CHASE_MARGIN), min(room_w, self.x1 + T.GUARD_CHASE_MARGIN)
        if self.state == GUARD_HOVER:
            self.hover_t += dt
            target_vx = 0.0
            if self.hover_t >= T.GUARD_HOVER_TIME:
                self.state = GUARD_PATROL
        elif self.state == GUARD_PATROL:
            speed = T.GUARD_PATROL_SPEED * C.MOVE_SPEED
            if self.x <= self.x0:
                self.patrol_dir = 1
            elif self.x >= self.x1:
                self.patrol_dir = -1
            target_vx = speed * self.patrol_dir
        elif self.state == GUARD_CHASE:
            target_vx = (T.GUARD_CHASE_SPEED * C.MOVE_SPEED) * (1 if px > self.x else -1)
            if abs(px - self.x) < 6:
                target_vx = 0.0
        elif self.state == GUARD_RETREAT:
            away = 1 if self.x >= lantern_pos[0] else -1
            target_vx = T.GUARD_RETREAT_SPEED * C.MOVE_SPEED * away
        else:
            target_vx = 0.0

        # smooth acceleration towards the wanted velocity
        dv = T.GUARD_ACCEL * dt
        if self.vx < target_vx:
            self.vx = min(target_vx, self.vx + dv)
        else:
            self.vx = max(target_vx, self.vx - dv)
        self.x += self.vx * dt
        if abs(self.vx) > 4:
            self.facing = 1 if self.vx > 0 else -1
        self.x = max(lo, min(hi, self.x))

        self.y = self.home_y + (math.sin(self.bob * 2.2) * 6.0 if self.state != GUARD_DISSOLVE else 0.0)
        return out


# Safety
class Crumble:
    """A cracked ledge."""
    CRACKED, WARNING, BREAKING, GONE, STABLE = "cracked", "warning", "breaking", "gone", "stable"

    def __init__(self, surface: P.Surface):
        self.surface = surface
        self.state = self.CRACKED
        self.timer = 0.0
        self.shake = 0.0

    def reset(self):
        self.state = self.CRACKED
        self.timer = 0.0
        self.surface.enabled = True

    def stabilize(self):
        self.state = self.STABLE
        self.timer = 0.0
        self.surface.enabled = True

    def update(self, dt: float, supported: bool) -> List[str]:
        out: List[str] = []
        if self.state == self.CRACKED and supported:
            self.state = self.WARNING
            self.timer = 0.0
            out.append("crack")
        elif self.state == self.WARNING:
            self.timer += dt
            self.shake = math.sin(self.timer * 60.0) * 2.0
            if self.timer >= T.CRUMBLE_WARNING:
                self.state = self.BREAKING
                self.timer = 0.0
                self.surface.enabled = False             # collision goes at the first breakup frame
                out.append("collapse")
        elif self.state == self.BREAKING:
            self.timer += dt
            if self.timer >= T.CRUMBLE_BREAK_TIME + T.CRUMBLE_CLEAR_TIME:
                self.state = self.GONE
        return out

    def frame_index(self) -> int:
        """collapse_01 (cracked) .."""
        if self.state == self.BREAKING:
            return min(5, 2 + int(self.timer / T.CRUMBLE_BREAK_TIME * 4))
        return 1


class Rock:
    DUST, WARN, FALL, LAND, DONE = "dust", "warn", "fall", "land", "done"

    def __init__(self, lane_x: float, impact_y: float):
        self.x = lane_x
        self.impact_y = impact_y
        self.y = T.ROCK_FALL_TOP
        self.vy = 0.0
        self.state = self.DUST
        self.timer = 0.0

    def rect(self):
        s = T.ROCK_SIZE
        return (self.x - s / 2, self.y - s / 2, s, s)

    def update(self, dt: float) -> List[str]:
        out: List[str] = []
        self.timer += dt
        if self.state == self.DUST and self.timer >= T.ROCK_DUST_TIME:
            self.state = self.WARN
            self.timer = 0.0
            out.append("rock_warn")
        elif self.state == self.WARN and self.timer >= T.ROCK_WARN_TIME:
            self.state = self.FALL
            self.timer = 0.0
            out.append("rock_fall")
        elif self.state == self.FALL:
            self.vy = min(C.MAX_FALL_SPEED, self.vy + C.GRAVITY * dt)
            self.y += self.vy * dt
            if self.y >= self.impact_y - T.ROCK_SIZE / 2:
                self.y = self.impact_y - T.ROCK_SIZE / 2
                self.state = self.LAND
                self.timer = 0.0
                out.append("rock_land")
        elif self.state == self.LAND and self.timer >= 1.0:
            self.state = self.DONE
        return out


class RockSpawner:
    def __init__(self):
        self.rocks: List[Rock] = []
        self.timer = T.ROCK_INTERVAL * 0.6
        self.lane = 0

    def clear(self):
        self.rocks = []

    def update(self, dt: float, active: bool) -> List[str]:
        out: List[str] = []
        if not active:
            self.clear()
            return out
        self.timer -= dt
        if self.timer <= 0.0:
            self.timer = T.ROCK_INTERVAL
            lane_x, impact = T.ROCK_LANES[self.lane % len(T.ROCK_LANES)]
            self.lane += 1
            # never stack two rocks in the same lane
            if all(not (r.state != Rock.DONE and abs(r.x - lane_x) < 4) for r in self.rocks):
                self.rocks.append(Rock(lane_x, impact))
                out.append("rock_dust")
        for r in self.rocks:
            out.extend(r.update(dt))
        self.rocks = [r for r in self.rocks if r.state != Rock.DONE]
        return out


# Controllers
class Controller:
    """A wall console."""

    def __init__(self, kind: str):
        self.kind = kind
        self.on = False

    def activate(self) -> bool:
        if self.on:
            return False
        self.on = True
        return True


# Generator
class GeneratorConsole:
    """Mouse-driven key installation."""

    def __init__(self, level: "TowerLevel"):
        self.level = level

    def owned(self, key: str) -> bool:
        return key in self.level.owned

    def installed(self, key: str) -> bool:
        return self.level.flag("inst_" + key)

    @property
    def count(self) -> int:
        return sum(1 for k in T.KEY_IDS if self.installed(k))

    @property
    def ready(self) -> bool:
        return self.count == len(T.KEY_IDS)

    def place(self, key: str, slot: str) -> str:
        """Returns 'ok', 'wrong', 'duplicate', 'not_owned' or 'busy'."""
        if self.level.flag("generator_started"):
            return "busy"
        if key not in T.KEY_IDS or slot not in T.KEY_IDS:
            return "wrong"
        if self.installed(key):
            return "duplicate"
        if not self.owned(key):
            return "not_owned"
        if slot != key:
            return "wrong"
        self.level.set_flag("inst_" + key)
        return "ok"

    def can_start(self) -> bool:
        return self.ready and not self.level.flag("generator_started")


# Level
class TowerLevel:
    """All of Level 03."""

    LEVEL_ID = "level03"

    def __init__(self, owned_keys=()):
        self.owned = {k for k, lid in T.KEY_IDS.items() if lid in set(owned_keys)}
        self.state = LevelState()
        self.state.room = ROOM_TOWER
        self.cabin = Cabin()
        self.player = P.Body()
        self.events: List[dict] = []
        self.dialogue_queue: List[str] = []
        self.modal_open = False
        self.game_over = False
        self.checkpoint_stop = 0              # tower floor of the last safe checkpoint
        self.level_complete = False
        self.damage_cd = 0.0
        self.time = 0.0
        self.gen_t = 0.0
        self.pending: Optional[tuple] = None          # (seconds left, room, spawn_key)
        self.room = ROOM_TOWER
        self.pistons = [Piston(x, off) for x, off in T.MECHANICAL["pistons"]]
        self.guards = [ShadowGuard(zone) for zone in T.SHADOW["guard_zones"]]
        self.crumbles: List[Crumble] = []
        self.rocks = RockSpawner()
        self.transition = None
        self.fade_in = 0.0                    # seconds left of the fade back into the tower
        self._cp_sid = None                   # ledge id of the last chamber checkpoint
        self.controllers = {"mechanical": Controller("mechanical"),
                            "shadow": Controller("shadow"),
                            "safety": Controller("safety")}
        self.console = GeneratorConsole(self)
        self.surfaces: Dict[str, List[P.Surface]] = {}
        self.walls: Dict[str, List[P.Wall]] = {}
        self.triggers: Dict[str, List[Trigger]] = {}
        self.checkpoints: Dict[str, set] = {}
        self._build()
        self.last_checkpoint = T.TOWER_SPAWN
        self.kill_y = T.TOWER_KILL_Y
        self._enter_tower(0, emit=False, x=T.TOWER_SPAWN[0])
        self._say("tower_intro")

    # Build
    def _surf(self, sid, x0, x1, y):
        return P.Surface(id=sid, pts=[(float(x0), float(y)), (float(x1), float(y))])

    def _build(self):
        self.surfaces[ROOM_TOWER] = [self._surf(*f) for f in T.TOWER_FLOORS]
        self.walls[ROOM_TOWER] = []
        self.checkpoints[ROOM_TOWER] = set()
        self.triggers[ROOM_TOWER] = [
            Trigger("ride", (T.CABIN_CX, T.STOP_Y[0]), "Ride elevator", "call_up", rx=120, ry=130,
                    visible=self._can_show_call_up),
            Trigger("enter_mechanical", (T.DOORS["mechanical"]["door_x"], T.STOP_Y[1]),
                    "Enter Chamber", "enter_mechanical", rx=90, ry=130,
                    visible=lambda: self._at_door("mechanical")),
            Trigger("enter_shadow", (T.DOORS["shadow"]["door_x"], T.STOP_Y[2]),
                    "Enter Chamber", "enter_shadow", rx=90, ry=130,
                    visible=lambda: self._at_door("shadow")),
            Trigger("enter_safety", (T.DOORS["safety"]["door_x"], T.STOP_Y[3]),
                    "Enter Chamber", "enter_safety", rx=90, ry=130,
                    visible=lambda: self._at_door("safety")),
            Trigger("enter_summit", (T.SUMMIT_DOOR["door_x"], T.STOP_Y[4]),
                    "Enter Summit", "enter_summit", rx=90, ry=130,
                    visible=lambda: False
                    and self.player.grounded and not self.cabin.moving_now),
        ]
        # Mechanical
        m = T.MECHANICAL
        self.surfaces["mechanical"] = [self._surf(*s) for s in m["surfaces"]]
        self.walls["mechanical"] = []
        self.checkpoints["mechanical"] = set(m["checkpoints"])
        cx, cy = m["controller"]
        self.triggers["mechanical"] = [
            Trigger("controller_mechanical", (cx, cy), "Repair controller", "controller_mechanical",
                    rx=CONTROLLER_REACH[0], ry=CONTROLLER_REACH[1],
                    visible=lambda: not self.flag("mechanical_done")),
        ]
        # Shadow
        s = T.SHADOW
        self.surfaces["shadow"] = [self._surf(*x) for x in s["surfaces"]]
        self.walls["shadow"] = []
        self.checkpoints["shadow"] = set(s["checkpoints"])
        rx_, ry_ = s["controller"]
        self.triggers["shadow"] = [
            Trigger("recharge_a", s["recharge"][0], "Recharge lantern", "recharge", rx=90, ry=85,
                    on_surface="sh_main"),
            Trigger("recharge_b", s["recharge"][1], "Recharge lantern", "recharge", rx=90, ry=85,
                    on_surface="sh_main"),
            Trigger("relay_shadow", s["relay"], "Activate relay", "relay", rx=140, ry=140,
                    visible=lambda: not self.flag("shadow_relay") and not self.flag("shadow_done"),
                    on_surface="sh_mid"),
            Trigger("controller_shadow", (rx_, ry_), "Repair controller", "controller_shadow",
                    rx=CONTROLLER_REACH[0], ry=CONTROLLER_REACH[1],
                    visible=lambda: self.flag("shadow_relay") and not self.flag("shadow_done"),
                    on_surface="sh_ledge"),
        ]
        # Safety
        sf = T.SAFETY
        self.surfaces["safety"] = [self._surf(*x) for x in sf["fixed"]]
        self.crumbles = []
        for cid, x0, x1, top in sf["crumble"]:
            surf = self._surf(cid, x0, x1, top)
            self.surfaces["safety"].append(surf)
            self.crumbles.append(Crumble(surf))
        self.walls["safety"] = []
        self.checkpoints["safety"] = set(sf["checkpoints"])
        kx, ky = sf["controller"]
        self.triggers["safety"] = [
            Trigger("controller_safety", (kx, ky), "Repair controller", "controller_safety",
                    rx=CONTROLLER_REACH[0], ry=CONTROLLER_REACH[1],
                    visible=lambda: not self.flag("safety_done")
                    and self.cores_collected() == len(T.SAFETY_CORES)),
        ]
        # Summit
        su = T.SUMMIT
        fx0, fx1, fy = su["floor"]
        self.surfaces["summit"] = [self._surf("summit_floor", fx0, fx1, fy)]
        bx, by, bw, bh = su["barrier_wall"]
        self.walls["summit"] = [P.Wall(id="barrier", rect=(bx, by, bw, bh), enabled_if="!barrier_lifted",
                                       message="A magical barrier blocks the pedestal.")]
        self.checkpoints["summit"] = {"summit_floor"}
        px, py = su["pedestal"]
        self.triggers["summit"] = [
            Trigger("recharge_summit", su["recharge"], "Recharge lantern", "recharge", rx=90, ry=120),
            Trigger("purple_key", (px, py), "Collect key", "purple_key", rx=120, ry=130,
                    visible=lambda: self.flag("barrier_lifted") and not self.flag("purple_taken")),
        ]
        # Generator
        gx0, gx1, gy = T.GENERATOR["floor"]
        self.surfaces["generator"] = [self._surf("gen_floor", gx0, gx1, gy)]
        self.walls["generator"] = []
        self.checkpoints["generator"] = {"gen_floor"}
        gcx, gcy = T.GENERATOR["console"]
        self.triggers["generator"] = [
            Trigger("console", (gcx, gcy), "Open console", "open_console", rx=T.GENERATOR["console_radius"], ry=32,
                    visible=lambda: not self.flag("generator_started") and self.lantern_ready()),
        ]

    # Flags
    def flag(self, name: str) -> bool:
        return self.state.flag(name)

    def set_flag(self, name: str, value: bool = True):
        self.state.flags[name] = value

    def _emit(self, **ev):
        self.events.append(ev)

    def _sound(self, name: str, vol: float = 1.0):
        self._emit(type="sound", name=name, vol=vol)

    def _say(self, key: str):
        if not self.state.said.get(key):
            self.state.said[key] = True
            self.dialogue_queue.append(LINES[key])

    def _nir(self, key: str):
        """Nir line that may repeat (contextual reminders)."""
        self.dialogue_queue.append(LINES[key])

    # Systems
    @property
    def all_systems(self) -> bool:
        return all(self.flag(s + "_done") for s in T.SYSTEMS)

    def _aboard(self) -> bool:
        return self.player.grounded and self.player.support is self.cabin

    def _aboard_or_landing(self) -> bool:
        return self._aboard() or (self.player.grounded and abs(self.player.y - T.STOP_Y[self.cabin.stop]) < 2
                                  and abs(self.player.x - T.CABIN_CX) < 130)

    def _can_show_call_up(self) -> bool:
        return (self._aboard() and not self.cabin.moving_now
                and self.cabin.stop < T.SUMMIT_STOP and self.stop_open(self.cabin.stop))

    def _at_door(self, room: str) -> bool:
        """The doorway of this chamber is usable: on its floor, challenge still open."""
        d = T.DOORS[room]
        return (self.room == ROOM_TOWER and self.player.grounded and self.cabin.stop == d["stop"]
                and not self.cabin.moving_now and not self.flag(room + "_done"))

    def stop_open(self, stop: int) -> bool:
        """May the cabin rise from this stop?"""
        if stop < 0 or stop >= T.SUMMIT_STOP:
            return False
        sysname = T.STOP_SYSTEM[stop]
        return sysname is None or self.flag(sysname + "_done")

    def hud_states(self):
        """Four mission icons (mechanical, energy, safety, elevator): locked / current / complete."""
        mech, shad, safe = (self.flag("mechanical_done"), self.flag("shadow_done"), self.flag("safety_done"))
        summit = self.flag("summit_reached")
        out = []
        out.append("complete" if mech else "current")
        out.append("complete" if shad else ("current" if mech else "locked"))
        out.append("complete" if safe else ("current" if shad else "locked"))
        out.append("complete" if summit else ("current" if safe else "locked"))
        return out

    def objective(self) -> str:
        if self.room == ROOM_TOWER:
            st = self.cabin.stop
            if st == 0:
                return "Take the elevator up."
            if st == T.SUMMIT_STOP:
                return "Enter the summit." if self.all_systems else "Ride the elevator up."
            sysname = T.STOP_SYSTEM[st]
            if not self.flag(sysname + "_done"):
                return "Enter the " + CHAMBER_NAMES[sysname] + "."
            return "Return to the elevator and ride up."
        if self.room == "mechanical":
            return "Reach the lock controller on the far ledge."
        if self.room == "shadow":
            return ("Restore the power regulator." if self.flag("shadow_relay")
                    else "Activate the energy relay.")
        if self.room == "safety":
            if self.flag("safety_done"):
                return ""
            n = self.cores_collected()
            if n < len(T.SAFETY_CORES):
                return "Safety components: %d/3" % n
            return "Restore power at the safety controller on the far right."
        if self.room == "summit":
            return "Take the purple key." if not self.flag("purple_taken") else "Head to the generator on the right."
        if self.room == "generator":
            if self.flag("generator_started"):
                return ""                                  # activation has begun: no stale objective
            if self.console.can_start():
                return "Activate the console."
            return "Place the three keys in the console." if self.modal_open else ("Find the glowing runes." if self.lantern_ready() else "Light your lantern.")
        return ""

    # Rooms
    def physics_world(self) -> P.PhysicsWorld:
        if self.room == ROOM_TOWER:
            return P.PhysicsWorld(surfaces=[self.cabin] + self.surfaces[ROOM_TOWER], walls=[],
                                  platforms=[], ladders=[], min_x=0.0,
                                  max_x=float(T.TOWER_IMG[0]), kill_y=T.TOWER_KILL_Y)
        r = self.room
        walls = []
        for w in self.walls.get(r, []):
            w.enabled = self._flag_expr(w.enabled_if) if w.enabled_if else True
            walls.append(w)
        if r == "mechanical" and not self.flag("mechanical_done"):
            for p in self.pistons:


                if p.solid_active(self.time):
                    walls.append(P.Wall(id="piston", rect=p.solid_rect(self.time), stop=True))
        surfaces = list(self.surfaces.get(r, []))          # crumbling ledges manage their own .enabled
        w_, _ = self._world_size(r)
        max_x = float(w_)
        if r == "summit" and not self.flag("purple_taken"):
            max_x = float(w_) - 60.0                       # the way right opens after the key
        return P.PhysicsWorld(surfaces=surfaces, walls=walls, platforms=[], ladders=[],
                              min_x=0.0, max_x=max_x, kill_y=float(T.ROOM_KILL.get(r, 800.0)))

    def _world_size(self, room: str):
        spec = {"mechanical": T.MECHANICAL, "shadow": T.SHADOW, "safety": T.SAFETY,
                "summit": T.SUMMIT, "generator": T.GENERATOR}.get(room)
        return spec["world"] if spec else (T.TOWER_IMG[0], T.TOWER_IMG[1])

    def _flag_expr(self, expr: str) -> bool:
        for part in expr.split("&"):
            part = part.strip()
            neg = part.startswith("!")
            if self.flag(part.lstrip("!")) == neg:
                return False
        return True

    def _spawn_of(self, room: str):
        if room == "mechanical":
            return T.MECHANICAL["spawn"]
        if room == "shadow":
            return T.SHADOW["spawn"]
        if room == "safety":
            return T.SAFETY["spawn"]
        if room == "summit":
            return T.SUMMIT["spawn"]
        if room == "generator":
            return T.GENERATOR["spawn"]
        return T.TOWER_SPAWN

    def _enter_tower(self, stop: int, emit: bool = True, x=None):
        """Place Lumina on a tower floor: inside the cabin, or beside a doorway (x)."""
        self.room = ROOM_TOWER
        self.state.room = ROOM_TOWER
        self.cabin.stop = stop
        self.cabin.y = T.STOP_Y[stop]
        self.cabin.prev_y = self.cabin.y
        self.cabin.target = None
        self.kill_y = T.TOWER_KILL_Y
        if x is None:
            x = T.CABIN_CX
        self.player.place(float(x), T.STOP_Y[stop])
        on_cabin = abs(float(x) - T.CABIN_CX) < 1.0
        self.player.support = self.cabin if on_cabin else None
        self.player.grounded = True
        self.last_checkpoint = (float(x), T.STOP_Y[stop])
        self.checkpoint_stop = stop
        if emit:
            self._emit(type="room", room=ROOM_TOWER)
            self._emit(type="fade")
            self._emit(type="save_request")          # returning to a floor is a checkpoint

    def _enter_room(self, room: str, spawn=None, emit: bool = True):
        self.room = room
        self.state.room = room
        self.kill_y = float(T.ROOM_KILL.get(room, 800.0))
        self.player.place(*(spawn or self._spawn_of(room)))
        self.last_checkpoint = (self.player.x, self.player.y)
        self._cp_sid = None
        self._reset_room_hazards(room)
        if emit:
            self._emit(type="room", room=room)
            self._emit(type="fade")
        intro = {"mechanical": "mech_intro", "shadow": "shadow_intro", "safety": "safety_intro",
                 "summit": "summit_intro", "generator": "generator_arrive"}.get(room)
        if intro:
            self._say(intro)

    def _reset_room_hazards(self, room: str):
        """Checkpoint recovery: unfinished challenges return to their start state."""
        if room == "shadow" and not self.flag("shadow_done"):
            for g in self.guards:
                g.reset()
        if room == "safety" and not self.flag("safety_done"):
            for c in self.crumbles:
                c.reset()
            self.rocks.clear()
        if room == "safety" and self.flag("safety_done"):
            for c in self.crumbles:
                c.stabilize()

    def _update_checkpoint(self):
        p = self.player
        if not p.grounded or p.support is None:
            return
        sid = getattr(p.support, "id", "")
        if sid in self.checkpoints.get(self.room, set()):
            if sid != self._cp_sid:                 # a new stable ledge was reached
                self._cp_sid = sid
                if self.room != ROOM_TOWER:
                    self._emit(type="save_request")
            self.last_checkpoint = (p.x, p.y)

    # Update
    def update(self, dt: float, intent: P.Intent):
        if self.game_over or self.level_complete:
            return
        self.damage_cd = max(0.0, self.damage_cd - dt)
        if self.fade_in > 0.0:
            self.fade_in = max(0.0, self.fade_in - dt)
        if self.transition is not None:

            self.transition["t"] += dt
            self._settle_hazards(dt)
            if self.transition["t"] >= T.COMPLETE_HOLD + T.COMPLETE_FADE:
                self._finish_completion()
            return
        frozen = self.modal_open or self.flag("generator_started")
        if frozen:
            intent = P.Intent()
        else:
            self.time += dt

        if self.room == ROOM_TOWER and not frozen:
            arrived = self.cabin.update(dt)
            if arrived is not None:
                self._on_cabin_arrived(arrived)
        elif self.room == ROOM_TOWER:
            self.cabin.update(0.0)

        self._eject_from_pistons()
        world = self.physics_world()
        self.player.landed_speed = 0.0
        P.step(self.player, intent, world, dt)
        if self.player.landed_speed > 620:
            self._emit(type="land_hard")
        elif self.player.landed_speed > 0:
            self._emit(type="land")
        if self.player.jumped:
            self._emit(type="jump")
            self.player.jumped = False

        if self.state.lantern_on and not frozen:
            drain = T.SHADOW["drain_per_sec"] if self.room == "shadow" else C.ENERGY_DRAIN_PER_SEC
            self.state.energy = max(0.0, self.state.energy - drain * dt)
            if self.state.energy <= 0.0:
                self.state.lantern_on = False
                self._emit(type="lantern_off", reason="empty")

        if not frozen and self.room != ROOM_TOWER:
            self._update_room(dt)
        if not frozen:
            self._update_pending(dt)
        self._update_checkpoint()
        self._update_triggers()
        self._check_exits()
        if self.player.y > self.kill_y and not self.game_over:
            self._lose_heart("fall")
            if not self.game_over:
                self._recover_from_fall()
        self._update_generator(dt)

    def _on_cabin_arrived(self, stop: int):
        self._sound("lift")
        self._emit(type="lift_arrived", stop=stop)
        self.checkpoint_stop = stop              # arriving at a landing is a safe checkpoint
        self.last_checkpoint = (T.CABIN_CX, T.STOP_Y[stop])
        self._emit(type="save_request")
        if stop == T.SUMMIT_STOP:
            self.set_flag("summit_reached")
        self._say("lift_at_" + str(stop))

    def _update_pending(self, dt: float):
        if self.pending is None:
            return
        left, room, spawn = self.pending
        left -= dt
        if left <= 0:
            self.pending = None
            if room == "summit":
                self._enter_room("summit", T.SUMMIT["spawn"])
        else:
            self.pending = (left, room, spawn)

    def _update_room(self, dt: float):
        r = self.room
        if r == "mechanical":
            inert = self.flag("mechanical_done")
            for p in self.pistons:
                before, _ = p.phase_at(self.time)
                p.inert = inert
                p.settle(dt)
                after, _ = p.phase_at(self.time)
                if before != after:
                    if after == "warning":
                        self._sound("piston_warn", 0.8)
                    elif after == "extend":
                        self._sound("piston_slam", 0.9)
                if not inert and p.state_name(self.time) == "EXTENDING":
                    cyc = p.cycle_id(self.time)
                    if p.hit_cycle != cyc and p.hits(self.time, self._hitbox()) and self.damage_cd <= 0:
                        p.hit_cycle = cyc
                        self._lose_heart("piston")
                        self._knock_back(p)
                        self._say("piston_hit")
        elif r == "shadow":
            pc = (self.player.x, self.player.y - self.player.h / 2)
            lx, ly = lantern_anchor(self.player.x, self.player.y, self.player.facing)
            w_, _ = self._world_size(r)
            for g in self.guards:
                if g.removed:
                    continue
                light = self._light_at(g.x, g.y)
                for ev in g.update(dt, pc, light, (lx, ly), w_):
                    if ev == "chase":
                        self._sound("charge", 0.5)
                    elif ev == "retreat":
                        self._sound("shimmer", 0.35)
                    elif ev == "dissolved":
                        self._sound("shimmer", 0.6)
                if g.touches(self.player.x, self.player.y - self.player.h / 2, self.player.w, self.player.h) \
                        and self.damage_cd <= 0:
                    self._lose_heart("guard")
                    self._say("guard_hit")
                    break
        elif r == "safety":
            self._update_cores()
            for c in self.crumbles:
                sup = self.player.grounded and self.player.support is c.surface
                for ev in c.update(dt, sup):
                    if ev == "crack":
                        self._sound("crack", 0.8)
                        self._say("crumble_warn")
                    elif ev == "collapse":
                        self._sound("rubble", 0.9)
                        self._emit(type="collapse", id=c.surface.id)
            for ev in self.rocks.update(dt, not self.flag("safety_done")):
                if ev == "rock_dust":
                    self._sound("rock_warn", 0.4)
                elif ev == "rock_warn":
                    self._sound("rock_warn", 0.8)
                    self._say("rock_warn_line")
                elif ev == "rock_land":
                    self._sound("rock_impact", 0.7)
            hb = self._hitbox()
            for rk in self.rocks.rocks:
                if rk.state == Rock.FALL and self._overlap(rk.rect(), hb) and self.damage_cd <= 0:
                    rk.state = Rock.DONE
                    self._lose_heart("rock")
                    self._say("rock_hit")
                    break

    def _hitbox(self):
        return self.player.hitbox()

    @staticmethod
    def _overlap(a, b) -> bool:
        return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]

    def _light_at(self, gx: float, gy: float) -> float:
        if not (self.state.lantern_on and self.state.energy > 0):
            return 0.0
        lx, ly = lantern_anchor(self.player.x, self.player.y, self.player.facing)
        d = math.hypot(gx - lx, gy - ly)
        return max(0.0, 1.0 - d / C.LANTERN_RADIUS)

    def light_at(self, gx: float, gy: float) -> float:
        return self._light_at(gx, gy)

    def _eject_from_pistons(self):
        """A lowered head that arrives on top of Lumina moves her to the nearest side that has ground."""
        if self.room != "mechanical" or self.flag("mechanical_done"):
            return
        pl = self.player
        hb = pl.hitbox()
        for p in self.pistons:
            if not p.solid_active(self.time):
                continue
            wx, wy, ww, wh = p.solid_rect(self.time)
            if not P.rect_overlap(hb, (wx, wy, ww, wh)):
                continue

            if pl.x < wx + ww / 2:
                target = wx - pl.w / 2
            else:
                target = wx + ww + pl.w / 2
            if self._has_floor(target, pl.y):
                pl.x = target
                pl.vx = 0.0

    def _has_floor(self, x: float, y: float) -> bool:
        for s in self.surfaces.get(self.room, []):
            if not s.enabled or not (s.x0 <= x <= s.x1):
                continue
            yy = s.y_at(x)
            if yy is not None and abs(yy - y) < 3.0:
                return True
        return False

    def _knock_back(self, p):
        """Controlled recoil away from the piston head."""
        pl = self.player
        direction = 1.0 if pl.x >= p.x else -1.0
        for d in (direction, -direction):
            if self._has_floor(pl.x + d * KNOCK_DIST, pl.y):
                pl.vx = d * KNOCK_SPEED
                pl.control_lock = KNOCK_TIME
                self._emit(type="knockback", direction=d)
                return
        self._emit(type="knockback", direction=0.0)          # no safe ground: flash only

    def _lose_heart(self, source: str):
        if self.transition is not None:          # no damage during the completion sequence
            return
        self.state.hearts = max(0, self.state.hearts - 1)
        self.damage_cd = C.INVULNERABLE_TIME
        self._emit(type="damage", source=source, hearts=self.state.hearts)
        if self.state.hearts <= 0:
            self.game_over = True
            self._emit(type="game_over")

    def damage(self, source: str):
        if self.damage_cd > 0:
            return
        self._lose_heart(source)

    # Completion
    def _begin_completion(self, system: str):
        if self.transition is not None or self.flag(system + "_completion_done"):
            return
        self.set_flag(system + "_completion_done")
        self.transition = {"system": system, "t": 0.0}

    def _settle_hazards(self, dt: float):
        """During completion the chamber hazards keep settling (pistons glide, guards dissolve)."""
        if self.room != ROOM_TOWER:
            self._update_room(dt)

    def _finish_completion(self):
        system = self.transition["system"]
        d = T.DOORS[system]
        self.transition = None
        self.fade_in = T.COMPLETE_FADE
        self._sound("door", 0.6)
        self._enter_tower(d["stop"], x=d["spawn_x"])      # same landing, beside the waiting elevator

    def transition_alpha(self) -> float:
        """Black veil strength for the completion fade: 0 clear .."""
        if self.transition is not None:
            t = self.transition["t"]
            if t < T.COMPLETE_HOLD:
                return 0.0
            return min(1.0, (t - T.COMPLETE_HOLD) / T.COMPLETE_FADE)
        return self.fade_in / T.COMPLETE_FADE if self.fade_in > 0.0 else 0.0

    def _recover_from_fall(self):
        """A fall costs one heart and returns Lumina to the last safe checkpoint."""
        if self.room == ROOM_TOWER:
            self._enter_tower(self.checkpoint_stop, emit=False, x=self.last_checkpoint[0])
            self._emit(type="respawn")
        else:
            self._respawn()

    def _respawn(self):
        x, y = self.last_checkpoint
        self.player.place(x, y)
        if self.room == ROOM_TOWER:
            self.player.support = self.cabin
            self.player.grounded = True
        self._reset_room_hazards(self.room)
        self._emit(type="respawn")

    def _check_exits(self):
        r = self.room
        x = self.player.x
        if r == ROOM_TOWER and self._auto_summit_entry():
            return
        if r == "summit" and self._auto_generator_entry():
            return

        if r in ("shadow", "safety") and x <= T.CHAMBER_LEFT_EXIT:
            d = T.DOORS[r]
            self._enter_tower(d["stop"], x=d["spawn_x"])
        elif r == "summit" and x <= T.CHAMBER_LEFT_EXIT:
            self._enter_tower(T.SUMMIT_DOOR["stop"], x=T.SUMMIT_DOOR["spawn_x"])
        elif r == "generator" and x <= T.CHAMBER_LEFT_EXIT:
            self._enter_room("summit", (T.SUMMIT["world"][0] - 260.0, T.SUMMIT["floor"][2]))

    def _update_triggers(self):
        """Lift panels follow the cabin floor; every other trigger has a fixed place."""
        if self.room != ROOM_TOWER:
            return
        for t in self.triggers[ROOM_TOWER]:
            if t.id == "ride":
                t.pos = (T.CABIN_CX, self.cabin.y)

    def _update_generator(self, dt: float):
        if not self.flag("generator_started") or self.flag("cinematic_started"):
            return
        self.gen_t += dt
        if self.gen_t >= GEN_SEQUENCE_TIME:
            self.set_flag("cinematic_started")
            self.level_complete = True          # the ending begins; app.finish_adventure() runs
            self._emit(type="cinematic")
            self._emit(type="level_complete")

    # Interaction
    def triggers_in_range(self) -> List[Trigger]:
        px, py = self.player.x, self.player.y - self.player.h / 2
        out = []
        for t in self.triggers.get(self.room, []):
            if t.visible is not None and not t.visible():
                continue
            if t.id == "console":
                if self.player.grounded and abs(px - t.pos[0]) <= t.rx and abs(self.player.y - t.pos[1]) <= t.ry:
                    out.append(t)
                continue


            if t.id == "relay_shadow":
                if abs(px - t.pos[0]) <= t.rx and t.pos[1] - 105 <= self.player.y <= t.pos[1] + 65:
                    out.append(t)
                continue
            if t.on_surface is not None:
                if self.player.support is None or abs(self.player.y - t.pos[1]) > 26.0:
                    continue
            if _in_box(px, py, t.pos[0], t.pos[1], t.rx, t.ry):
                out.append(t)
        out.sort(key=lambda t: math.hypot(px - t.pos[0], py - t.pos[1]))
        return out

    def prompt(self) -> Optional[str]:
        if self.modal_open or self.game_over or self.level_complete:
            return None
        cands = self.triggers_in_range()
        return cands[0].label if cands else None

    def prompt_info(self):
        """(keycap, label) for the one prompt that is available right now, or None."""
        if self.modal_open or self.game_over or self.level_complete:
            return None
        cands = self.triggers_in_range()
        if cands:
            if cands[0].id == "relay_shadow" and not self.lantern_ready():
                return ("L", "Light lantern")
            return ("E", cands[0].label)
        if self.room == "shadow" and not self.state.lantern_on and self.state.energy > 0:
            return ("L", "Light Lantern")
        return None

    def interact(self):
        if self.modal_open or self.game_over or self.level_complete:
            return
        cands = self.triggers_in_range()
        if cands:
            getattr(self, "_act_" + cands[0].action, self._act_unknown)()

    def _act_unknown(self):
        self._sound("click", 0.6)

    def toggle_lantern(self):
        if self.state.lantern_on:
            self.state.lantern_on = False
            self._emit(type="lantern_off")
        elif self.state.energy > 0:
            self.state.lantern_on = True
            self._emit(type="lantern_on")
        else:
            self._emit(type="blocked")
            self._say("lantern_empty")

    # Tower
    def _act_inspect(self):
        self._say("tower_intro")

    def _act_call_up(self):
        stop = self.cabin.stop
        if not self._aboard() or self.cabin.moving_now:
            return
        if not self.stop_open(stop):
            self._sound("error", 0.7)
            self._say("lift_locked")
            return
        self.cabin.go(stop + 1)                  # the travel hum loops in the view while it moves
        self._emit(type="lift_start")

    def _act_enter_summit(self):
        self._sound("door", 0.8)
        self._enter_room("summit", T.SUMMIT["spawn"])

    def _act_enter_mechanical(self):
        self._sound("door", 0.8)
        self._enter_room("mechanical")

    def _act_enter_shadow(self):
        self._sound("door", 0.8)
        self._enter_room("shadow")

    def _act_enter_safety(self):
        self._sound("door", 0.8)
        self._enter_room("safety")

    # Mechanical
    def _act_controller_mechanical(self):
        if not self.controllers["mechanical"].activate():
            return
        self.set_flag("mechanical_done")
        for p in self.pistons:
            p.inert = True
        self._sound("lever", 0.9)
        self._sound("unlock", 0.8)
        self._emit(type="controller", kind="mechanical")
        self._say("mech_done")
        self._emit(type="system_done", system="mechanical")
        self._emit(type="save_request")
        self._check_barrier()
        self._begin_completion("mechanical")

    # Shadow
    def _act_recharge(self):
        if self.state.energy >= C.ENERGY_MAX:
            self._say("charger_full")
            return
        self.state.energy = C.ENERGY_MAX
        self._sound("charge", 0.9)
        self._say("charger_used")
        self._emit(type="recharge")

    def _act_controller_shadow(self):
        if not self.flag("shadow_relay"):
            self._say("relay_first")
            return
        if not self.controllers["shadow"].activate():
            return
        self.set_flag("shadow_done")
        for g in self.guards:
            g.dissolve()
        self._sound("power_up", 0.9)
        self._emit(type="controller", kind="shadow")
        self._say("shadow_done")
        self._emit(type="system_done", system="shadow")
        self._emit(type="save_request")
        self._check_barrier()
        self._begin_completion("shadow")

    # Safety
    def cores_collected(self) -> int:
        return sum(1 for cid, _, _ in T.SAFETY_CORES if self.flag("safety_" + cid))

    def _act_relay(self):
        """The intermediate energy relay: reached with an active lantern, activated with E."""
        if self.flag("shadow_relay"):
            return
        if not self.lantern_ready():
            self._nir("relay_dark")
            return
        self.set_flag("shadow_relay")
        self._sound("insert_sparkle", 0.9)
        self._emit(type="relay_activated")
        self._say("relay_on")

    def _act_controller_safety(self):
        if self.cores_collected() < len(T.SAFETY_CORES):
            self._say("safety_cores_missing")           # short, understandable: what is still needed
            return
        if not self.controllers["safety"].activate():
            return
        self.set_flag("safety_done")
        self.rocks.clear()
        for c in self.crumbles:
            c.stabilize()
        self._sound("power_up", 0.9)
        self._sound("unlock", 0.8)
        self._emit(type="controller", kind="safety")
        self._say("safety_done")
        self._emit(type="system_done", system="safety")
        self._emit(type="save_request")
        self._check_barrier()
        self._begin_completion("safety")

    def _update_cores(self):
        """Safety Cores: touch to collect (jump and timing), once each, kept across respawns."""
        hw, hh = T.SAFETY_CORE_HALF
        px, py = self.player.x, self.player.y - self.player.h / 2
        for cid, cx, cy in T.SAFETY_CORES:
            key = "safety_" + cid
            if self.flag(key):
                continue
            if abs(px - cx) < hw + self.player.w / 2 and abs(py + self.player.h / 2 - cy) < hh + self.player.h / 2:
                self.set_flag(key)
                self._sound("insert_sparkle", 0.9)
                self._emit(type="core_collected", id=cid, count=self.cores_collected())
                if self.cores_collected() == len(T.SAFETY_CORES):
                    self._say("safety_cores_full")
                else:
                    self._say("safety_core_got")

    def _check_barrier(self):
        if self.all_systems and not self.flag("barrier_lifted"):
            self.set_flag("barrier_lifted")
            self._emit(type="barrier_lifted")

    # Summit
    def _act_enter_generator(self):
        if self.flag("purple_taken"):
            self._enter_room("generator", None)

    def _auto_summit_entry(self):
        """Walking off the final lift station into the summit passage enters the summit (no E)."""
        if self.cabin.stop != T.SUMMIT_STOP or not self.all_systems or not self.player.grounded:
            return False
        if self.player.x >= T.SUMMIT_DOOR["door_x"] and self.player.y > self.cabin.y - 40:
            self._act_enter_summit()
            return True
        return False

    def _auto_generator_entry(self):
        """Reaching the right-hand exit after the purple key enters the generator (no E)."""
        w = float(T.SUMMIT["world"][0])
        if self.flag("purple_taken") and self.player.x >= w - 70.0:
            if self.state.energy < C.ENERGY_MAX:
                if self.time - getattr(self, "_recharge_hint_t", -99.0) > 4.0:
                    self._recharge_hint_t = self.time
                    self._say("recharge_first")
                return False
            self._enter_room("generator", None)
            return True
        return False

    def _act_purple_key(self):
        if self.flag("purple_taken") or not self.flag("barrier_lifted"):
            return
        self.set_flag("purple_taken")
        self.owned.add("purple")
        self._sound("win", 0.9)
        self._emit(type="key_collected", reward="purple_key")
        self._say("recharge_hint")
        self._emit(type="save_request")

    # Generator
    def lantern_ready(self) -> bool:
        """The console can be reached only with the lantern lit and holding charge."""
        return bool(self.state.lantern_on) and self.state.energy > 0.0

    def _act_open_console(self):
        if self.flag("generator_started"):
            return
        if not self.lantern_ready():
            self._say("console_dark")                  # hint only: nothing opens with the lantern off
            return
        self.modal_open = True
        self._sound("click", 0.6)
        self._say("generator_intro")

    def close_console(self):
        self.modal_open = False

    def console_place(self, key: str, slot: str) -> str:
        result = self.console.place(key, slot)
        if result == "ok":
            self._sound("insert_sparkle", 0.9)
            self._emit(type="inserted", key=key)
            if self.console.ready:
                self._say("generator_ready")
        elif result in ("wrong", "duplicate", "not_owned"):
            self._sound("mismatch", 0.7)
            self._emit(type="rejected", key=key, reason=result)
            if result == "wrong":
                self._nir("generator_wrong")
        return result

    def console_start(self) -> bool:
        if not self.console.can_start():
            self._sound("error", 0.7)
            return False
        self.set_flag("generator_started")
        self.modal_open = False
        self.gen_t = 0.0
        self._sound("generator_start", 0.9)
        self._emit(type="generator_start")
        self._emit(type="save_request")
        return True

    def console_ready_text(self) -> str:
        return "Start the generator" if self.console.ready else "Install all three keys"

    # Save/load
    def snapshot(self) -> dict:
        d = self.state.to_dict()
        d["stop"] = self.cabin.stop
        d["checkpoint"] = list(self.last_checkpoint)
        return d

    def restore(self, d: dict):
        self.state = LevelState.from_dict(d)
        if self.flag("purple_taken"):
            self.owned.add("purple")
        room = self.state.room if self.state.room in ("tower", "mechanical", "shadow", "safety", "summit", "generator") else ROOM_TOWER
        self.modal_open = False
        self.game_over = False
        self.checkpoint_stop = 0              # tower floor of the last safe checkpoint
        self.level_complete = False
        self.damage_cd = 0.0
        self.pending = None
        self.gen_t = 0.0
        stop = int(d.get("stop", 0))
        stop = max(0, min(T.SUMMIT_STOP, stop))
        self.checkpoint_stop = stop
        self.transition = None
        self.fade_in = 0.0
        self._cp_sid = None
        for p in self.pistons:
            p.inert = self.flag("mechanical_done")
        for c in self.crumbles:
            if self.flag("safety_done"):
                c.stabilize()
            else:
                c.reset()
        for g in self.guards:
            g.reset()
            if self.flag("shadow_done"):
                g.removed = True
        self.controllers["mechanical"].on = self.flag("mechanical_done")
        self.controllers["shadow"].on = self.flag("shadow_done")
        self.controllers["safety"].on = self.flag("safety_done")
        self.rocks.clear()
        self.kill_y = float(T.ROOM_KILL.get(room, T.TOWER_KILL_Y))
        self.room = room
        if room == ROOM_TOWER:
            self._enter_tower(stop, emit=False)
        else:
            cp = d.get("checkpoint") or self._spawn_of(room)
            self.room = room
            self.player.place(float(cp[0]), float(cp[1]))
            self.last_checkpoint = (float(cp[0]), float(cp[1]))
            self.cabin.stop = stop
            self.cabin.y = T.STOP_Y[stop]
            self.cabin.prev_y = self.cabin.y


LINES = {
    "tower_intro": "Take the elevator.",
    "lift_locked": "Restore the system at this landing.",
    "lift_at_1": "The mechanical lock is jammed.",
    "lift_at_2": "The tower has lost power.",
    "lift_at_3": "The safety system is damaged.",
    "lift_at_4": "The summit awaits.",
    "mech_intro": "Wait for the pistons to rise.",
    "piston_hit": "Wait for the pistons to rise.",
    "mech_done": "Lock released. Let's continue!",
    "shadow_intro": "Light lantern. Jump up the stone steps.",
    "guard_hit": "Keep your lantern close.",
    "charger_used": "Lantern recharged.",
    "charger_full": "Your lantern is already full.",
    "lantern_empty": "Out of energy. Recharge at the stone.",
    "shadow_done": "Power restored. Let's continue!",
    "safety_intro": "Collect all three safety components.",
    "relay_on": "Relay restored! Recharge below, then go right.",
    "relay_first": "The regulator is locked. Restore the relay first.",
    "relay_dark": "Light your lantern to reach the relay.",
    "crumble_warn": "Keep moving. These platforms will collapse!",
    "rock_warn_line": "Watch for falling stones.",
    "safety_core_got": "Safety core recovered.",
    "safety_cores_full": "All three cores recovered. Restore the controller.",
    "safety_cores_missing": "Find the three safety cores first.",
    "rock_hit": "Watch the falling stones.",
    "safety_done": "All systems restored!",
    "summit_intro": "The light awaits.",
    "key_taken": "We have all three keys!",
    "recharge_hint": "Recharge your lantern.",
    "console_dark": "Light your lantern to see the runes.",
    "generator_arrive": "Light your lantern. Find the runes.",
    "recharge_first": "Recharge your lantern before the generator.",
    "generator_intro": "Place each key in its socket.",
    "generator_ready": "All three keys are placed.",
    "generator_wrong": "Wrong socket. Try again.",
}
