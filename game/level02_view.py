"""Flooded Station drawing and input."""
import math
from typing import Optional

import pygame

from . import config as C
from . import level02_logic as L
from . import physics as P
from .assets import Fonts, Images, Sounds, load_json
from .guidance import Guidance
from .hud import HUD, visual_patch
from .level02_logic import Level02, LINES
from .level_view import Animator
from .lighting import LanternLight
from .pipes import COLS, ROWS, CONFIG as PUZZLE_CFG
from .ui import Button, Hitboxes, draw_prompt, text, wrap

VIEW_W, VIEW_H = C.LOGICAL_W, C.LOGICAL_H
PUZZLE_CELL = PUZZLE_CFG["cell_size"]
PUZZLE_ORIGIN = PUZZLE_CFG["grid_origin"]
PUZZLE_TIMER_CENTER = tuple(PUZZLE_CFG["timer_center"])
PUZZLE_BUTTONS = {k: tuple(v) for k, v in PUZZLE_CFG["buttons"].items()}

V2 = "level02/v2/"
SYSTEMS = ("drainage", "pressure", "flow", "pump")
SYSTEM_FLAG = {"drainage": "drainage", "pressure": "pressure", "flow": "flow", "pump": "puzzle_solved"}
SYSTEM_TITLE = {"drainage": "Drainage", "pressure": "Pressure", "flow": "Flow", "pump": "Main Pump"}
OBJECTIVE = {
    "drainage": "Drain the basin, then find the seal.",
    "pressure": "Ride the lift to the regulator.",
    "flow": "Find the symbol, then ride the platform.",
    "pump": "Restore the pump, then take the key.",
}
PUZZLE_HELP = "Click a pipe to turn it. Water enters from the west and must reach the east outlet."
FORWARD_KEYS = (pygame.K_SPACE, pygame.K_w, pygame.K_UP)
CLIMB_UP_KEYS = (pygame.K_w, pygame.K_UP)
CLIMB_DOWN_KEYS = (pygame.K_s, pygame.K_DOWN)


GUIDE_BY_KEY = {
    "station_intro": ["guide_valve", "guide_chest", "guide_seal"],
    "seal_found": ["guide_seal"],
    "lift_docked": ["guide_lift", "guide_pressure"],
    "dark_intro": ["objects/lantern.png"],
    "need_clue": ["objects/lantern.png"],
    "clue_found": ["guide_water", "guide_waves", "guide_valve"],
    "flow_routed": ["guide_platform"],
    "need_platform": ["guide_platform", "guide_gear"],
    "vault_intro": ["guide_pump", "guide_key"],
    "pressure_done": ["guide_pressure"],
    "flow_done": ["guide_flow"],
    "drainage_done": ["guide_seal"],
    "valve_wrong": ["guide_diamond"],
}


class MechanismHUD(HUD):
    """Shared HUD with the four-card objective strip in place of the component row."""

    STRIP_Y = 12
    CARD_W, CARD_H, CARD_GAP = 84, 70, 10

    def __init__(self, images, fonts):
        super().__init__(images, fonts)
        self.objective_rect = (430, 88, 420, 30)     # sentence sits under the strip

    def _inventory(self, screen, have):
        """have: system name -> 'locked' | 'current' | 'complete'."""
        total = len(SYSTEMS) * self.CARD_W + (len(SYSTEMS) - 1) * self.CARD_GAP
        x0 = VIEW_W // 2 - total // 2
        for i, name in enumerate(SYSTEMS):
            state = have.get(name, "locked")
            rect = (x0 + i * (self.CARD_W + self.CARD_GAP), self.STRIP_Y, self.CARD_W, self.CARD_H)
            img, pos = self.images.fit(V2 + "ui/%s_%s.png" % (name if name != "pump" else "pump", state), rect)
            screen.blit(img, pos)
            if state == "current":
                pygame.draw.rect(screen, C.GOLD, rect, 2, border_radius=8)


VIEW_W, VIEW_H = C.LOGICAL_W, C.LOGICAL_H


