"""Broken Crossing gameplay."""
import json
import os
import re
from typing import Dict, List, Optional

from . import config as C
from . import physics as P
from .entities import Lift, Thorn
from .state import LevelState

SPEC_PATH = os.path.join(C.DATA, "level01_spec.json")


HUB_SURFACES = ["bank_left", "bank_right"]
CHALLENGE_SURFACES = ["entry_ledge", "pillar_low", "pillar_mid", "upper_left", "lower_floor",
                      "lever_shelf", "lift_pit", "stairs_backdrop", "upper_right"]
CHALLENGE_DROPPABLE = {"entry_ledge", "pillar_low", "pillar_mid", "upper_left", "lever_shelf",
                       "lift_pit", "upper_right"}
CHALLENGE_NOT_WALKABLE = {"stairs_backdrop"}

HOLLOW_CORRECT_CHEST = 1
HOLLOW_DOORS = ["door1", "door2", "door3"]
CORRECT_DOOR = "door2"


def eval_condition(expr: str, ctx: Dict[str, object]) -> bool:
    if not expr:
        return True
    names = set(re.findall(r"[A-Za-z_]\w*", expr)) - {"and", "or", "not", "True", "False"}
    env = {n: ctx.get(n, False) for n in names}
    env["__builtins__"] = {}
    return bool(eval(expr, env))


def normalize_trigger(t: dict) -> dict:
    out = dict(t)
    out.setdefault("priority", 1)
    tid = t["id"]
    eff = t.get("effect", "")
    if "destination" in t:
        dest = t["destination"]
        names = {"hub": "Return", "challenge": "Enter", "hollow": "Enter"}
        out.update(action="transition", dest=dest, spawn=t.get("spawn_feet"),
                   prompt=names[dest])

        out["needs_lantern"] = dest in ("challenge", "hollow")
        return out
    if eff.startswith("energy=100") and "crystal" in eff:
        out.update(action="hollow_charge", prompt="Recharge")
    elif eff.startswith("energy=100"):
        out.update(action="charge", prompt="Recharge")
    elif eff == "inspect_or_repair":
        out.update(action="bridge", prompt_expr="bridge")
    elif eff == "memory_puzzle":
        out.update(action="memory_gate", prompt="Open Memory Gate")
    elif eff == "collect_rope_once":
        out.update(action="rope_chest", prompt="Open", visible_if="not rope")
    elif eff == "activate_lift":
        out.update(action="lever", prompt="Activate")
    elif eff == "collect_planks_once":
        out.update(action="planks_chest", prompt="Open", visible_if="not planks")
    elif eff == "wrong_door_hint":
        out.update(action="door", prompt="Examine")
    elif eff == "two_chest_modal":
        out.update(action="door", prompt="Open")
    else:
        out.update(action="unknown", prompt="Use")
    out["id"] = tid
    return out


