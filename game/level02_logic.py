"""Flooded Station gameplay."""
import json
import math
import os
from typing import Dict, List, Optional

from . import config as C
from . import physics as P
from .pipes import PipePuzzle
from .state import LevelState

SPEC_PATH = os.path.join(C.DATA, "level02_spec.json")
ROOM_ORDER = ("station_entrance", "water_channel_lift", "dark_passage_machinery", "main_drainage_vault")

FALL_Y = 780.0
DAMAGE_COOLDOWN = 1.5
DRAIN_SECONDS = 2.0
CLUE_RADIUS = 260.0
LIFT_SPEED = 55.0
SLIDE_SPEED = 65.0
SLIDE_PAUSE = 1.0          # short pause at each dock so boarding is fair
HAZARD_CYCLE = 4.5
HAZARD_WARNING = 0.8
HAZARD_ACTIVE = 1.1


BASIN_FLOOR = [(680.0, 650.0), (2156.0, 650.0)]     # real stone floor once drained
DEEP_WATER_X = (670.0, 1990.0)
DEEP_WATER_TOP = 528.0
JET_RECT = (1175.0, 560.0, 60.0, 90.0)               # timed basin jet (drained basin only)
LADDER = (2010.0, 340.0, 82.0, 310.0)                # climbs from the basin floor to the upper landing
SEAL_CHEST = (1030.0, 650.0)
SEAL_SOCKET = (1930.0, 300.0)
STEAM_RECT = (1100.0, 380.0, 40.0, 95.0)
LIFT_GRILLE = (1556.0, 195.0, 18.0, 140.0)           # safety grille at the upper landing approach
REGULATOR = (1800.0, 335.0)                          # feet on the upper landing
LIFT_LOWER = (1462.0, 300.0)
VALVES = (("water", 620.0), ("waves", 720.0), ("diamond", 820.0))   # correct symbol: waves
CLUE_POS = (535.0, 265.0)
CURRENT_RECT = (1385.0, 190.0, 60.0, 245.0)          # pressurised current over the crossing
GATE_RECT = (1622.0, 290.0, 12.0, 145.0)
THORN_RECT = (930.0, 385.0, 440.0, 50.0)
CONTROLLER = (1810.0, 435.0)                         # feet on the right landing
GEAR = (1340.0, 315.0)


# Helpers
class WaterBasin:
    """A local reservoir whose waterline moves between high_y and low_y."""

    def __init__(self, bounds, high_y: float, low_y: float):
        self.bounds = tuple(bounds)            # x, y, w, h of the local plate
        self.high_y = float(high_y)
        self.low_y = float(low_y)
        self.level = self.high_y
        self.draining = False

    def start_draining(self):
        self.draining = True

    def set_drained(self):
        self.level = self.low_y
        self.draining = False

    @property
    def progress(self) -> float:
        span = self.low_y - self.high_y
        return max(0.0, min(1.0, (self.level - self.high_y) / span)) if span else 1.0

    def update(self, dt: float):
        if not self.draining:
            return
        step = (self.low_y - self.high_y) / DRAIN_SECONDS * dt
        self.level = min(self.low_y, self.level + step)
        if self.level >= self.low_y:
            self.draining = False


class TimedHazard:
    """Idle -> warning -> active cycle."""

    def __init__(self, rect, offset: float = 0.0, always: bool = False, enabled_if: Optional[str] = None):
        self.rect = tuple(float(v) for v in rect)
        self.offset = offset
        self.always = always
        self.enabled_if = enabled_if
        self.enabled = True

    def phase(self, t: float) -> str:
        if self.always:
            return "active"
        q = (t + self.offset) % HAZARD_CYCLE
        if q >= HAZARD_CYCLE - HAZARD_ACTIVE:
            return "active"
        if q >= HAZARD_CYCLE - HAZARD_ACTIVE - HAZARD_WARNING:
            return "warning"
        return "idle"