class Level02Scene:
    """One play-through of Level 02."""

    def __init__(self, app, logic: Level02):
        self.app = app
        self.g = logic
        self.images: Images = app.images
        self.fonts: Fonts = app.fonts
        self.sounds: Sounds = app.sounds
        self.vp = visual_patch()
        self.hud = MechanismHUD(self.images, self.fonts)
        self.light = LanternLight(self.images)
        self.guidance = Guidance()
        self.cam_x = 0.0
        self.cam_y = 2.0
        self.anim_t = 0.0
        self.state_name = "idle"
        self.land_timer = 0.0
        self.interact_timer = 0.0
        self.fade = 1.0
        self.jump_queued = False
        self.acc = 0.0
        self.barrier_fade = 1.0
        self.lift_gate = 0.0          # 0 closed .. 1 open, follows lift_docked
        self.flow_gate = 0.0          # follows platform_docked
        self.clue_alpha = 0.0         # the wave clue emerges only under the lantern
        self.lumina = Animator(self.images, load_json("characters/lumina/manifest.json"), C.LUMINA_SCALE)
        nir_m = load_json("characters/nir/manifest.json")
        self.nir_frames = {}
        for name in ("idle", "walk", "run", "jump"):
            if name in nir_m["animations"]:
                self.nir_frames[name] = nir_m["animations"][name]["right_frames"]
        self.nir_fps = {k: nir_m["animations"][k]["fps"] for k in self.nir_frames}
        self.nir_x, self.nir_y = logic.player.x - 40, logic.player.y
        self.nir_t = 0.0
        self.nir_state = "idle"
        self.prev_x, self.prev_y = logic.player.x, logic.player.y
        self._scaled = {}
        self.puzzle_hits = Hitboxes([Button(name, box) for name, box in PUZZLE_BUTTONS.items()])
        self.snap_camera()

    # Helpers
    def snap_camera(self):
        p = self.g.player
        self.cam_x = self._cam_target(p.x, p.facing)

    def _cam_target(self, px, facing):
        t = px - VIEW_W / 2 + facing * 90
        return max(0.0, min(self.g.room.world_w - VIEW_W, t))

    def _sound(self, name, vol=1.0):
        self.sounds.play(name, vol)

    def _render_pos(self):
        """Feet position blended between physics steps (same method as Level 01)."""
        p = self.g.player
        px, py = self.prev_x, self.prev_y
        if abs(p.x - px) > 60 or abs(p.y - py) > 60:
            return p.x, p.y
        a = max(0.0, min(1.0, self.acc / C.PHYSICS_DT))
        return px + (p.x - px) * a, py + (p.y - py) * a

    def _lumina_origin(self, cx, cy):
        x, y = self._render_pos()
        s = C.LUMINA_SCALE
        return x - cx - C.LUMINA_PIVOT[0] * s, y - cy - C.LUMINA_PIVOT[1] * s

    def _lantern_view(self, cx, cy):
        p = self.g.player
        ox, oy = self._lumina_origin(cx, cy)
        hx, hy = C.LANTERN_HAND["right" if p.facing >= 0 else "left"]
        s = C.LUMINA_SCALE
        return ox + hx * s, oy + hy * s

    def _scaled_image(self, rel: str, width: Optional[int] = None, height: Optional[int] = None):
        key = (rel, width, height)
        if key not in self._scaled:
            src = self.images.load(rel)
            w, h = src.get_size()
            if width is not None:
                size = (int(width), max(1, round(h * width / w)))
            else:
                size = (max(1, round(w * height / h)), int(height))
            self._scaled[key] = pygame.transform.smoothscale(src, size)
        return self._scaled[key]

    def _blit_feet(self, screen, rel, cx_world, feet_y, cx, cy, width=None, height=None, alpha=255):
        """Place artwork by its bottom centre (feet) in world space."""
        img = self._scaled_image(rel, width=width, height=height)
        if alpha < 255:
            img = img.copy()
            img.set_alpha(max(0, int(alpha)))
        screen.blit(img, (round(cx_world - img.get_width() / 2 - cx), round(feet_y - img.get_height() - cy)))

    def _blit_center(self, screen, rel, center, cx, cy, width=None, height=None, alpha=255):
        img = self._scaled_image(rel, width=width, height=height)
        if alpha < 255:
            img = img.copy()
            img.set_alpha(max(0, int(alpha)))
        screen.blit(img, img.get_rect(center=(round(center[0] - cx), round(center[1] - cy))))

    def _hazard(self, room_key: str):
        for hz in self.g.rooms[room_key].hazards:
            return hz
        return None

    # Update
    def update(self, dt: float):
        dt = min(dt, C.MAX_FRAME_TIME)
        self.anim_t += dt
        self.nir_t += dt
        self.land_timer = max(0.0, self.land_timer - dt)
        self.interact_timer = max(0.0, self.interact_timer - dt)
        self.fade = max(0.0, self.fade - dt / C.FADE_TIME)
        if self.g.flag("puzzle_solved"):
            self.barrier_fade = max(0.0, self.barrier_fade - dt / 0.8)
        self._ease_gates(dt)

        while self.g.dialogue_queue:
            self.guidance.offer(self.g.dialogue_queue.pop(0))
        self.guidance.update(dt)

        self.light.set_target(self.g.state.lantern_on, self.g.state.energy)
        self.light.update(dt)

        self.acc += dt
        steps = 0
        while self.acc >= C.PHYSICS_DT and steps < 12:
            self.prev_x, self.prev_y = self.g.player.x, self.g.player.y
            self.g.update(C.PHYSICS_DT, self._intent())
            self._handle_events(self.g.events)
            self.g.events.clear()
            self.acc -= C.PHYSICS_DT
            steps += 1
            self.jump_queued = False
        if steps >= 12:
            self.acc = 0.0

        p = self.g.player
        if p.climbing:
            want = "climb"
        elif not p.grounded:
            want = "jump" if p.vy < 0 else "fall"
        elif self.land_timer > 0:
            want = "land"
        elif self.interact_timer > 0:
            want = "interact"
        elif abs(p.vx) > 200:
            want = "run"
        elif abs(p.vx) > 20:
            want = "walk"
        else:
            want = "idle"
        if want != self.state_name:
            self.state_name = want
            self.anim_t = 0.0

        self._update_nir(dt)
        rx, _ = self._render_pos()
        k = 1 - math.exp(-dt * 6.0)
        self.cam_x += (self._cam_target(rx, p.facing) - self.cam_x) * k

    def _ease_gates(self, dt: float):
        step = dt / 0.8
        target_lift = 1.0 if self.g.flag("lift_docked") else 0.0
        target_flow = 1.0 if self.g.flag("platform_docked") else 0.0
        self.lift_gate += max(-step, min(step, target_lift - self.lift_gate))
        self.flow_gate += max(-step, min(step, target_flow - self.flow_gate))
        lit = self.g.state.lantern_on and self.g.state.energy > 0
        p = self.g.player
        near = math.hypot(p.x - L.CLUE_POS[0], (p.y - p.h / 2) - L.CLUE_POS[1]) <= L.CLUE_RADIUS * 1.15
        target = 255.0 if (lit and near and self.g.room.key == "dark_passage_machinery") else 0.0
        self.clue_alpha += max(-dt * 500.0, min(dt * 500.0, target - self.clue_alpha))

    def _intent(self) -> P.Intent:
        if self.g.puzzle_open:
            return P.Intent()
        keys = pygame.key.get_pressed()
        move = 0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            move -= 1
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            move += 1
        climb = 0
        if any(keys[k] for k in CLIMB_UP_KEYS):
            climb -= 1
        if any(keys[k] for k in CLIMB_DOWN_KEYS):
            climb += 1
        at_ladder = climb != 0 and P._ladder_span(self.g.player, self.g.physics_world()) is not None
        if at_ladder:
            move = 0
        return P.Intent(move=move, jump_pressed=self.jump_queued and not at_ladder,
                        jump_held=any(keys[k] for k in FORWARD_KEYS),
                        down_held=bool(keys[pygame.K_s] or keys[pygame.K_DOWN]),
                        climb=climb)

    def _update_nir(self, dt: float):
        p = self.g.player
        behind = -p.facing * 46
        k = 1 - math.exp(-dt * 5.0)
        self.nir_x += (p.x + behind - self.nir_x) * k
        self.nir_y += (p.y - self.nir_y) * k
        moving = abs(self.nir_x - (p.x + behind)) > 6
        self.nir_state = "walk" if moving and "walk" in self.nir_frames else "idle"

    def _handle_events(self, events):
        for ev in events:
            k = ev["type"]
            if k == "jump":
                self._sound("jump", 0.7)
            elif k == "land":
                self.land_timer = 0.18
                self._sound("land", 0.5)
            elif k == "land_hard":
                self.land_timer = 0.3
                self._sound("land", 0.9)
            elif k == "damage" or k == "puzzle_timeout":
                self._sound("damage")
            elif k == "respawn":
                self.fade = 0.6
            elif k == "room":
                self.snap_camera()
            elif k == "fade":
                self.fade = 1.0
            elif k == "save_request":
                self.app.save_snapshot(self)
            elif k == "recharge":
                self._sound("charge")
            elif k == "lantern_on":
                self._sound("lantern_on")
            elif k == "lantern_off":
                self._sound("lantern_off")
            elif k == "drain":
                self._sound("lever")
            elif k == "drained":
                self._sound("bridge", 0.6)
            elif k in ("lift_arm", "lift_move"):
                self._sound("lift", 0.6)
            elif k == "lift_arrive":
                self._sound("land", 0.8)
            elif k == "dock":
                self._sound("door", 0.9)
            elif k == "seal_taken":
                self._sound("collect")
                self._sound("chest", 0.6)
            elif k == "seal_installed":
                self._sound("unlock")
            elif k == "regulator_on" or k == "controller_on":
                self._sound("unlock")
                self._sound("bridge", 0.5)
            elif k == "valve_correct":
                self._sound("lever")
                self._sound("bridge", 0.5)
            elif k == "valve_wrong":
                self._sound("mismatch", 0.6)
            elif k == "clue_seen":
                self._sound("match")
            elif k == "blocked":
                self._sound("error")
            elif k == "puzzle_open":
                self._sound("click")
            elif k == "pipe_turn":
                self._sound("flip")
            elif k == "pipe_start":
                self._sound("click", 0.6)
            elif k == "pump_on":
                self._sound("unlock")
                self._sound("win", 0.6)
            elif k == "key_collected":
                self._sound("collect")
                self.app.on_collect(ev.get("reward"))
            elif k == "level_complete":
                self.app.level_complete()
                return
            elif k == "game_over":
                self.app.game_over()
                return

    # Input
    def handle_event(self, event):
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.g.puzzle_open:
                    self.g.puzzle_close()
                else:
                    self.app.open_pause()
                return
            if self.g.puzzle_open:
                return
            if event.key in FORWARD_KEYS:

                if not (self.g.player.climbing and event.key in CLIMB_UP_KEYS):
                    self.jump_queued = True
            elif event.key == pygame.K_e:
                self.g.interact()
                self.interact_timer = 0.3
            elif event.key == pygame.K_l:
                self.g.toggle_lantern()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.g.puzzle_open:
            btn = self.puzzle_hits.at(event.pos)
            if btn == "start":
                self.g.puzzle_start()
            elif btn == "restart":
                self.g.puzzle_restart()
            elif btn in ("close", "x"):
                self.g.puzzle_close()
            else:
                cell = self._puzzle_cell(event.pos)
                if cell is not None:
                    self.g.puzzle_click(*cell)

    def _puzzle_cell(self, pos):
        gx, gy = PUZZLE_ORIGIN
        c = int((pos[0] - gx) // PUZZLE_CELL)
        r = int((pos[1] - gy) // PUZZLE_CELL)
        if 0 <= r < ROWS and 0 <= c < COLS and gx <= pos[0] < gx + COLS * PUZZLE_CELL \
                and gy <= pos[1] < gy + ROWS * PUZZLE_CELL:
            return r, c
        return None

    # Draw
    def draw(self, screen: pygame.Surface):
        cx, cy = int(round(self.cam_x)), int(round(self.cam_y))
        room = self.g.room
        screen.blit(self.images.load(room.image), (-cx, -cy))
        self._draw_water(screen, cx, cy)
        lv = self._lantern_view(cx, cy)
        self.light.draw_darkness(screen, room.key, (cx, cy), lv)
        self.light.draw_tint(screen, lv)
        self._draw_world_objects(screen, cx, cy)
        self._draw_glows(screen, cx, cy)
        self._draw_characters(screen, cx, cy)
        self.light.draw_source(screen, lv)
        self._draw_prompt(screen, cx, cy)
        self.hud.draw(screen, self.g.state.hearts, C.MAX_HEARTS, self.g.state.energy,
                      self.app.progress.key_count, 3, self._strip_states(), self._objective())
        self._draw_nir_panel(screen)
        if self.g.puzzle_open:
            self._draw_puzzle(screen)
        if self.fade > 0:
            veil = pygame.Surface((VIEW_W, VIEW_H))
            veil.fill((0, 0, 0))
            veil.set_alpha(int(255 * self.fade))
            screen.blit(veil, (0, 0))

    def _strip_states(self):
        out, current_set = {}, False
        for name in SYSTEMS:
            if self.g.flag(SYSTEM_FLAG[name]):
                out[name] = "complete"
            elif not current_set:
                out[name] = "current"
                current_set = True
            else:
                out[name] = "locked"
        return out

    def _objective(self) -> str:
        for name in SYSTEMS:
            if not self.g.flag(SYSTEM_FLAG[name]):
                return OBJECTIVE[name]
        return "Reach the exit."

    # Water
    def _draw_water(self, screen, cx, cy):
        room = self.g.room
        if room.key == "station_entrance":
            b = room.basin
            x, y, w, h = map(int, b.bounds)
            if "_basin_wall" not in self.__dict__:
                self._basin_wall = pygame.transform.smoothscale(
                    self.images.load(V2 + "area01/basin_wall.png"), (w, h))
                self._basin_floor = pygame.transform.smoothscale(
                    self.images.load(V2 + "area01/basin_floor.png"), (w, 70))

                source = self.images.load(room.image)
                ladder = source.subsurface(pygame.Rect(2010, 400, 82, 100))
                self._basin_ladder = pygame.transform.smoothscale(ladder, (82, h))
            reveal = min(h, max(0, int(round(b.level - y))))
            if reveal:
                screen.blit(self._basin_wall, (x - cx, y - cy), area=pygame.Rect(0, 0, w, reveal))
                screen.blit(self._basin_ladder, (2010 - cx, y - cy), area=pygame.Rect(0, 0, 82, reveal))
            if self.g.flag("drained"):
                screen.blit(self._basin_floor, (x - cx, 650 - cy))
            elif reveal:

                if "_basin_surface" not in self.__dict__:
                    self._basin_surface = pygame.transform.smoothscale(self.images.load("level02/objects/water_surface.png"), (w, 20))
                screen.blit(self._basin_surface, (x - cx, int(b.level - cy)))
        elif room.key == "water_channel_lift":
            lift = room.lift
            x, y, w, h = 1370, 350, 185, 200
            screen.blit(self.images.load("level02/water/lift_shaft_dry.png"), (x - cx, y - cy))

            wy = int(round(lift.water_y))
            if wy < 550:
                if "_shaft_water" not in self.__dict__:
                    source = self.images.load(room.image)
                    self._shaft_water = source.subsurface(pygame.Rect(1390, 550, 145, 92)).copy()
                wet = pygame.transform.smoothscale(self._shaft_water, (145, 550 - wy))
                screen.blit(wet, (1390 - cx, wy - cy))
                if "_shaft_surface" not in self.__dict__:
                    self._shaft_surface = pygame.transform.smoothscale(self.images.load("level02/objects/water_surface.png"), (145, 13))
                screen.blit(self._shaft_surface, (1390 - cx, wy - cy))

    # World objects
    def _draw_world_objects(self, screen, cx, cy):
        room = self.g.room
        if room.key == "station_entrance":
            self._draw_station(screen, cx, cy)
        elif room.key == "water_channel_lift":
            self._draw_lift_room(screen, cx, cy)
        elif room.key == "dark_passage_machinery":
            self._draw_dark_room(screen, cx, cy)
        elif room.key == "main_drainage_vault":
            self._draw_vault(screen, cx, cy)
        if room.lift is not None:
            img = self._scaled_image("level02/objects/floating_platform.png", width=176)
            lx = room.lift.cx - img.get_width() / 2
            screen.blit(img, (round(lx - cx), round(room.lift.top - cy)))
        if room.slide is not None and room.slide.enabled:
            img = self._scaled_image("level02/objects/moving_platform.png", width=int(room.slide.width))
            screen.blit(img, (round(room.slide.left - cx), round(room.slide.deck_y - cy)))

    def _draw_station(self, screen, cx, cy):
        drained = self.g.flag("drained")
        seal_open = self.g.flag("seal")
        chest = V2 + ("area01/chest_open.png" if seal_open else "area01/chest_closed.png")
        self._blit_feet(screen, chest, L.SEAL_CHEST[0], L.SEAL_CHEST[1], cx, cy, width=120,
                        alpha=255 if drained else 110)          # seen faintly through the water
        socket = V2 + ("area01/seal_installed.png" if self.g.flag("drainage") else "area01/seal_socket.png")
        self._blit_feet(screen, socket, L.SEAL_SOCKET[0], 350, cx, cy, width=110)
        self._blit_feet(screen, V2 + "area01/station_sign.png", 330, 445, cx, cy, width=230)
        hz = self._hazard("station_entrance")
        if drained and hz is not None:
            self._draw_jet(screen, hz, cx, cy)

    def _draw_jet(self, screen, hz, cx, cy):
        x, y, w, h = hz.rect
        phase = hz.phase(self.g.time)
        if phase == "idle":
            return
        if phase == "warning":
            t = (math.sin(self.anim_t * 14.0) + 1) * 0.5
            ring = pygame.Surface((int(w) + 30, 26), pygame.SRCALPHA)
            pygame.draw.ellipse(ring, (150, 220, 255, int(60 + 90 * t)), ring.get_rect(), 3)
            screen.blit(ring, (round(x + w / 2 - ring.get_width() / 2 - cx), round(y + h - 13 - cy)))
            return
        frame = V2 + "effects/water_current_%02d.png" % (int(self.anim_t * 12) % 6)
        full = self._scaled_image(frame, width=int(w))
        sub = full.subsurface(pygame.Rect(0, max(0, full.get_height() - int(h)), int(w), int(h)))
        screen.blit(sub, (round(x - cx), round(y - cy)))

    def _draw_lift_room(self, screen, cx, cy):
        lx, ly = L.LIFT_GRILLE[0], L.LIFT_GRILLE[1] + L.LIFT_GRILLE[3]
        if self.lift_gate < 1.0:
            self._blit_feet(screen, V2 + "new_assets/safety_grille.png", lx + 9, ly, cx, cy, height=int(L.LIFT_GRILLE[3]),
                            alpha=int(255 * (1.0 - self.lift_gate)))

        lift = self.g.room.lift
        self._blit_center(screen, "level02/objects/valve_body.png", (1250, 328), cx, cy, width=70)
        self._blit_center(screen, "level02/objects/valve_wheel.png", (1250, 300), cx, cy, width=48)
        reg = V2 + ("new_assets/pressure_regulator_on.png" if self.g.flag("pressure")
                    else "new_assets/pressure_regulator_off.png")
        self._blit_feet(screen, reg, L.REGULATOR[0], L.REGULATOR[1], cx, cy, width=150)
        self._blit_feet(screen, V2 + "new_assets/pressure_sign.png", 300, 415, cx, cy, width=245)
        hz = self._hazard("water_channel_lift")
        if hz is not None:
            self._draw_steam(screen, hz, cx, cy)

    def _draw_steam(self, screen, hz, cx, cy):
        phase = hz.phase(self.g.time)
        if phase == "idle":
            return
        alpha = 110 if phase == "warning" else 235
        frame = V2 + "effects/steam_%02d.png" % (int(self.anim_t * 10) % 6)
        x, y, w, h = hz.rect
        self._blit_feet(screen, frame, x + w / 2, y + h + 10, cx, cy, width=60, alpha=alpha)

    def _draw_dark_room(self, screen, cx, cy):
        routed = self.g.flag("flow_routed")
        gear = self._scaled_image("level02/objects/bronze_gear.png", width=110)
        angle = (self.anim_t * 30.0) if routed else 0.0
        rot = pygame.transform.rotozoom(gear, angle, 1.0)
        screen.blit(rot, rot.get_rect(center=(L.GEAR[0] - cx, L.GEAR[1] - cy)))
        self._blit_feet(screen, V2 + "new_assets/flow_sign.png", 300, 475, cx, cy, width=245)

        sx, sy, sw, sh = L.THORN_RECT
        for i in range(4):
            self._blit_feet(screen, "objects/thorn.png", sx + (i + .5) * sw / 4, sy + sh, cx, cy, width=int(sw / 4))

        if self.g.state.lantern_on and self.g.state.energy > 0:
            p = self.g.player
            for name, x in L.VALVES:
                distance = math.hypot(p.x - x, p.y - p.h/2 - 330)
                alpha = int(255 * max(0, min(1, (L.CLUE_RADIUS - distance) / 100)))
                if alpha:
                    self._blit_center(screen, V2 + "new_assets/rune_%s.png" % name, (x, 330), cx, cy,
                                      width=72, alpha=alpha)
        if self.clue_alpha > 0.5:
            self._blit_center(screen, V2 + "new_assets/rune_waves.png", L.CLUE_POS, cx, cy,
                              width=92, alpha=int(self.clue_alpha))
        if not routed:
            self._draw_current(screen, cx, cy)
        self._blit_feet(screen, V2 + "new_assets/flow_controller_%s.png"
                        % ("on" if self.g.flag("flow") else "off"),
                        L.CONTROLLER[0], L.CONTROLLER[1], cx, cy, width=150)
        if self.flow_gate < 1.0:
            self._blit_feet(screen, V2 + "new_assets/safety_grille.png", L.GATE_RECT[0] + 6,
                            L.GATE_RECT[1] + L.GATE_RECT[3], cx, cy, height=int(L.GATE_RECT[3]),
                            alpha=int(255 * (1.0 - self.flow_gate)))

    def _draw_current(self, screen, cx, cy):
        x, y, w, h = L.CURRENT_RECT
        frame = V2 + "effects/water_current_%02d.png" % (int(self.anim_t * 12) % 6)
        img = self._scaled_image(frame, width=int(w))
        full_h = img.get_height()
        sub = img.subsurface(pygame.Rect(0, max(0, full_h - int(h)), int(w), min(int(h), full_h)))
        screen.blit(sub, (round(x - cx), round(y - cy)))

    def _draw_vault(self, screen, cx, cy):
        self._blit_feet(screen, V2 + "new_assets/vault_sign.png", 300, 475, cx, cy, width=245)
        self._draw_pump(screen, cx, cy)
        if self.barrier_fade > 0:
            bar = self._scaled_image("level02/objects/vault_barrier.png", height=230)
            bar = bar.copy()
            bar.set_alpha(int(210 * self.barrier_fade))
            screen.blit(bar, bar.get_rect(center=(1840 - cx, 320 - cy)))
        if self.g.flag("puzzle_solved") and not self.g.flag("key_collected"):
            key = self._scaled_image("level02/objects/blue_key.png", height=95)
            bob = math.sin(self.anim_t * 2.4) * 4
            screen.blit(key, key.get_rect(center=(1980 - cx, round(295 + bob) - cy)))

    def _draw_pump(self, screen, cx, cy):
        if not self.g.flag("puzzle_solved"):
            return
        for k in range(4):
            t = (self.anim_t * 0.9 + k * 0.25) % 1.0
            y = 395 + t * 150
            r = 5 if t < 0.8 else 3
            drop = pygame.Surface((r * 2 + 2, r * 2 + 2), pygame.SRCALPHA)
            pygame.draw.circle(drop, (120, 200, 255, 200), (r + 1, r + 1), r)
            screen.blit(drop, (850 - cx - r, round(y) - cy))

    def _draw_glows(self, screen, cx, cy):
        """Gold pulse on each usable control."""
        pulse = 0.5 + 0.5 * math.sin(self.anim_t * 3.0)
        for it in self.g.room.interactions:
            if it.visible_if and not self.g._flag_expr(it.visible_if):
                continue
            if it.visible_fn is not None and not it.visible_fn():
                continue
            if it.action in ("exit_station", "exit_lift", "exit_dark", "exit_vault") and not self._exit_ready(it):
                continue
            if it.id.startswith("valve_") and (self.g.flag("flow_routed") or not (self.g.state.lantern_on and self.g.state.energy > 0)):
                continue
            x, y = it.pos
            r = int(16 + 4 * pulse)
            surf = pygame.Surface((r * 2 + 4, r * 2 + 4), pygame.SRCALPHA)
            pygame.draw.circle(surf, (*C.GOLD, int(70 + 60 * pulse)), (r + 2, r + 2), r, 3)
            screen.blit(surf, (round(x - cx) - r - 2, round(y - cy) - r - 2))

    def _exit_ready(self, it) -> bool:
        need = {"exit_station": "drainage", "exit_lift": "pressure", "exit_dark": "flow",
                "exit_vault": "key_collected"}.get(it.action)
        return need is None or self.g.flag(need)

    # Characters
    def _draw_characters(self, screen, cx, cy):
        p = self.g.player
        frame = self.lumina.frame(self.state_name, self.anim_t, p.facing)
        fx, fy = self._lumina_origin(cx, cy)
        visible = not (self.g.damage_cd > 0 and int(self.g.damage_cd * 12) % 2 == 0)
        if visible:
            screen.blit(frame, (int(round(fx)), int(round(fy))))
        nf = self.nir_frames.get(self.nir_state) or self.nir_frames.get("idle")
        if nf:
            idx = int(self.nir_t * self.nir_fps.get(self.nir_state, 6)) % len(nf)
            nimg = self.images.load(nf[idx], None)
            nw, nh = nimg.get_size()
            size = (round(nw * C.NIR_SCALE), round(nh * C.NIR_SCALE))
            nimg = pygame.transform.smoothscale(nimg, size)
            if p.facing < 0:                      # Nir follows Lumina's facing, not his side
                nimg = pygame.transform.flip(nimg, True, False)
            screen.blit(nimg, (round(self.nir_x - cx - size[0] / 2), round(self.nir_y - cy - size[1])))

    # Prompts and nir
    def _draw_prompt(self, screen, cx, cy):
        info = self.g.prompt_info()
        if info is None or self.g.puzzle_open:
            return
        key, label = info
        ox, oy = self._lumina_origin(cx, cy)
        p = self.g.player
        draw_prompt(screen, self.fonts, key, label, int(p.x - cx), int(oy - 70), (16, 92, VIEW_W - 32, VIEW_H - 150))

    def _guide_icons(self, line: str):
        for key, text_line in LINES.items():
            if text_line == line:
                return GUIDE_BY_KEY.get(key, [])
        return []

    def _draw_nir_panel(self, screen):
        a = self.guidance.alpha()
        if a <= 0.0 or self.guidance.current is None:
            return
        hp = self.vp["hud"]
        px, py, pw, ph = hp["dialogue_panel_rect"]
        layer = pygame.Surface((pw, ph), pygame.SRCALPHA)
        panel, ppos = self.images.fit("hud/nir_dialogue_panel.png", (0, 0, pw, ph))
        layer.blit(panel, ppos)
        nx, ny, nw, nh = hp["nir_portrait_rect"]
        portrait, npos = self.images.fit("hud/nir_portrait.png", (nx - px, ny - py, nw, nh))
        layer.blit(portrait, npos)
        tx, ty, tw, th = hp["dialogue_text_rect"]
        icons = self._guide_icons(self.guidance.current)
        icon_w = len(icons) * 46 + (8 if icons else 0)
        text(layer, self.fonts, "Nir", (tx - px, ty - py - 4), size=20, color=(120, 74, 28),
             anchor="topleft", shadow=False)
        lines = wrap(self.fonts, self.guidance.current, tw - icon_w, size=23)
        for i, ln in enumerate(lines[:2]):
            text(layer, self.fonts, ln, (tx - px, ty - py + 18 + i * 27), size=23, color=(44, 28, 18),
                 anchor="topleft", shadow=False)
        for i, name in enumerate(icons):
            ix = tx - px + tw - icon_w + i * 46
            img, ipos = self.images.fit(name if "/" in name else V2 + "ui/%s.png" % name, (ix, ty - py + 6, 42, 42))
            layer.blit(img, ipos)
        layer.set_alpha(int(255 * a))
        screen.blit(layer, (px, py))

    # Puzzle
    def _draw_puzzle(self, screen):
        screen.blit(self.images.load("level02/puzzle/puzzle_template.png"), (0, 0))
        wet = self.g.puzzle.wet_cells
        for r in range(ROWS):
            for c in range(COLS):
                cell = self.g.puzzle.board[r][c]
                kind = "wet" if (r, c) in wet else "dry"
                rel = "level02/puzzle/pipes/%s_%s.png" % (cell["type"], kind)
                img = self._scaled_image(rel, width=PUZZLE_CELL)
                img = pygame.transform.rotate(img, -90 * cell["rotation"])   # clockwise quarter turns
                gx, gy = PUZZLE_ORIGIN
                center = (gx + c * PUZZLE_CELL + PUZZLE_CELL / 2, gy + r * PUZZLE_CELL + PUZZLE_CELL / 2)
                screen.blit(img, img.get_rect(center=center))
        pz = self.g.puzzle
        text(screen, self.fonts, pz.time_text(), PUZZLE_TIMER_CENTER, size=30, color=C.GOLD, style="bold",
             anchor="center")
        status = ""
        if pz.failed:
            status = "Time is up. Start again to retry."
        elif pz.solved:
            status = "The pump is running."
        elif not pz.active:
            status = "Press Start to begin the timer."
        help_line = status or PUZZLE_HELP
        text(screen, self.fonts, help_line, (VIEW_W // 2, 690), size=20, color=C.CREAM, anchor="midbottom")