class Room:

    def __init__(self, key: str, spec: dict, world_w: int):
        self.key = key
        self.name = {"hub": "Central Hub", "challenge": "Thorn & Lift Route",
                     "hollow": "Hidden Hollow"}[key]
        self.image = spec["image"]
        self.spawn = tuple(spec["spawn_feet"])
        self.world_w = world_w
        self.min_x = 40.0
        self.max_x = world_w - 40.0
        self.surfaces: List[P.Surface] = []
        self.walls: List[P.Wall] = []
        self.triggers: List[dict] = []
        self.placements: List[dict] = list(spec.get("placements", []))
        self.checkpoints: List[tuple] = []
        self.thorns: List[Thorn] = []
        self.runes: List[dict] = []
        self.lift: Optional[Lift] = None
        self.lift_spec = None
        self._build(spec)

    def _build(self, spec: dict):
        if self.key == "hub":
            walks = spec["walk_surfaces"]
            self.surfaces.append(P.Surface("bank_left", [tuple(p) for p in walks[0]]))
            self.surfaces.append(P.Surface("bridge_deck", [tuple(p) for p in spec["conditional_surface"]],
                                           enabled=False))
            self.surfaces.append(P.Surface("bank_right", [tuple(p) for p in walks[1]]))
            lb = spec["locked_boundary"]

            self.walls.append(P.Wall("bridge_lock", (lb["x"], -400.0, 200.0, 1500.0),
                                     enabled_if="not bridge_repaired"))
            self.checkpoints = [(100, 416), (700, 416), (1200, 396), (1800, 400)]
        elif self.key == "challenge":
            walks = spec["walk_surfaces"]

            for i, pts in enumerate(walks):
                name = CHALLENGE_SURFACES[i]
                if name in CHALLENGE_NOT_WALKABLE:
                    continue
                self.surfaces.append(P.Surface(name, [tuple(p) for p in pts],
                                               droppable=name in CHALLENGE_DROPPABLE))
            self.walls += [
                P.Wall("lower_left_wall", (430, 560, 40, 200)),
                P.Wall("shelf_face", (1190, 558, 40, 200)),
                P.Wall("pit_right_wall", (1668, 318, 40, 420)),
            ]
            self.checkpoints = [(250, 470), (1000, 650), (1300, 558)]
            for th in spec["moving_hazards"]:
                self.thorns.append(Thorn(th))
            self.lift_spec = spec["moving_platforms"][0]
            self.lift = Lift(self.lift_spec)
        elif self.key == "hollow":
            walks = spec["walk_surfaces"][0]
            self.surfaces.append(P.Surface("hollow_floor", [tuple(p) for p in walks]))
            self.checkpoints = [(300, 526), (1000, 540), (1700, 534)]
            self.runes = [p for p in spec["placements"] if p["id"].startswith("rune_")]
        self.triggers = [normalize_trigger(t) for t in spec["triggers"]]
        if self.key == "hub":

            self.triggers.append({"id": "golden_key", "rect": [1975, 320, 70, 90], "action": "take_key", "priority": 3,
                                  "prompt": "Collect", "visible_if": "memory_solved and not key_collected"})
        if self.key == "challenge":

            self.triggers.append({"id": "safe_return_lower", "rect": [470, 600, 720, 60],
                                  "action": "transition", "dest": "hub", "spawn": [495, 412],
                                  "prompt": "Return", "priority": 0})
        for t in self.triggers:
            t.setdefault("priority", 1)