class VerticalLift:
    """The water-channel lift."""
    moving = True
    droppable = False
    solid = True
    id = "lift"

    IDLE_LOW, ARMED, RISING, UP, LOWERING = "idle_low", "armed", "rising", "up", "lowering"

    def __init__(self, spec: dict):
        self.cx = float(spec["center_x"])
        self.w = float(spec["width"])
        self.low = float(spec["deck_y_low"])
        self.high = float(spec["deck_y_high"])
        self.top = self.low
        self.prev_top = self.low
        self.state = self.IDLE_LOW
        self.enabled = True

    def y_at(self, x: float) -> Optional[float]:
        if self.cx - self.w / 2 - 2 <= x <= self.cx + self.w / 2 + 2:
            return self.top
        return None

    def top_delta(self) -> float:
        return self.top - self.prev_top

    def dx_dy(self):
        return 0.0, self.top - self.prev_top

    @property
    def water_y(self) -> float:
        return self.top + 75.0

    def arm(self):
        if self.state == self.IDLE_LOW:
            self.state = self.ARMED

    def lower(self):
        if self.state in (self.UP, self.RISING, self.ARMED):
            self.state = self.LOWERING

    def update(self, dt: float, rider_aboard: bool) -> List[str]:
        """Move the deck."""
        self.prev_top = self.top
        out: List[str] = []
        if self.state == self.ARMED and rider_aboard:
            self.state = self.RISING                      # raise only once someone stands on it
        step = LIFT_SPEED * dt
        if self.state == self.RISING:
            self.top = max(self.high, self.top - step)
            if self.top <= self.high:
                self.state = self.UP
                out.append("arrived_top")
        elif self.state == self.LOWERING:
            self.top = min(self.low, self.top + step)
            if self.top >= self.low:
                self.state = self.IDLE_LOW
                out.append("arrived_low")
        return out


class SlidingDeck:
    """Moving platform of the dark passage."""
    moving = True
    droppable = False
    solid = True
    id = "slide_deck"

    def __init__(self, spec: dict):
        self.x_min = float(spec["x_min"])
        self.x_max = float(spec["x_max"])
        self.width = float(spec["width"])
        self.deck_y = float(spec["deck_y"])
        self.speed = float(spec.get("speed", SLIDE_SPEED))
        self.left = self.x_min
        self.dir = 1
        self.active = False
        self.enabled = False            # set from the flow_routed flag each tick
        self.pause = 0.0
        self.last_dx = 0.0

    def y_at(self, x: float) -> Optional[float]:
        if self.enabled and self.active and self.left - 2 <= x <= self.left + self.width + 2:
            return self.deck_y
        return None

    def top_delta(self) -> float:
        return 0.0

    def dx_dy(self):
        return self.last_dx, 0.0

    @property
    def at_far_dock(self) -> bool:
        return self.left >= self.x_max - 0.5

    def update(self, dt: float):
        if not self.active:
            self.last_dx = 0.0
            return
        if self.pause > 0:
            self.pause = max(0.0, self.pause - dt)
            self.last_dx = 0.0
            return
        old = self.left
        self.left += self.dir * self.speed * dt
        if self.left >= self.x_max:
            self.left, self.dir, self.pause = self.x_max, -1, SLIDE_PAUSE
        elif self.left <= self.x_min:
            self.left, self.dir, self.pause = self.x_min, 1, SLIDE_PAUSE
        self.last_dx = self.left - old


class Interaction:
    def __init__(self, iid: str, pos, label: str, action: str, rx: float = 90, ry: float = 120,
                 visible_if: Optional[str] = None, visible_fn=None):
        self.id = iid
        self.pos = (float(pos[0]), float(pos[1]))
        self.label = label
        self.action = action
        self.rx = rx
        self.ry = ry
        self.visible_if = visible_if          # flag expression: 'name', '!name', 'a&!b'
        self.visible_fn = visible_fn          # extra live check (for example, lift state)

    def in_range(self, x: float, y: float) -> bool:
        return abs(x - self.pos[0]) <= self.rx and abs(y - self.pos[1]) <= self.ry

    def distance(self, x: float, y: float) -> float:
        return math.hypot(x - self.pos[0], y - self.pos[1])


class Room:
    def __init__(self, key: str, spec: dict):
        self.key = key
        self.image = "level02/backgrounds/%s.png" % key
        self.world_w = int(spec["native_size"][0])
        self.surfaces = [P.Surface(id="%s_%d" % (key, i), pts=[(float(x0), float(y)), (float(x1), float(y))])
                         for i, (x0, x1, y) in enumerate(spec["surfaces"])]
        self.spawn = (float(spec["spawn"][0]), float(spec["spawn"][1]))
        self.walls: List[P.Wall] = []
        self.ladders: List[tuple] = []
        self.hazards: List[TimedHazard] = []
        self.revealed: List[P.Surface] = []      # appear with a flag (basin floor after drainage)
        self.interactions: List[Interaction] = []
        self.basin: Optional[WaterBasin] = None
        self.lift: Optional[VerticalLift] = None
        self.slide: Optional[SlidingDeck] = None