class LevelOne:
    """The whole level: rooms, persistent flags, moving things and rules."""

    WORLD_W = 2172
    LEVEL_ID = "level01"

    def __init__(self, spec_path: str = SPEC_PATH):
        with open(spec_path, "r", encoding="utf-8") as f:
            self.spec = json.load(f)
        self.rooms: Dict[str, Room] = {
            key: Room(key, self.spec["rooms"][key], self.WORLD_W) for key in ("hub", "challenge", "hollow")
        }
        self.puzzle_cfg = self.spec["puzzle"] if "puzzle" in self.spec else {}
        self.hud = self.spec["hud"]
        self.state = LevelState()
        self.state.room = "hub"
        self.room = self.rooms["hub"]
        self.player = P.Body()
        self.events: List[dict] = []
        self.dialogue_queue: List[str] = []
        self.modal: Optional[str] = None          # "hollow_chests" when the chest choice is open
        self.puzzle_open = False
        self.game_over = False
        self.level_complete = False
        self.hook_taken = False
        self._cave_line_live = False      # Nir's correct-cave line may still be on screen
        self.chest_opened = False          # correct chest is open; hook waits to be taken
        self.kill_y = 760.0
        self.damage_cd = 0.0
        self.hurt_lock = 0.0
        self.time = 0.0
        self.room_fade_request = False
        self._enter_room("hub", self.rooms["hub"].spawn)
        self.player.place(*self.rooms["hub"].spawn)
        self.state.x, self.state.y = self.rooms["hub"].spawn
        self.last_checkpoint = self.rooms["hub"].spawn

    # State
    def flag(self, name: str) -> bool:
        return self.state.flag(name)

    def set_flag(self, name: str, value: bool = True):
        self.state.flags[name] = value

    def ctx(self) -> dict:
        d = dict(self.state.flags)
        d["energy"] = self.state.energy
        d["lantern_on"] = self.state.lantern_on
        d["hearts"] = self.state.hearts
        d["bridge_repaired"] = self.flag("bridge_repaired")
        d["bridge_inspected"] = self.flag("bridge_inspected")
        d["memory_solved"] = self.flag("memory_solved")
        d["key_collected"] = self.flag("key_collected")
        d["rope"] = self.flag("rope")
        d["planks"] = self.flag("planks")
        d["hook"] = self.hook_taken
        d["lift_ridden"] = self.flag("lift_ridden")
        d["lever_active"] = bool(self.room_lift() and self.rooms["challenge"].lift.state != Lift.IDLE)
        d["rune_crystal_seen"] = self.flag("rune_crystal_seen")
        for i, h in enumerate(HOLLOW_DOORS, start=1):
            d["near_" + h] = self.near_door(h)          # e.g. near_door1
            d["near_door_%d" % i] = self.near_door(h)
        return d

    def near_door(self, door: str) -> bool:
        if self.room.key != "hollow":
            return False
        for t in self.room.triggers:
            if t["id"] == door:
                return self.player_in_rect(t["rect"])
        return False

    def room_lift(self):
        return self.rooms["challenge"].lift

    # Geometry
    def player_in_rect(self, rect) -> bool:
        bx, by, bw, bh = self.player.hitbox()
        cx, cy = bx + bw / 2, by + bh / 2
        return rect[0] <= cx <= rect[0] + rect[2] and rect[1] <= cy <= rect[1] + rect[3]

    def physics_world(self) -> P.PhysicsWorld:
        r = self.room
        for s in r.surfaces:
            if s.id == "bridge_deck":
                s.enabled = self.flag("bridge_repaired")
        walls = []
        for w in r.walls:
            w.enabled = eval_condition(w.enabled_if, self.ctx()) if w.enabled_if else True
            walls.append(w)
        platforms = [r.lift] if r.lift is not None else []
        return P.PhysicsWorld(surfaces=r.surfaces, walls=walls, platforms=platforms,
                              min_x=r.min_x, max_x=r.max_x, kill_y=self.kill_y)

    # Rooms
    def _enter_room(self, key: str, spawn):
        if key == "hollow" and not self.lantern_ready():
            self.say("hollow_first_entry")
        self.room = self.rooms[key]
        self.state.room = key
        self.player.place(float(spawn[0]), float(spawn[1]))
        self.last_checkpoint = (float(spawn[0]), float(spawn[1]))
        self.player.control_lock = 0.0
        self.events.append({"type": "room", "room": key})

    def transition(self, dest: str, spawn):
        self.events.append({"type": "fade"})
        self._enter_room(dest, spawn)
        self.events.append({"type": "save_request"})

    # Update
    def update(self, dt: float, intent: P.Intent):
        """Advance the simulation by dt (called with a fixed step by the app)."""
        if self.game_over or self.level_complete:
            return
        self.time += dt
        self.damage_cd = max(0.0, self.damage_cd - dt)
        self.hurt_lock = max(0.0, self.hurt_lock - dt)
        if self.puzzle_open or self.modal:
            intent = P.Intent()                  # frozen player input while a panel is open
        world = self.physics_world()
        prev_landed = self.player.landed_speed
        self.player.landed_speed = 0.0
        P.step(self.player, intent, world, dt)
        if self.player.landed_speed > 620:
            self.events.append({"type": "land_hard"})
        elif self.player.landed_speed > 0:
            self.events.append({"type": "land"})
        if self.player.jumped:
            self.events.append({"type": "jump"})
            self.player.jumped = False
        if self.player.hit_wall is not None and intent.move != 0:
            pass

        # Lantern and energy
        if self.state.lantern_on:
            self.state.energy = max(0.0, self.state.energy - C.ENERGY_DRAIN_PER_SEC * dt)
            if self.state.energy <= 0.0:
                self.state.lantern_on = False
                self.events.append({"type": "lantern_off", "reason": "empty"})

        # Room specific moving things
        if self.room.key == "challenge":
            self._update_challenge(dt)
        self._update_runes()
        self._update_hub_hint()

        # Checkpoints
        if self.player.grounded:
            for cx, cy in self.room.checkpoints:
                if abs(self.player.x - cx) < 40 and abs(self.player.y - cy) < 30:
                    self.last_checkpoint = (cx, cy)

        # Falls and hazards
        if self.player.y > self.kill_y:
            self.damage("fall")
            self._respawn()
            return
        self._check_thorns()

    def _update_challenge(self, dt: float):
        for th in self.room.thorns:
            th.update(dt)
        lift = self.room.lift
        rider = self.player.grounded and self.player.support is lift
        ev = lift.update(dt, rider)
        if ev == "lift_start":
            self.events.append({"type": "lift_move"})
        elif ev == "lift_ridden":
            if not self.flag("lift_ridden"):
                self.set_flag("lift_ridden")
                self.say("lift_ridden")
            self.events.append({"type": "lift_arrive"})
        elif ev == "lift_top":
            self.events.append({"type": "lift_arrive"})
            self.say("lift_missed")
        elif ev == "lift_home":
            self.events.append({"type": "lift_arrive"})

    def _update_runes(self):
        if not self.lantern_ready() and self._cave_line_live:
            self._cancel_cave_line()
        if self.room.key != "hollow":
            return
        if self.lantern_ready() and self.near_door(CORRECT_DOOR) and not self.flag("rune_crystal_seen"):
            self.set_flag("rune_crystal_seen")
            self.say("cave_right")
            self._cave_line_live = True
            self.events.append({"type": "cave_found"})

    def _cancel_cave_line(self):
        """Lantern off or empty: drop the correct-cave line immediately, even if it is still queued."""
        self._cave_line_live = False
        line = DIALOGUE["cave_right"]
        self.dialogue_queue = [x for x in self.dialogue_queue if x != line]
        self.events.append({"type": "guidance_cancel", "text": line})

    def _update_hub_hint(self):
        """After the bridge inspection, one lantern hint when Lumina walks up to a hub route."""
        if self.room.key != "hub" or self.flag("hub_lantern_hint") or self.lantern_ready():
            return
        if not self.flag("bridge_inspected"):
            return
        px, py = self.player.x, self.player.y
        for t in self.room.triggers:
            if not t.get("needs_lantern"):
                continue
            x, y, w, h = t["rect"]
            if x - 160 <= px <= x + w + 160 and y - 160 <= py <= y + h + 160:
                self.set_flag("hub_lantern_hint")
                self.say("hub_lantern_hint")
                return

    def _check_thorns(self):
        if self.room.key != "challenge" or self.hurt_lock > 0 or self.damage_cd > 0:
            return
        bx, by, bw, bh = self.player.hitbox()
        for th in self.room.thorns:
            rect = th.danger_rect()
            if rect is None:
                continue
            if P.rect_overlap((bx, by, bw, bh), rect):
                self.damage("thorn")
                self.player.vx = -180 * (1 if self.player.x > th.x else -1)
                self.player.vy = -240
                self.player.grounded = False
                self.player.support = None
                self.hurt_lock = 0.28
                return

    def damage(self, source: str):
        if self.damage_cd > 0:
            return
        self.state.hearts = max(0, self.state.hearts - 1)
        self.damage_cd = 1.5
        self.events.append({"type": "damage", "source": source, "hearts": self.state.hearts})
        if self.state.hearts <= 0:
            self.game_over = True
            self.events.append({"type": "game_over"})

    def _respawn(self):
        x, y = self.last_checkpoint
        self.player.place(x, y)
        self.events.append({"type": "respawn"})

    # Dialogue
    def say(self, key: str):
        """Nir speaks."""
        if self.state.said.get(key):
            return
        self.state.said[key] = True
        self.dialogue_queue.append(DIALOGUE[key])

    # Prompts
    CHEST_FLAGS = {"rope_chest": "rope", "planks_chest": "planks"}

    def _trigger_visible(self, t: dict) -> bool:

        if t.get("needs_lantern") and not self.flag("bridge_inspected"):
            return False

        if t.get("action") == "door":
            if t["id"] != CORRECT_DOOR or not (self.lantern_ready() and self.flag("rune_crystal_seen")):
                return False
        if t.get("visible_if") and not eval_condition(t["visible_if"], self.ctx()):
            return False
        done_flag = self.CHEST_FLAGS.get(t.get("action"))
        if done_flag and self.flag(done_flag):
            return False            # opened chests stop offering a prompt
        return True

    def triggers_in_range(self) -> List[dict]:
        out = []
        for t in self.room.triggers:
            if not self._trigger_visible(t):
                continue
            if t["action"] == "transition" and t.get("requires") and not self.flag(t["requires"]):
                pass
            if self.player_in_rect(t["rect"]):
                out.append(t)
        out.sort(key=lambda t: -t.get("priority", 1))
        return out

    def lantern_ready(self) -> bool:
        return bool(self.state.lantern_on and self.state.energy > 0)

    def prompt_info(self):
        """(key, label) for the one nearest interaction, or None."""
        label = self.prompt()
        if label is None:
            return None
        t = self.triggers_in_range()[0] if self.triggers_in_range() else None
        if t and t.get("needs_lantern") and not self.lantern_ready():
            return ("L", "Lantern")
        return ("E", label)

    def prompt(self) -> Optional[str]:
        if self.puzzle_open or self.modal or self.game_over or self.level_complete:
            return None
        cands = self.triggers_in_range()
        if not cands:
            return None
        t = cands[0]
        if t.get("prompt_expr"):
            return self._expr_prompt(t)
        if t["action"] == "transition" and t.get("requires") and not self.flag(t["requires"]):
            return "Inspect bridge"
        return t.get("prompt", "Use")

    def _expr_prompt(self, t) -> str:
        if t.get("action") == "bridge":
            if self.flag("bridge_repaired"):
                return "Done"
            if self.flag("bridge_inspected") and all(self.flag(k) for k in ("rope", "planks")) and self.hook_taken:
                return "Repair"
            return "Inspect"
        return ""

    # Interaction
    def interact(self):
        """E pressed."""
        if self.puzzle_open or self.game_over or self.level_complete:
            return
        if self.modal:
            return
        for t in self.triggers_in_range():
            before = len(self.events) + len(self.dialogue_queue)
            getattr(self, "_act_" + t["action"], self._act_unknown)(t)
            if len(self.events) + len(self.dialogue_queue) != before:
                return              # this trigger handled the press

    def _act_unknown(self, t):
        self.events.append({"type": "click"})

    def _act_transition(self, t):
        if t.get("needs_lantern") and not self.flag("bridge_inspected"):
            return
        if t.get("requires") and not self.flag(t["requires"]):
            self.say("door_sealed")
            self.events.append({"type": "blocked"})
            return
        if t.get("needs_lantern") and not self.lantern_ready():
            self.events.append({"type": "blocked"})
            return
        self.transition(t["dest"], t["spawn"] or self.rooms[t["dest"]].spawn)

    def _act_charge(self, t):
        self.state.energy = C.ENERGY_MAX
        self.events.append({"type": "charge"})

    def _act_bridge(self, t):
        if self.flag("bridge_repaired"):
            self.say("bridge_done")
            self.events.append({"type": "click"})
            return
        has = {k: self.flag(k) for k in ("rope", "planks")} | {"hook": self.hook_taken}
        missing = [n for n, k in (("Rope", "rope"), ("Wooden Planks", "planks"), ("Locking Hook", "hook")) if not has[k]]
        self.set_flag("bridge_inspected")
        if missing:
            self.say("bridge_inspect")
            self.events.append({"type": "repair_fail", "missing": missing})
            return
        self.set_flag("bridge_repaired")
        self.events.append({"type": "bridge_repaired"})
        self.say("bridge_repaired")
        self.events.append({"type": "save_request"})

    def _act_inspect_or_repair(self, t):
        self._act_bridge(t)

    def _act_memory_gate(self, t):
        if not self.flag("bridge_repaired"):
            self.say("gate_locked_far")
            self.events.append({"type": "blocked"})
            return
        if self.flag("memory_solved"):
            self.say("gate_open")
            self.events.append({"type": "click"})
            return
        self.puzzle_open = True
        self.events.append({"type": "open_puzzle"})

    def _act_take_key(self, t):
        if self.flag("key_collected") or not self.flag("memory_solved"):
            return
        self.set_flag("key_collected")
        self.level_complete = True
        self.events.append({"type": "key_collected"})
        self.events.append({"type": "level_complete"})

    def _act_rope_chest(self, t):
        if self.flag("rope"):
            return
        self.set_flag("rope")
        self.say("rope_found")
        self.events.append({"type": "chest_open", "reward": "rope"})

    def _act_lever(self, t):
        if not self.flag("rope"):
            self.say("lever_locked")
            self.events.append({"type": "blocked"})
            return
        lift = self.room_lift()
        if lift.activate():
            self.events.append({"type": "lever"})
            self.say("lift_board")
        else:
            self.events.append({"type": "click"})

    def _act_planks_chest(self, t):
        if self.flag("planks"):
            return
        if not self.flag("rope"):
            self.say("planks_need_rope")
            self.events.append({"type": "blocked"})
            return
        if not self.flag("lift_ridden"):
            self.say("planks_need_lift")
            self.events.append({"type": "blocked"})
            return
        self.set_flag("planks")
        self.say("planks_found")
        self.events.append({"type": "chest_open", "reward": "planks"})

    def _act_door(self, t):

        if t["id"] != CORRECT_DOOR or not self.lantern_ready() or not self.flag("rune_crystal_seen"):
            return                      # every other case gives no reward and no hint
        self.modal = "hollow_chests"
        self.events.append({"type": "open_chests"})

    def _act_hollow_charge(self, t):
        self.state.energy = C.ENERGY_MAX
        self.say("charger_clue")
        self.events.append({"type": "charge"})

    # Hollow chest modal
    def choose_chest(self, index: int):
        """First correct click opens the chest and keeps the panel up; a second click (or E) takes the hook."""
        if self.modal != "hollow_chests":
            return
        if index == HOLLOW_CORRECT_CHEST:
            if self.hook_taken:
                self.events.append({"type": "click"})
                return
            if self.chest_opened:
                self.confirm_chest()
                return
            self.chest_opened = True
            self.say("hook_found")
            self.events.append({"type": "chest_open", "reward": "hook"})
        else:
            self.say("chest_empty")
            self.events.append({"type": "chest_empty"})

    def confirm_chest(self):
        """Take the Locking Hook from the open chest (click on it or press E)."""
        if self.modal != "hollow_chests" or not self.chest_opened or self.hook_taken:
            return
        self.hook_taken = True
        self.set_flag("hook")
        self.modal = None
        self.events.append({"type": "chest_taken", "reward": "hook"})
        self.events.append({"type": "save_request"})

    def close_modal(self):
        self.modal = None
        self.events.append({"type": "click"})

    def chest_glowing(self, index: int) -> bool:
        return self.state.lantern_on and self.state.energy > 0 and index == HOLLOW_CORRECT_CHEST and not self.hook_taken

    # Lantern / lumina
    def toggle_lantern(self):
        if self.state.lantern_on:
            self.state.lantern_on = False
            self.events.append({"type": "lantern_off"})
        elif self.state.energy > 0:
            self.state.lantern_on = True
            self.events.append({"type": "lantern_on"})
        else:
            self.events.append({"type": "blocked"})
            self.say("lantern_empty")

    # Puzzle
    def puzzle_won(self):
        self.set_flag("memory_solved")
        self.puzzle_open = False
        self.say("gate_unlocked")
        self.events.append({"type": "gate_open"})
        self.events.append({"type": "save_request"})

    def puzzle_closed(self):
        self.puzzle_open = False

    def puzzle_timeout(self):
        self.puzzle_open = False
        self.damage("puzzle")

    # Serialisation
    def snapshot(self) -> dict:
        d = self.state.to_dict()
        d["hook_taken"] = self.hook_taken
        lift = self.room_lift()
        d["lift"] = {"state": lift.state, "top": lift.top, "timer": lift.timer}
        d["checkpoint"] = list(self.last_checkpoint)
        return d

    def restore(self, d: dict):
        self.state = LevelState.from_dict(d)
        self.hook_taken = bool(d.get("hook_taken", False))
        lift = self.room_lift()
        ld = d.get("lift", {})
        if ld:
            lift.state = ld.get("state", Lift.IDLE)
            lift.top = float(ld.get("top", lift.low))
            lift.prev_top = lift.top
            lift.timer = float(ld.get("timer", 0.0))
        room = self.state.room if self.state.room in self.rooms else "hub"
        self.room = self.rooms[room]
        cp = d.get("checkpoint") or self.room.spawn
        self.last_checkpoint = (float(cp[0]), float(cp[1]))
        self.player.place(*self.last_checkpoint)
        if self.flag("bridge_repaired") and room == "hub":
            self.player.grounded = False


DIALOGUE = {
    "bridge_inspect": "We need three parts.",
    "door_sealed": "The path is sealed for now.",
    "bridge_done": "The bridge holds. Let's keep going.",
    "bridge_repaired": "The bridge is whole! Let's cross.",
    "gate_locked_far": "The gate needs the bridge first.",
    "gate_open": "The gate is open.",
    "gate_unlocked": "The Memory Gate opened!",
    "rope_found": "Rope found. One part down.",
    "lever_locked": "The lever is stiff. Fix the lift first.",
    "lift_board": "Ride the lift up.",
    "lift_missed": "Stay on the lift while it rides.",
    "lift_ridden": "The lift is ready.",
    "planks_need_rope": "Get the rope first.",
    "planks_need_lift": "Ride the lift up first.",
    "planks_found": "Planks found. Two parts down.",
    "charger_clue": "Your lantern is charged.",
    "hollow_first_entry": "Use your lantern to reveal the symbols.",
    "hub_lantern_hint": "Light your lantern to reveal the paths.",
    "cave_right": "This is the right cave.",
    "chest_empty": "Empty. Try the other chest.",
    "hook_found": "The Locking Hook! Last part.",
    "lantern_empty": "Out of energy. Recharge at the stone.",
}