# Level
class Level02:
    """All of Level 02."""

    LEVEL_ID = "level02"
    WORLD_H = 724

    def __init__(self, spec_path: str = SPEC_PATH):
        with open(spec_path, encoding="utf-8") as f:
            self.spec = json.load(f)
        rs = self.spec["rooms"]
        self.rooms: Dict[str, Room] = {k: Room(k, rs[k]) for k in ROOM_ORDER}
        self._build_station()
        self._build_lift_room()
        self._build_dark_room()
        self._build_vault()
        self.state = LevelState()
        self.state.room = ROOM_ORDER[0]
        self.room = self.rooms[ROOM_ORDER[0]]
        self.player = P.Body()
        self.puzzle = PipePuzzle()
        self.events: List[dict] = []
        self.dialogue_queue: List[str] = []
        self.puzzle_open = False
        self.modal = None
        self.game_over = False
        self.level_complete = False
        self.kill_y = FALL_Y
        self.damage_cd = 0.0
        self.time = 0.0
        self.last_checkpoint = self.room.spawn
        self._enter_room(ROOM_ORDER[0], self.room.spawn)

    # Build
    def _build_station(self):
        r = self.rooms["station_entrance"]
        rs = self.spec["rooms"]["station_entrance"]
        w = rs["water"]
        x0, y0, x1, y1 = w["bounds"]
        r.basin = WaterBasin((x0, y0, x1 - x0, y1 - y0), w["high_y"], w["low_y"])
        r.revealed = [P.Surface(id="basin_floor", pts=list(BASIN_FLOOR), enabled=False)]
        r.ladders = [LADDER]
        r.hazards = [TimedHazard(JET_RECT, offset=0.0, enabled_if="drained")]
        r.interactions = [
            Interaction("drain_valve", rs["drain_control"], "Drain", "drain1"),
            Interaction("seal_chest", SEAL_CHEST, "Open", "seal_chest", rx=75, ry=90,
                        visible_if="drained&!seal"),
            Interaction("seal_socket", SEAL_SOCKET, "Install", "install_seal", rx=90, ry=90,
                        visible_if="seal&!drainage"),
            Interaction("charger", rs["charger"], "Recharge", "recharge"),
            Interaction("station_exit", rs["exit"], "Enter", "exit_station"),
        ]

    def _build_lift_room(self):
        r = self.rooms["water_channel_lift"]
        rs = self.spec["rooms"]["water_channel_lift"]
        r.lift = VerticalLift(rs["lift"])     # the shaft water follows the deck (lift.water_y)
        r.walls = [P.Wall(id="lift_grille", rect=LIFT_GRILLE, enabled_if="!lift_docked",
                          message="The safety grille is closed.")]
        r.hazards = [TimedHazard(STEAM_RECT, offset=1.6)]
        lift = r.lift
        r.interactions = [
            Interaction("lift_arm", (rs["lift_control"][0], 328), "Arm lift", "lift_arm", visible_fn=lambda: lift.state == VerticalLift.IDLE_LOW),
            Interaction("lift_lower", LIFT_LOWER, "Lower", "lift_lower", rx=120, ry=110,
                        visible_fn=lambda: lift.state == VerticalLift.UP and not self.flag("pressure")),
            Interaction("regulator", (REGULATOR[0], REGULATOR[1] - 45), "Activate", "regulator",
                        rx=90, ry=110),
            Interaction("lift_exit", rs["exit"], "Enter", "exit_lift"),
        ]

    def _build_dark_room(self):
        r = self.rooms["dark_passage_machinery"]
        rs = self.spec["rooms"]["dark_passage_machinery"]
        r.slide = SlidingDeck(rs["moving_platform"])
        r.hazards = [TimedHazard(CURRENT_RECT, always=True, enabled_if="!flow_routed"),
                     TimedHazard(THORN_RECT, always=True)]
        r.walls = [P.Wall(id="flow_gate", rect=GATE_RECT, enabled_if="!platform_docked",
                          message="The safety grille is closed.")]
        r.interactions = [
            Interaction("dark_charger", rs["charger"], "Recharge", "recharge"),
            Interaction("valve_water", (VALVES[0][1], 345), "Turn", "valve_water", rx=45, ry=80),
            Interaction("valve_waves", (VALVES[1][1], 345), "Turn", "valve_waves", rx=45, ry=80),
            Interaction("valve_diamond", (VALVES[2][1], 345), "Turn", "valve_diamond", rx=45, ry=80),
            Interaction("controller", (CONTROLLER[0], CONTROLLER[1] - 65), "Activate", "controller",
                        rx=90, ry=110),
            Interaction("dark_exit", rs["exit"], "Enter", "exit_dark"),
        ]

    def _build_vault(self):
        r = self.rooms["main_drainage_vault"]
        rs = self.spec["rooms"]["main_drainage_vault"]
        bx = float(rs["barrier_x"])

        r.walls = [P.Wall(id="barrier", rect=(bx - 8, 230, 16, 185), enabled_if="!puzzle_solved")]
        r.interactions = [
            Interaction("pump_control", rs["puzzle_control"], "Use", "puzzle"),
            Interaction("blue_key", rs["key_center"], "Collect", "key", rx=70, ry=110,
                        visible_if="puzzle_solved&!key_collected"),
            Interaction("vault_exit", rs["exit"], "Enter", "exit_vault"),
        ]

    # State
    def flag(self, name: str) -> bool:
        return self.state.flag(name)

    def set_flag(self, name: str, value: bool = True):
        self.state.flags[name] = value

    def _flag_expr(self, expr: str) -> bool:
        """'name', '!name' or 'a&!b' (all parts must hold)."""
        for part in expr.split("&"):
            part = part.strip()
            neg = part.startswith("!")
            val = self.flag(part.lstrip("!"))
            if val == neg:
                return False
        return True

    def systems_ready(self) -> bool:
        return self.flag("drainage") and self.flag("pressure") and self.flag("flow")

    def _say(self, key: str):
        if not self.state.said.get(key):
            self.state.said[key] = True
            self.dialogue_queue.append(LINES[key])

    def _emit(self, **ev):
        self.events.append(ev)

    # Rooms
    def _enter_room(self, key: str, spawn):
        self.room = self.rooms[key]
        self.state.room = key
        self.player.place(float(spawn[0]), float(spawn[1]))
        self.last_checkpoint = (float(spawn[0]), float(spawn[1]))
        self._emit(type="room", room=key)
        if key == "station_entrance":
            self._say("station_intro")
        elif key == "water_channel_lift":
            self._say("lift_intro")
        elif key == "dark_passage_machinery":
            self._say("dark_intro")
        elif key == "main_drainage_vault":
            self._say("vault_intro")

    def transition(self, dest: str, spawn):
        self._emit(type="fade")
        self._enter_room(dest, spawn)
        self._emit(type="save_request")

    def physics_world(self) -> P.PhysicsWorld:
        r = self.room
        walls = []
        for w in r.walls:
            w.enabled = self._flag_expr(w.enabled_if) if w.enabled_if else True
            walls.append(w)


        surfaces = []
        if r.lift is not None:
            surfaces.append(r.lift)
        if r.slide is not None:
            r.slide.enabled = r.slide.active = self.flag("flow_routed")
            surfaces.append(r.slide)
        for s in r.revealed:
            s.enabled = self.flag("drained")
            surfaces.append(s)
        surfaces.extend(r.surfaces)
        return P.PhysicsWorld(surfaces=surfaces, walls=walls, platforms=[], ladders=list(r.ladders) if r.key != "station_entrance" or self.flag("drained") else [],
                              min_x=0.0, max_x=float(r.world_w), kill_y=self.kill_y)

    # Update
    def update(self, dt: float, intent: P.Intent):
        if self.game_over or self.level_complete:
            return
        self.damage_cd = max(0.0, self.damage_cd - dt)

        if self.puzzle.tick(dt):
            self.puzzle_open = False
            self._lose_heart("puzzle")
            self._say("puzzle_timeout")
            self._emit(type="puzzle_timeout")
            if self.game_over:
                return

        frozen = self.puzzle_open
        if frozen:
            intent = P.Intent()                     # world frozen while the pump panel is open
        else:
            self.time += dt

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
            self.state.energy = max(0.0, self.state.energy - C.ENERGY_DRAIN_PER_SEC * dt)
            if self.state.energy <= 0.0:
                self.state.lantern_on = False
                self._emit(type="lantern_off", reason="empty")

        if not frozen:
            self._update_rooms(dt)
            self._check_hazards()

        if self.player.y > self.kill_y:
            self._lose_heart("fall")
            self._respawn()

    def _update_rooms(self, dt: float):
        station = self.rooms["station_entrance"]
        station.basin.update(dt)
        if not self.flag("drained") and station.basin.progress >= 1.0 and self.room.key == "station_entrance":
            self.set_flag("drained")
            self._say("drained")
            self._emit(type="drained")
        if self.room.lift is not None:
            self._update_lift(dt)
        if self.room.slide is not None:
            self._update_slide(dt)
        if self.room.key == "dark_passage_machinery":
            self._update_clue()
        if self.room.key == "station_entrance" and not self.flag("drained"):
            self._check_deep_water()

    def _update_lift(self, dt: float):
        lift = self.room.lift
        rider = self.player.grounded and self.player.support is lift
        for ev in lift.update(dt, rider):
            if ev == "arrived_low":
                self._emit(type="lift_arrive")
        if lift.state == VerticalLift.UP and rider and not self.flag("lift_docked"):
            self.set_flag("lift_docked")
            self.last_checkpoint = (1610.0, 335.0)
            self._say("lift_docked")
            self._emit(type="lift_arrive")
            self._emit(type="save_request")

    def _update_slide(self, dt: float):
        slide = self.room.slide
        slide.update(dt)
        rider = self.player.grounded and self.player.support is slide
        if slide.active and slide.at_far_dock and rider and not self.flag("platform_docked"):
            self.set_flag("platform_docked")
            slide.pause = max(slide.pause, 2.5)
            self.last_checkpoint = (1545.0, 435.0)
            self._say("gate_open")
            self._emit(type="dock")
            self._emit(type="save_request")

    def _update_clue(self):
        """The water clue shows only when the lantern is lit nearby."""
        if self.flag("clue_seen") or not self.state.lantern_on or self.state.energy <= 0:
            return
        px, py = self.player.x, self.player.y - self.player.h / 2
        if math.hypot(px - CLUE_POS[0], py - CLUE_POS[1]) <= CLUE_RADIUS:
            self.set_flag("clue_seen")
            self._say("clue_found")
            self._emit(type="clue_seen")

    def _check_deep_water(self):
        """Before drainage the basin is deep water: one heart, back to the checkpoint."""
        x0, x1 = DEEP_WATER_X
        if x0 <= self.player.x <= x1 and self.player.y > DEEP_WATER_TOP:
            self.damage("water")
            self._respawn()

    def _check_hazards(self):
        hb = self.player.hitbox()
        for hz in self.room.hazards:
            if hz.enabled_if and not self._flag_expr(hz.enabled_if):
                continue
            if hz.phase(self.time) == "active" and P.rect_overlap(hb, hz.rect):
                if self.room.key == "dark_passage_machinery" and hz.rect == THORN_RECT:
                    self.damage("thorns")
                    self._respawn()
                else:
                    self.damage("hazard")
                return

    def _lose_heart(self, source: str):
        """Exactly one heart."""
        self.state.hearts = max(0, self.state.hearts - 1)
        self.damage_cd = DAMAGE_COOLDOWN
        self._emit(type="damage", source=source, hearts=self.state.hearts)
        if self.state.hearts <= 0:
            self.game_over = True
            self._emit(type="game_over")

    def damage(self, source: str):
        if self.damage_cd > 0:
            return
        self._lose_heart(source)

    def _respawn(self):
        x, y = self.last_checkpoint
        self.player.place(x, y)
        self._emit(type="respawn")

    # Interaction
    def triggers_in_range(self) -> List[Interaction]:
        px, py = self.player.x, self.player.y - self.player.h / 2
        out = []
        for it in self.room.interactions:
            if it.visible_if and not self._flag_expr(it.visible_if):
                continue
            if it.visible_fn is not None and not it.visible_fn():
                continue
            if it.id.startswith("valve_") and (self.flag("flow_routed") or not self.state.lantern_on or self.state.energy <= 0):
                continue
            if it.in_range(px, py):
                out.append(it)
        out.sort(key=lambda it: it.distance(px, py))
        return out

    def prompt(self) -> Optional[str]:
        if self.puzzle_open or self.game_over or self.level_complete:
            return None
        cands = self.triggers_in_range()
        return cands[0].label if cands else None

    def prompt_info(self):
        label = self.prompt()
        if label is None:
            if self.room.key == "dark_passage_machinery" and not self.flag("flow_routed") and not self.state.lantern_on and self.state.energy > 0:
                return ("L", "Light lantern")
            if self.room.key == "station_entrance" and self.flag("drained") and abs(self.player.x - (LADDER[0]+LADDER[2]/2)) < 55 and self.player.y > LADDER[1] + 15:
                return ("W", "Climb ladder")
            return None
        return ("E", label)

    def interact(self):
        if self.puzzle_open or self.game_over or self.level_complete:
            return
        cands = self.triggers_in_range()
        if not cands:
            return
        it = cands[0]
        getattr(self, "_act_" + it.action, self._act_unknown)(it)

    def _act_unknown(self, it):
        self._emit(type="click")

    def _act_recharge(self, it):
        if self.state.energy >= C.ENERGY_MAX:
            self._say("charger_full")
            return
        self.state.energy = C.ENERGY_MAX
        self._say("charger_used")
        self._emit(type="recharge")


    def _act_drain1(self, it):
        if self.flag("drain1"):
            self._say("drain_done")
            return
        self.set_flag("drain1")
        self.rooms["station_entrance"].basin.start_draining()
        self._say("drain_started")
        self._emit(type="drain", which="drain1")

    def _act_seal_chest(self, it):
        if not self.flag("drained") or self.flag("seal"):
            return
        self.set_flag("seal")
        self._say("seal_found")
        self._emit(type="seal_taken")

    def _act_install_seal(self, it):
        if not self.flag("seal") or self.flag("drainage"):
            return
        self.set_flag("drainage")
        self._say("drainage_done")
        self._emit(type="seal_installed")
        self._emit(type="save_request")

    def _act_exit_station(self, it):
        if not self.flag("drainage"):
            self._say("need_seal")
            self._emit(type="blocked")
            return
        self.transition("water_channel_lift", self.spec["rooms"]["water_channel_lift"]["spawn"])


    def _act_lift_arm(self, it):
        lift = self.room.lift
        if lift.state == VerticalLift.UP:
            return
        if lift.state == VerticalLift.IDLE_LOW:
            lift.arm()
            self._say("lift_wait")
            self._emit(type="lift_arm")
            return
        self._emit(type="blocked")

    def _act_lift_lower(self, it):
        lift = self.room.lift
        if lift.state in (VerticalLift.UP, VerticalLift.RISING, VerticalLift.ARMED):
            lift.lower()
            self._emit(type="lift_move")
        else:
            self._emit(type="blocked")

    def _act_regulator(self, it):
        if self.flag("pressure"):
            self._say("pressure_done")
            return
        if not self.flag("lift_docked"):
            self._say("need_lift")
            self._emit(type="blocked")
            return
        self.set_flag("pressure")
        self._say("pressure_done")
        self._emit(type="regulator_on")
        self._emit(type="save_request")

    def _act_exit_lift(self, it):
        if not self.flag("pressure"):
            self._say("need_pressure")
            self._emit(type="blocked")
            return
        self.transition("dark_passage_machinery", self.spec["rooms"]["dark_passage_machinery"]["spawn"])


    def _act_valve_water(self, it):
        self._valve("water")

    def _act_valve_waves(self, it):
        self._valve("waves")

    def _act_valve_diamond(self, it):
        self._valve("diamond")

    def _valve(self, kind: str):
        if not self.flag("clue_seen") or not self.state.lantern_on or self.state.energy <= 0:
            self._say("need_clue")
            self._emit(type="blocked")
            return
        if self.flag("flow_routed"):
            self._say("routed_done")
            return
        if kind != "waves":
            self._say("valve_wrong")
            self._emit(type="valve_wrong")
            self.damage("wrong_rune")
            return
        self.set_flag("flow_routed")
        self.room.slide.pause = 2.5
        self.last_checkpoint = (785.0, 385.0)
        self._say("flow_routed")
        self._emit(type="valve_correct")
        self._emit(type="save_request")

    def _act_controller(self, it):
        if self.flag("flow"):
            self._say("flow_done")
            return
        if not self.flag("platform_docked"):
            self._say("need_platform")
            self._emit(type="blocked")
            return
        self.set_flag("flow")
        self._say("flow_done")
        self._emit(type="controller_on")
        self._emit(type="save_request")

    def _act_exit_dark(self, it):
        if not self.flag("flow"):
            self._say("need_flow")
            self._emit(type="blocked")
            return
        self.transition("main_drainage_vault", self.spec["rooms"]["main_drainage_vault"]["spawn"])


    def _act_puzzle(self, it):
        if self.flag("puzzle_solved"):
            self._say("pump_running")
            return
        if not self.systems_ready():
            self._say("pump_locked")
            self._emit(type="blocked")
            return
        self.puzzle_open = True
        self._emit(type="puzzle_open")

    def _act_key(self, it):
        if self.flag("key_collected") or not self.flag("puzzle_solved"):
            return
        self.set_flag("key_collected")
        self._say("key_found")
        self._emit(type="key_collected", reward="blue_key")

    def _act_exit_vault(self, it):
        if not self.flag("key_collected"):
            self._say("need_key")
            self._emit(type="blocked")
            return
        self.level_complete = True
        self._emit(type="level_complete")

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

    # Puzzle
    def puzzle_click(self, r: int, c: int):
        if not self.puzzle_open or not self.puzzle.can_rotate:
            return
        solved = self.puzzle.rotate(r, c)
        self._emit(type="pipe_turn")
        if solved:
            self.set_flag("puzzle_solved")
            self.puzzle_open = False
            self._say("puzzle_solved")
            self._emit(type="pump_on")
            self._emit(type="save_request")

    def puzzle_start(self):
        if self.puzzle.start():
            self._emit(type="pipe_start")

    def puzzle_restart(self):
        self.puzzle.restart()

    def puzzle_close(self):
        self.puzzle_open = False

    # Save/load
    def snapshot(self) -> dict:
        d = self.state.to_dict()
        d["checkpoint"] = list(self.last_checkpoint)
        d["lift_top"] = self.rooms["water_channel_lift"].lift.top
        return d

    def restore(self, d: dict):
        self.state = LevelState.from_dict(d)
        room = self.state.room if self.state.room in self.rooms else ROOM_ORDER[0]
        self.room = self.rooms[room]
        lift = self.rooms["water_channel_lift"].lift
        if "lift_top" in d:
            lift.top = float(d["lift_top"])
            lift.prev_top = lift.top
            lift.state = VerticalLift.UP if lift.top <= lift.high + 0.5 else VerticalLift.IDLE_LOW
        st = self.rooms["station_entrance"].basin
        if self.flag("drained"):
            st.set_drained()
        slide = self.rooms["dark_passage_machinery"].slide
        slide.active = self.flag("flow_routed")
        cp = d.get("checkpoint") or self.room.spawn
        self.last_checkpoint = (float(cp[0]), float(cp[1]))
        self.player.place(*self.last_checkpoint)
        self.puzzle = PipePuzzle()
        self.puzzle_open = False
        self.level_complete = False
        self.game_over = False


LINES = {
    "station_intro": "Drain the basin, then find the seal.",
    "drain_started": "The basin is draining.",
    "drain_done": "The basin is already drained.",
    "drained": "The basin is dry. Find the seal.",
    "seal_found": "Climb back using the ladder.",
    "need_seal": "Install the seal first.",
    "drainage_done": "Drainage restored.",
    "lift_intro": "Watch the steam before crossing.",
    "lift_wait": "Step onto the lift.",
    "lift_docked": "Ride the lift to the regulator.",
    "need_lift": "Ride the lift to the top.",
    "pressure_done": "Pressure restored.",
    "need_pressure": "Activate the regulator first.",
    "dark_intro": "Light your lantern. Find the symbol.",
    "clue_found": "Match the hidden water symbol.",
    "need_clue": "Light your lantern. Find the clue.",
    "flow_routed": "Ride the platform over the thorns.",
    "routed_done": "The current is redirected.",
    "valve_wrong": "Wrong symbol! A heart is lost.",
    "gate_open": "The gate is open.",
    "need_platform": "Ride the platform to unlock the gate.",
    "flow_done": "Flow restored.",
    "need_flow": "Activate the flow controller first.",
    "vault_intro": "Restore the pump, then take the key.",
    "pump_locked": "Restore the other systems first.",
    "pump_running": "The pump is running.",
    "puzzle_solved": "The barrier is gone. Take the key.",
    "puzzle_timeout": "Time is up. You lost a heart.",
    "key_found": "The Blue Generator Key!",
    "need_key": "Get the key first.",
    "charger_used": "Energy restored.",
    "charger_full": "Your lantern is already full.",
    "lantern_empty": "Out of energy. Recharge at the stone.",
}
