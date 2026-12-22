"""Power Tower drawing and input."""
import math

import pygame

from . import physics as P
from . import tower_layout as T
from . import tower_logic as L
from . import config as C
from .assets import Fonts, Images, load_json, path as asset_path
from .guidance import Guidance
from .hud import HUD, visual_patch
from .lighting import LanternLight
from .level_view import Animator
from .ui import text, wrap

W, H = 1280, 720
KEYS = ("gold", "blue", "purple")
KEY_COLORS = {"gold": (244, 205, 120), "blue": (110, 170, 255), "purple": (180, 120, 230)}
MISSION_NAMES = ("mechanical", "energy", "safety", "elevator")   # supplied Level 03 mission icons
V2 = "level02/v2/"                                                # shared Nir dialogue panel art
GUARD_DRAW_W = 146.0
NIR_FOLLOW_BEHIND = 46.0         # Level 02 follow distance
EVENT_SOUNDS = {"jump": ("jump", 0.6), "land": ("land", 0.6), "land_hard": ("land", 1.0),
                "damage": ("damage", 0.9), "respawn": ("shimmer", 0.7),
                "lantern_on": ("lantern_on", 0.8), "lantern_off": ("lantern_off", 0.8),
                "barrier_lifted": ("unlock", 0.8), "collapse": ("crack", 0.8)}
def smoothstep(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


NIR_FOOT_PAD = 47.0
T_FLASH = 0.7               # s, must match tower_logic.FLASH_TIME
CONTROLLER_ART = {"shadow": ("energy", "SHADOW"), "safety": ("safety", "SAFETY")}


class TowerHUD(HUD):
    """Shared Level 02 HUD (hearts, lantern energy, keys, pause, objective) with the four"""

    STRIP_Y = 12
    CARD_W, CARD_H, CARD_GAP = 84, 70, 10

    def __init__(self, images, fonts):
        super().__init__(images, fonts)
        self.objective_rect = (430, 88, 420, 30)

    def _inventory(self, screen, have):
        """have: mission name -> 'locked' | 'current' | 'complete'."""
        total = len(MISSION_NAMES) * self.CARD_W + (len(MISSION_NAMES) - 1) * self.CARD_GAP
        x0 = C.LOGICAL_W // 2 - total // 2
        for i, name in enumerate(MISSION_NAMES):
            state = have.get(name, "locked")
            rect = (x0 + i * (self.CARD_W + self.CARD_GAP), self.STRIP_Y, self.CARD_W, self.CARD_H)
            img, pos = self.images.fit("level03/hud/%s_%s.png" % (name, state), rect)
            screen.blit(img, pos)
            if state == "current":
                pygame.draw.rect(screen, C.GOLD, rect, 2, border_radius=8)

ROOM_BG = {"tower": "power_tower_background_v2", "mechanical": "mechanical", "shadow": "shadow",
           "safety": "safety_chamber_clean", "summit": "summit", "generator": "generator"}
BG_DIR = "level03/backgrounds/"
GEN_SCALE = W / 1672.0


PICTOGRAM_FOR_TEXT = {
    L.LINES["lift_at_1"]: "guide_mechanical",
    L.LINES["lift_at_2"]: "guide_shadow",
    L.LINES["shadow_intro"]: "guide_shadow",
    L.LINES["relay_dark"]: "guide_shadow",
    L.LINES["lift_at_3"]: "guide_safety",
    L.LINES["safety_intro"]: "guide_safety",
    L.LINES["crumble_warn"]: "guide_safety",
    L.LINES["rock_warn_line"]: "guide_safety",
    L.LINES["generator_arrive"]: "objects/lantern.png",
    L.LINES["console_dark"]: "objects/lantern.png",
}


SAFETY_ART = "level03/objects/safety_component.png"


class Level03Scene:
    def __init__(self, images: Images, fonts: Fonts, owned_keys=(), snapshot=None, sounds=None):
        self.images = images
        self.fonts = fonts
        self.sounds = sounds
        self.owned_keys = tuple(owned_keys)
        self.level = L.TowerLevel(owned_keys=self.owned_keys)
        if snapshot:
            try:
                self.level.restore(snapshot)
                self.level.state.hearts = C.MAX_HEARTS     # a retry starts with full health
            except (KeyError, TypeError, ValueError):
                self.level = L.TowerLevel(owned_keys=self.owned_keys)
        self.guidance = Guidance()
        self.hud = TowerHUD(images, fonts)
        self.light = LanternLight(images)
        self._dark_cache = {}
        self._mask_cache = {}
        self._dark_view = pygame.Surface((W, H), pygame.SRCALPHA)
        self.cam_x = 0.0
        self.cam_y = 0.0
        self.bg = {}
        self.drag = None
        self._fly = {}
        self._purple_fx_t = None
        self._act_t = None
        self._cache_screen = {}
        self._ui_t = 0.0           # clock that also runs while the modal is open
        self.cabin_img = None
        self._anim_state = "idle"
        self._anim_t = 0.0
        self._core_pop = {}                      # cid -> time collected, for the HUD pop
        self._lift_loop = False
        self.hover_slot = None
        self.message = ""
        self.message_t = 0.0
        self._nir_room = None
        self._nir_t = 0.0
        self._nir_state = "idle"
        self.nir_x = self.nir_y = 0.0
        self._nir_cache = {}
        self._flash_t = 0.0
        self._react_t = 0.0
        nir_m = load_json("characters/nir/manifest.json")       # same frames and fps as Level 02
        self._nir_frames = {n: nir_m["animations"][n]["right_frames"]
                            for n in ("idle", "walk", "run", "jump", "react") if n in nir_m["animations"]}
        self._nir_fps = {n: nir_m["animations"][n]["fps"] for n in self._nir_frames}

    # Helpers
    def _bg(self, room: str):
        if room not in self.bg:
            rel = BG_DIR + ROOM_BG.get(room, ROOM_BG["tower"]) + ".png"
            try:
                self.bg[room] = self.images.load(rel)
            except (pygame.error, FileNotFoundError):
                self.bg[room] = None
        return self.bg[room]

    def _world_size(self):
        return T.TOWER_IMG if self.level.room == L.ROOM_TOWER else self.level._world_size(self.level.room)

    def _camera_target(self):
        p = self.level.player
        ww, wh = self._world_size()
        k = max(W / ww, H / wh)
        vw, vh = W / k, H / k
        tx = min(max(p.x - vw / 2, 0), max(0, ww - vw))
        ty = min(max(p.y - vh * 0.6, 0), max(0, wh - vh))
        return tx, ty

    # Update
    def update(self, dt: float, keys):
        """Advance the level."""
        self._frame_dt = min(0.1, max(0.0, dt))
        if self.message_t > 0:
            self.message_t -= dt
        self._ui_t += dt
        for key in list(self._fly):
            self._fly[key]["t"] += dt
            if self._fly[key]["t"] >= self._fly[key]["dur"]:
                del self._fly[key]
        if self._purple_fx_t is not None:
            self._purple_fx_t += dt
            if self._purple_fx_t > 1.6:
                self._purple_fx_t = None
        if self._act_t is None and self.level.flag("generator_started"):
            self._act_t = 0.0
        if self._act_t is not None:
            self._act_t += dt
        # outdated Nir lines never survive a room change
        if getattr(self, "_guid_room", None) != self.level.room:
            self._guid_room = self.level.room
            self.guidance.clear()
        while self.level.dialogue_queue:
            self.guidance.offer(self.level.dialogue_queue.pop(0))
        self.guidance.update(dt)
        out = list(self.level.events)
        self.level.events.clear()
        self._play(out)
        if self.level.modal_open:
            return out
        move = (1 if keys[pygame.K_d] or keys[pygame.K_RIGHT] else 0) - \
               (1 if keys[pygame.K_a] or keys[pygame.K_LEFT] else 0)
        intent = P.Intent(move=move,
                          jump_pressed=bool(keys[pygame.K_SPACE] or keys[pygame.K_w]),
                          jump_held=bool(keys[pygame.K_SPACE] or keys[pygame.K_w]),
                          down_held=bool(keys[pygame.K_s] or keys[pygame.K_DOWN]),
                          climb=0)
        self.level.update(dt, intent)
        self._update_lift_loop()
        self.light.set_target(self.level.state.lantern_on, self.level.state.energy)
        self.light.update(dt)
        self._anim_t += dt
        self._flash_t = max(0.0, self._flash_t - dt)
        self._react_t = max(0.0, self._react_t - dt)
        self._nir_t += dt
        self._update_nir(dt)
        fresh = list(self.level.events)
        self.level.events.clear()
        self._play(fresh)
        out.extend(fresh)
        tx, ty = self._camera_target()
        self.cam_x += (tx - self.cam_x) * min(1.0, dt * 6)
        self.cam_y += (ty - self.cam_y) * min(1.0, dt * 6)
        return out

    def handle_key(self, key) -> bool:
        if key == pygame.K_ESCAPE and self.level.modal_open:
            self.level.close_console()
            return True
        if key == pygame.K_e and not self.level.modal_open:
            self.level.interact()
            return True
        if key == pygame.K_l and not self.level.modal_open:
            self.level.toggle_lantern()
            return True
        return False

    # Modal
    def _modal_slots(self):
        sw, sh = T.GENERATOR["slot_size"]
        res = {}
        for key, (cx, cy) in T.GENERATOR["slots"].items():
            res[key] = pygame.Rect(int((cx - sw / 2) * GEN_SCALE), int((cy - sh / 2) * GEN_SCALE),
                                   int(sw * GEN_SCALE), int(sh * GEN_SCALE))
        return res

    def _key_rect(self, key):
        """Tray position of a loose key (also the grab point when it returns)."""
        idx = KEYS.index(key)
        return pygame.Rect(40 + idx * 120, H - 130, 100, 100)

    def _start_rect(self):
        ox, oy = T.GENERATOR["orb"][0] - 188, T.GENERATOR["orb"][1] - 120
        return pygame.Rect(int(ox * GEN_SCALE), int(oy * GEN_SCALE),
                           int(376 * GEN_SCALE), int(243 * GEN_SCALE))

    def _socket_centre(self, key):
        cx, cy = T.GENERATOR["slots"][key]
        return cx * GEN_SCALE, cy * GEN_SCALE

    def modal_mouse(self, etype, pos):
        if etype == pygame.MOUSEBUTTONDOWN:
            for key in KEYS:
                if key in self.level.owned and not self.level.console.installed(key) \
                        and key not in self._fly and self._key_rect(key).collidepoint(pos):
                    c = self._key_rect(key).center
                    self.drag = (key, pos, (c[0] - pos[0], c[1] - pos[1]))
                    return
            if self._start_rect().collidepoint(pos) and self.level.console.can_start():
                self.level.console_start()
                self.level.close_console()
        elif etype == pygame.MOUSEMOTION and self.drag:
            self.drag = (self.drag[0], pos, self.drag[2])
        elif etype == pygame.MOUSEBUTTONUP and self.drag:
            key, pos, off = self.drag
            self.drag = None
            drop = (pos[0] + off[0], pos[1] + off[1])
            target = None
            for slot, rect in self._modal_slots().items():
                if rect.collidepoint(drop):
                    target = slot
            if target is None:
                self._fly_to(key, drop, self._key_rect(key).center)
                return
            result = self.level.console_place(key, target)
            if result == "ok":
                self._fly_to(key, drop, self._socket_centre(key))
            else:
                self._fly_to(key, drop, self._key_rect(key).center)
            self._flash(result)

    def _fly_to(self, key, start, end, dur=0.28):
        self._fly[key] = {"x0": float(start[0]), "y0": float(start[1]),
                          "x1": float(end[0]), "y1": float(end[1]), "t": 0.0, "dur": dur}

    def _fly_pos(self, key):
        f = self._fly.get(key)
        if f is None:
            return None
        u = smoothstep(min(1.0, f["t"] / f["dur"]))
        return (f["x0"] + (f["x1"] - f["x0"]) * u, f["y0"] + (f["y1"] - f["y0"]) * u)

    def _flash(self, result):
        if result == "wrong":
            self.message, self.message_t = "Not that one.", 1.2
        elif result == "duplicate":
            self.message, self.message_t = "Already placed.", 1.2

    # Draw
    def _lumina(self, k):
        if not hasattr(self, "_anims"):
            self._anims = {}
        if k not in self._anims:
            manifest = load_json("characters/lumina/manifest.json")
            self._anims[k] = Animator(self.images, manifest, C.LUMINA_SCALE * k)
        return self._anims[k]

    def _zoom(self):
        ww, wh = self._world_size()
        return max(W / ww, H / wh)

    def _to_screen(self, x, y):
        k = self._zoom()
        return ((x - self.cam_x) * k, (y - self.cam_y) * k)


    CHAR_ROOM_SCALE = {"summit": 1.5, "generator": 1.5}   # measured: about 162 px tall at 1280x720

    def draw(self, screen: pygame.Surface):
        room = self.level.room
        k = self._zoom()
        kc = k * self.CHAR_ROOM_SCALE.get(room, 1.0)     # character scale for this room
        ww, wh = self._world_size()
        bg = self._bg(room)
        if bg is not None:
            key = (room, round(k, 4))
            if getattr(self, '_bg_key', None) != key:          # rebuilt only when room or zoom changes
                self._bg_key = key
                self._bg_big = pygame.transform.smoothscale(bg, (int(ww * k), int(wh * k)))
            screen.blit(self._bg_big, (-self.cam_x * k, -self.cam_y * k))
        else:
            screen.fill((18, 18, 26))
        if room == "mechanical":
            self._draw_mechanical(screen, k)
        if room in CONTROLLER_ART:
            self._draw_controller(screen, k, room)
        if room == "shadow":
            self._draw_guards(screen, k)
        if room == "summit":
            self._draw_summit(screen, k)
        if room == "generator":
            self._draw_generator_marker(screen, k)
            self._draw_activation(screen, k)
        if room == "safety":
            self._draw_safety_stables(screen, k)
            self._draw_crumbles(screen, k)
            self._draw_rocks(screen, k)
            self._draw_cores(screen, k)
        if room == L.ROOM_TOWER:
            self._draw_cabin(screen, k)
            self._draw_signs(screen, k)
        if not self.level.modal_open:                    # the console hides the world sprites
            self._draw_nir(screen, kc)
        p = self.level.player
        anim = self._lumina(kc)
        if not p.grounded:
            state = "jump" if p.vy < 0 else "fall"
        elif abs(p.vx) > 200:
            state = "run"
        elif abs(p.vx) > 1.0:
            state = "walk"
        else:
            state = "idle"
        if state != self._anim_state:
            self._anim_state = state
            self._anim_t = 0.0
        frame = anim.frame(state, self._anim_t, p.facing)
        fx, fy = self._to_screen(p.x, p.y)
        shake = 0
        if self._flash_t > 0.0:                          # damage feedback: shake and blink
            shake = int(round(3 * math.sin(self._flash_t * 60)))
            frame = frame.copy()
            frame.set_alpha(110 if int(self._flash_t * 16) % 2 else 255)
        if not self.level.modal_open:
            screen.blit(frame, (int(round(fx - anim.pivot[0] * anim.scale)) + shake,
                                int(round(fy - anim.pivot[1] * anim.scale))))
        if room == "shadow":
            self._draw_recharge(screen, k)
            self._draw_relay(screen, k)
        self._draw_lighting(screen, k, self._lantern_screen(k))
        if room == "generator":

            self.room_snapshot = screen.copy()
        self._draw_prompt(screen)
        if not self.level.modal_open:                    # HUD and prompts give way to the console
            self._draw_hud(screen)
        self._draw_nir_panel(screen)
        if self.level.modal_open:
            self._draw_modal(screen)
        alpha = self.level.transition_alpha()             # completion fade (0 when idle)
        if alpha > 0.0:
            veil = pygame.Surface((W, H))
            veil.fill((0, 0, 0))
            veil.set_alpha(int(255 * alpha))
            screen.blit(veil, (0, 0))


    def _play(self, events):
        """The logic only emits events; this is where the sound effects actually play."""
        for ev in events:
            if ev.get("type") == "key_collected":
                self._purple_fx_t = 0.0
            if ev.get("type") == "damage":               # flash for any hit; Nir startles for a piston
                self._flash_t = T_FLASH
                if ev.get("source") == "piston":
                    self._react_t = T_FLASH
        if self.sounds is None:
            return
        for ev in events:
            kind = ev.get("type")
            if kind == "sound":
                self.sounds.play(ev["name"], ev.get("vol", 1.0))
            elif kind in EVENT_SOUNDS:
                name, vol = EVENT_SOUNDS[kind]
                self.sounds.play(name, vol)

    def _update_lift_loop(self):
        """Elevator travel hum: loops only while the cabin moves, stops the moment it docks."""
        moving = self.level.room == L.ROOM_TOWER and self.level.cabin.moving_now
        if moving and not self._lift_loop:
            self._lift_loop = True
            if self.sounds is not None:
                self.sounds.start_loop("lift", 0.5)
        elif not moving and self._lift_loop:
            self._lift_loop = False
            if self.sounds is not None:
                self.sounds.stop_loop("lift")

    def _update_nir(self, dt: float):
        """Nir follows Lumina on the side opposite her facing, as in Level 02."""
        p = self.level.player
        if self._nir_room != self.level.room:           # new room: appear beside Lumina
            self._nir_room = self.level.room
            self.nir_x = p.x - p.facing * NIR_FOLLOW_BEHIND
            self.nir_y = p.y
        tx = p.x - p.facing * NIR_FOLLOW_BEHIND
        k = 1 - math.exp(-dt * 5.0)
        self.nir_x += (tx - self.nir_x) * k
        self.nir_y = p.y if abs(self.nir_y - p.y) > 200 else self.nir_y + (p.y - self.nir_y) * min(1.0, k * 1.5)
        cab = self.level.cabin
        if p.support is cab:
            self.nir_y = p.y
            self.nir_x = min(max(self.nir_x, cab.x0 + 14.0), cab.x1 - 14.0)
        dist = abs(tx - self.nir_x)
        if not p.grounded:
            self._nir_state = "jump"
        elif dist > 120:
            self._nir_state = "run"
        elif dist > 6:
            self._nir_state = "walk"
        else:
            self._nir_state = "idle"
        if self._react_t > 0.0:                          # startled by a piston strike
            self._nir_state = "react"

    def _nir_frame(self, rel, k):
        key = (rel, k)
        if key not in self._nir_cache:
            src = self.images.load(rel)
            w, h = src.get_size()
            scale = C.NIR_SCALE * k
            self._nir_cache[key] = pygame.transform.smoothscale(src, (max(1, int(w * scale)), max(1, int(h * scale))))
        return self._nir_cache[key]

    def _draw_nir(self, screen, k):
        """Nir, drawn from the Level 02 frames and scale, feet on the floor beside Lumina."""
        state = self._nir_state if self._nir_state in self._nir_frames else "idle"
        frames = self._nir_frames.get(state)
        if not frames:
            return
        rel = frames[int(self._nir_t * self._nir_fps.get(state, 6)) % len(frames)]
        frame = self._nir_frame(rel, k)
        if self.level.player.facing < 0:
            frame = pygame.transform.flip(frame, True, False)
        fx, fy = self._to_screen(self.nir_x, self.nir_y)
        w, h = frame.get_size()


        pad = NIR_FOOT_PAD * C.NIR_SCALE * k
        screen.blit(frame, (int(round(fx - w / 2)), int(round(fy - h + pad))))

    def _draw_generator_marker(self, screen, k):
        """The actual floor trigger is revealed by the original lantern light."""
        if self.level.flag("generator_started") or not self.level.lantern_ready():
            return
        gx, gy = T.GENERATOR["console"]
        lx, ly = self._lantern_screen(k)
        fx, fy = self._to_screen(gx, gy)
        dist = math.hypot(lx - fx, ly - fy) / max(k, 0.01)
        reveal = smoothstep(max(0.0, min(1.0, (T.GENERATOR["light_radius"] - dist) / 150.0))) * self.light.k
        if reveal <= 0.01:
            return
        seal = self._art("level03/objects/generator_floor_seal.png", T.GENERATOR["seal_width"]).copy()
        seal.set_alpha(int(255 * reveal))
        self._blit_world_centre(screen, seal, gx, gy, k)
        bob = 3.0 * math.sin(self._ui_t * 2.0)
        for dx, name in ((-83, "leaf"), (0, "crystal"), (83, "moon")):
            rune = self._art("objects/rune_%s.png" % name, 70.0).copy()
            rune.set_alpha(int(255 * reveal))
            self._blit_world_centre(screen, rune, gx + dx, gy - 242.0 + bob, k)

    def _draw_cores(self, screen, k):
        """Uncollected Safety Cores float gently over their ledges; the controller glows once all are in."""
        img = self._art(SAFETY_ART, 60.0)
        for cid, cx, cy in T.SAFETY_CORES:
            if self.level.flag("safety_" + cid):
                continue
            bob = math.sin(self._ui_t * 2.2 + cx * 0.01) * 5.0
            self._blit_world(screen, img, cx - img.get_width() / 2.0,
                             cy - img.get_height() / 2.0 + bob, k)
        if self.level.cores_collected() == len(T.SAFETY_CORES) and not self.level.flag("safety_done"):
            kx, ky = T.SAFETY["controller"]
            glow = self._art("objects/glow.png", 300.0).copy()
            glow.set_alpha(int(150 + 80 * math.sin(self._ui_t * 3.0)))
            self._blit_world_centre(screen, glow, kx, ky - 40.0, k)

    def _draw_controller(self, screen, k, room):
        key, layout_name = CONTROLLER_ART[room]
        layout = getattr(T, layout_name)
        ctrl = self.level.controllers.get(key if key != "energy" else "shadow")
        if ctrl is None:
            return
        state = "on" if getattr(ctrl, "on", False) else "off"
        width = layout.get("controller_w", 150)
        img = self._art("level03/controllers/%s_%s.png" % (key, state), width)
        cx, cy = layout["controller"]
        self._blit_world(screen, img, cx - width / 2, cy - img.get_height() / k, k)

    def _guard_frame(self, g):
        if g.state == L.GUARD_DISSOLVE:
            name, idx = "dissolve", min(7, int(g.dissolve_t / T.GUARD_DISSOLVE_TIME * 8))
        elif g.state == L.GUARD_CHASE:
            name, idx = "chase", int(self._anim_t * 10) % 8
        elif g.state == L.GUARD_RETREAT:
            name, idx = "retreat", int(self._anim_t * 10) % 8
        else:
            name, idx = "hover", int(self._anim_t * 8) % 8
        return "level03/guard/%s/%02d.png" % (name, idx)

    def _draw_guards(self, screen, k):
        """Shadow creatures from the supplied 8-frame animations, centred on the logic body."""
        for g in self.level.guards:
            if g.removed:
                continue
            surf = self._art(self._guard_frame(g), GUARD_DRAW_W)
            w, h = surf.get_size()
            if g.facing < 0:
                surf = pygame.transform.flip(surf, True, False)
                ax = (1 - T.GUARD_BODY[0]) * w
            else:
                ax = T.GUARD_BODY[0] * w
            self._blit_world(screen, surf, g.x - ax / k, g.y - T.GUARD_BODY[1] * h / k, k)

    def _draw_relay(self, screen, k):
        rx, ry = T.SHADOW["relay"]
        lever = self._art("objects/lever.png", 92.0)
        self._blit_world(screen, lever, rx - lever.get_width() / 2.0, ry - lever.get_height(), k)
        if self.level.flag("shadow_relay"):
            glow = self._art("objects/glow.png", 180.0).copy()
            glow.set_alpha(int(150 + 60 * math.sin(self._anim_t * 3.0)))
            self._blit_world_centre(screen, glow, rx, ry - 50.0, k)

    def _draw_recharge(self, screen, k):
        """Recharge points in the Shadow Chamber: the same original station as the summit."""
        for x, y in T.SHADOW["recharge"]:
            self._draw_station(screen, k, x, y)


    CRUMBLE_PLATE_W = 345.0       # plate width inside the painted frame (art px)
    CRUMBLE_FRAME_W = 395.0       # painted frame width (art px)
    CRUMBLE_PLATE_X = 28.0        # plate left edge inside the frame (art px)
    CRUMBLE_PLATE_TOP = 59.0      # plate top row inside the frame (art px)

    def _draw_crumbles(self, screen, k):
        """Ledges: stable art when fixed, cracks while standing, rubble while breaking."""
        for c in self.level.crumbles:
            frame = self._crumble_frame(c)
            if frame is None:
                continue
            rel, scale = frame
            x0, x1 = c.surface.x0, c.surface.x1
            shake = getattr(c, "shake", 0.0) if c.state == c.WARNING else 0.0
            surf = self._art(rel, self.CRUMBLE_FRAME_W * scale)
            x = x0 - self.CRUMBLE_PLATE_X * scale + shake
            y = c.surface.y_at(x0) - self.CRUMBLE_PLATE_TOP * scale
            self._blit_world(screen, surf, x, y, k)
            if c.state == c.BREAKING:
                span = T.CRUMBLE_BREAK_TIME + T.CRUMBLE_CLEAR_TIME
                f = min(7, int(c.timer / span * 8))
                mid = (x0 + x1) / 2.0
                self._draw_world_fx(screen, k, "level03/vfx/dust/%02d.png" % f,
                                    (x1 - x0) * 0.9, mid, c.surface.y_at(mid) - 10)

    def _draw_safety_stables(self, screen, k):
        """Stable platforms that are not painted in the background: the same plate art as the ledges."""
        for sid, x0, x1, y in T.SAFETY_FIXED:
            if sid not in T.SAFETY_DRAWN_STABLE:
                continue
            scale = (x1 - x0) / self.CRUMBLE_PLATE_W
            surf = self._art("level03/platforms/stable.png", self.CRUMBLE_FRAME_W * scale)
            self._blit_world(screen, surf, x0 - self.CRUMBLE_PLATE_X * scale,
                             y - self.CRUMBLE_PLATE_TOP * scale, k)

    def _crumble_frame(self, c):
        """(art path, plate scale) for the ledge's current state, or None when gone."""
        scale = (c.surface.x1 - c.surface.x0) / self.CRUMBLE_PLATE_W
        if c.state == c.STABLE:
            return "level03/platforms/stable.png", scale
        if c.state == c.CRACKED:
            return "level03/platforms/collapse_01.png", scale
        if c.state == c.WARNING:

            frame = 2 if int(self.level.time * 10) % 2 == 0 else 3
            return "level03/platforms/collapse_%02d.png" % frame, scale
        if c.state == c.BREAKING:
            return "level03/platforms/collapse_%02d.png" % c.frame_index(), scale
        return None

    def _draw_world_fx(self, screen, k, rel, width, cx, cy):
        """A painted effect centred on world point (cx, cy), sized in world units."""
        surf = self._art(rel, width)
        self._blit_world(screen, surf, cx - surf.get_width() / 2.0,
                         cy - surf.get_height() / 2.0, k)

    def _draw_rocks(self, screen, k):
        """Dust and warning on the ground, a rock trembling above, then the falling stone."""
        t = self.level.time
        for rk in self.level.rocks.rocks:
            if rk.state == rk.DUST:
                f = min(7, int(rk.timer / T.ROCK_DUST_TIME * 8))
                self._draw_world_fx(screen, k, "level03/vfx/dust/%02d.png" % f, 110.0,
                                    rk.x, rk.impact_y - 6)
            elif rk.state == rk.WARN:
                f = int(t * 12) % 6
                self._draw_world_fx(screen, k, "level03/vfx/warning/%02d.png" % f, 130.0,
                                    rk.x, rk.impact_y)
                shake = math.sin(rk.timer * 50.0) * 2.5
                self._draw_rock(screen, k, rk, rk.x + shake, rk.y, t)
            elif rk.state in (rk.FALL, rk.LAND):
                self._draw_rock(screen, k, rk, rk.x, rk.y, t)
                if rk.state == rk.LAND:
                    f = min(7, int(rk.timer * 8))
                    self._draw_world_fx(screen, k, "level03/vfx/dust/%02d.png" % f, 110.0,
                                        rk.x, rk.impact_y - 6)

    def _draw_rock(self, screen, k, rk, cx, cy, t):
        """Rock art drawn at the collision size (T.ROCK_SIZE), centred on (cx, cy)."""
        frame = int(t * 10) % 8 if rk.state == rk.FALL else 0
        surf = self._art("level03/debris/rock_%02d.png" % frame, T.ROCK_SIZE)
        self._blit_world(screen, surf, cx - surf.get_width() / 2.0,
                         cy - surf.get_height() / 2.0, k)

    def _art(self, rel, width):
        """Painted sprite scaled to a world width (aspect kept), cached per size."""
        key = (rel, round(width, 2))
        if key not in self.__dict__.setdefault("_art_cache", {}):
            src = self.images.load(rel)
            h = src.get_height() * width / src.get_width()
            self._art_cache[key] = pygame.transform.smoothscale(src, (max(1, int(width)), max(1, int(h))))
        return self._art_cache[key]

    def _blit_world(self, screen, surf, x, y, k):
        """Blit a world-space sprite with its top-left at world (x, y)."""
        tl = self._to_screen(x, y)
        screen.blit(pygame.transform.smoothscale(surf, (max(1, int(surf.get_width() * k)),
                                                        max(1, int(surf.get_height() * k)))),
                    (int(round(tl[0])), int(round(tl[1]))))

    def _draw_mechanical(self, screen, k):
        """Fixed cap on the ceiling, shaft between cap and head, head moving with the shaft."""
        t = self.level.time
        for piston in self.level.pistons:
            head_top = piston.head_top(t)
            cap = self._art("level03/objects/piston_mount.png", T.PISTON_CAP_W)
            cap_bottom = T.PISTON_ROD_TOP                      # painted ceiling mounting position
            self._blit_world(screen, cap, piston.x - T.PISTON_CAP_W / 2, cap_bottom - cap.get_height(), k)
            rod_h = max(1.0, head_top + 4 - cap_bottom)
            rod = self.images.load("level03/objects/piston_rod.png")
            rod_s = pygame.transform.smoothscale(rod, (max(1, int(T.PISTON_ROD_W * k)),
                                                       max(1, int(rod_h * k))))
            tl = self._to_screen(piston.x - T.PISTON_ROD_W / 2, cap_bottom)
            screen.blit(rod_s, (int(round(tl[0])), int(round(tl[1]))))
            head = self._art("level03/objects/piston_head.png", T.PISTON_HEAD_W)
            name, pp = piston.phase_at(t)
            if name == "warning":
                head = head.copy()
                head.set_alpha(int(150 + 105 * math.sin(pp * math.pi * 4)))
            self._blit_world(screen, head, piston.x - T.PISTON_HEAD_W / 2, head_top, k)
        ctrl = self.level.controllers["mechanical"]
        cx, cy = T.MECHANICAL["controller"]
        img = self._art("level03/controllers/mechanical_%s.png" % ("on" if ctrl.on else "off"),
                        T.MECHANICAL["controller_w"])
        self._blit_world(screen, img, cx - T.MECHANICAL["controller_w"] / 2, cy - img.get_height(), k)
        if self.level.flag("mechanical_done"):
            self._draw_sign_arrow(screen, k, "arrow_left", T.MECHANICAL["sign"][0],
                                  T.MECHANICAL["sign"][1])

    def _draw_sign_arrow(self, screen, k, name, x, floor_y):
        """Wooden arrow standing on a floor, centred on x (world units)."""
        arrow = self.images.load("level03/guidance/%s.png" % name)
        aw = T.SIGN_SIZE[0]
        ah = arrow.get_height() * aw / arrow.get_width()
        self._blit_world(screen, pygame.transform.smoothscale(arrow, (int(aw), int(ah))),
                         x - aw / 2, floor_y - ah, k)

    def _draw_cabin(self, screen, k):
        """Cabin art scaled from its real size; its floor line sits on the logical cabin floor."""
        cab = self.level.cabin
        if self.cabin_img is None:
            try:
                self.cabin_img = self.images.load("level03/objects/elevator_cabin.png")
            except (pygame.error, FileNotFoundError):
                self.cabin_img = False
        if not self.cabin_img:
            tl = self._to_screen(T.CABIN_CX - T.CABIN_W / 2, cab.y - 200)
            pygame.draw.rect(screen, (150, 140, 120),
                             pygame.Rect(tl[0], tl[1], int(T.CABIN_W * k), int(200 * k)), 3)
            return
        iw, ih = self.cabin_img.get_size()
        s = T.CABIN_DRAW_W / iw                       # world px per art px
        top_left = (T.CABIN_CX - T.CABIN_DRAW_W / 2, cab.y - T.CABIN_FLOOR_FRAC * ih * s)
        tl = self._to_screen(*top_left)
        size = (max(1, int(round(T.CABIN_DRAW_W * k))), max(1, int(round(ih * s * k))))
        screen.blit(pygame.transform.smoothscale(self.cabin_img, size), (int(round(tl[0])), int(round(tl[1]))))

    def _sign_images(self, room):
        """(arrow, guide) for a chamber door, loaded once."""
        cache = self.__dict__.setdefault("_sign_cache", {})
        if room not in cache:
            d = T.DOORS[room]
            arrow = self.images.load("level03/guidance/" + d["arrow"] + ".png")
            guide = self.images.load("level03/guidance/" + d["guide"] + ".png")
            cache[room] = (arrow, guide)
        return cache[room]

    def _opposite_arrow(self, d):
        cache = self.__dict__.setdefault("_arrow_rev", {})
        name = d["arrow"]
        if name not in cache:
            other = "arrow_left" if name == "arrow_right" else "arrow_right"
            cache[name] = self.images.load("level03/guidance/" + other + ".png")
        return cache[name]

    def _draw_signs(self, screen, k):
        """Physical wooden signs: only the sign of the chamber the cabin is docked at."""
        cab = self.level.cabin
        if cab.moving_now:
            return
        if cab.stop == T.SUMMIT_DOOR["stop"]:
            self._draw_sign_arrow(screen, k, "arrow_right", T.SUMMIT_DOOR["sign_x"],
                                  T.STOP_Y[T.SUMMIT_DOOR["stop"]])
        for room, d in T.DOORS.items():
            if cab.stop != d["stop"]:
                continue
            try:
                arrow, guide = self._sign_images(room)
            except (pygame.error, FileNotFoundError, KeyError):
                continue
            if self.level.flag(room + "_done"):

                arrow = self._opposite_arrow(d)
            floor_y = T.STOP_Y[d["stop"]]
            aw = T.SIGN_SIZE[0]
            ah = arrow.get_height() * aw / arrow.get_width()
            base = self._to_screen(d["sign_x"] - aw / 2, floor_y - ah)
            screen.blit(pygame.transform.smoothscale(arrow, (max(1, int(aw * k)), max(1, int(ah * k)))),
                        (int(round(base[0])), int(round(base[1]))))
            gw = T.GUIDE_WIDTH
            gh = guide.get_height() * gw / guide.get_width()
            gtl = self._to_screen(d["sign_x"] - gw / 2, floor_y - ah - 8 - gh)
            screen.blit(pygame.transform.smoothscale(guide, (max(1, int(gw * k)), max(1, int(gh * k)))),
                        (int(round(gtl[0])), int(round(gtl[1]))))


    PROMPT_FADE_SPEED = 7.0                  # alpha per second, both fade in and fade out

    def _draw_keycap(self, screen, key, label, alpha):
        font_key = self.fonts.get(24, "semibold")
        font_label = self.fonts.get(22)
        cap, h = 40, 56
        lw = font_label.size(label)[0]
        w = 8 + cap + 12 + lw + 20
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(surf, (64, 30, 70, 230), (0, 0, w, h), border_radius=12)
        pygame.draw.rect(surf, (214, 176, 96), (0, 0, w, h), width=2, border_radius=12)
        cx, cy = 8, (h - cap) // 2
        pygame.draw.rect(surf, (150, 120, 84), (cx, cy + 4, cap, cap - 4), border_radius=8)   # keycap edge
        pygame.draw.rect(surf, (246, 236, 206), (cx, cy, cap, cap - 4), border_radius=8)      # keycap top
        pygame.draw.rect(surf, (214, 176, 96), (cx, cy, cap, cap - 4), width=1, border_radius=8)
        letter = font_key.render(key.upper(), True, (44, 24, 40))
        surf.blit(letter, letter.get_rect(center=(cx + cap / 2, cy + (cap - 4) / 2)))
        text = font_label.render(label, True, (246, 230, 196))
        surf.blit(text, (cx + cap + 12, (h - text.get_height()) // 2))
        surf.set_alpha(max(0, min(255, int(255 * alpha))))

        relay_prompt = (self.level.room == "shadow" and label in ("Activate relay", "Light lantern")) or (self.level.room == "generator" and label in ("Open console", "Light lantern"))
        screen.blit(surf, (W // 2 - w // 2, H - (188 if relay_prompt else 124)))

    def _draw_prompt(self, screen):
        """One contextual keycap prompt."""
        if self.message_t > 0:
            surf = self.fonts.get(24).render(self.message, True, (240, 240, 240))
            screen.blit(surf, surf.get_rect(midbottom=(W // 2, 136)))
        dt = getattr(self, "_frame_dt", 0.0)              # the scene's own frame step, set in update()
        room = self.level.room
        if room != getattr(self, "_prompt_room", None):      # no stale prompt across a transition
            self._prompt_room = room
            self._prompt_cur, self._prompt_a = None, 0.0
        info = self.level.prompt_info()
        if room == "generator" and not self.level.flag("generator_started") and not self.level.lantern_ready() and self.level.state.energy > 0:
            info = ("L", "Light lantern")
        relay_prompt = info is not None and ((room == "shadow" and info[1] in ("Activate relay", "Light lantern")) or (room == "generator" and info[1] in ("Open console", "Light lantern")))
        blocked = ((self.guidance.alpha() > 0.0 and self.guidance.current is not None) and not relay_prompt) or self.level.modal_open
        if info is not None and not blocked:
            self._prompt_cur = info
            target = 1.0
        else:
            target = 0.0
        if blocked:
            self._prompt_a = 0.0
        else:
            step = self.PROMPT_FADE_SPEED * dt
            self._prompt_a += max(-step, min(step, target - self._prompt_a))
        if self._prompt_a <= 0.01 and target == 0.0:
            self._prompt_cur = None
        if self._prompt_cur is not None and self._prompt_a > 0.0:
            key, label = self._prompt_cur
            self._draw_keycap(screen, key, label, self._prompt_a)

    def _draw_guidance(self, screen):
        a = self.guidance.alpha()
        if a <= 0.0 or self.guidance.current is None:
            return
        surf = self.fonts.get(26).render(self.guidance.current, True, (244, 205, 120))
        surf.set_alpha(int(255 * a))
        screen.blit(surf, surf.get_rect(midbottom=(W // 2, H - 150)))

    def _key_count(self):
        """Permanent keys: the Level 01 and 02 keys from the save, plus the purple key once taken."""
        base = len([k for k in self.owned_keys if k in ("level01", "level02")])
        return base + (1 if self.level.flag("purple_taken") else 0)

    def _draw_hud(self, screen):
        st = self.level.state
        have = dict(zip(MISSION_NAMES, self.level.hud_states()))
        self.hud.draw(screen, st.hearts, C.MAX_HEARTS, st.energy, self._key_count(), 3, have,
                      self.level.objective())

    # Lighting
    LIT_ROOMS = ("shadow", "generator")

    def _lantern_screen(self, k):
        """Lantern flame position in screen pixels, from the same transform as Lumina's sprite."""
        p = self.level.player
        fx, fy = self._to_screen(p.x, p.y)
        s = C.LUMINA_SCALE * k * self.CHAR_ROOM_SCALE.get(self.level.room, 1.0)
        ox, oy = fx - C.LUMINA_PIVOT[0] * s, fy - C.LUMINA_PIVOT[1] * s
        hx, hy = C.LANTERN_HAND["right" if p.facing >= 0 else "left"]
        return ox + hx * s, oy + hy * s

    def _scaled_darkness(self, room, k):
        key = (room, round(k, 4))
        if key not in self._dark_cache:
            ww, wh = self._world_size()
            src = self.light._darkness(room)
            self._dark_cache[key] = pygame.transform.smoothscale(src, (int(ww * k) + 1, int(wh * k) + 1))
        return self._dark_cache[key]

    def _draw_lighting(self, screen, k, lantern):
        """Level 02 lantern rules and look: ambient darkness minus the lantern, warm tint, flame glow."""
        room = self.level.room
        if room == "generator":
            ambient = 1.0
            if self.level.flag("generator_started"):
                ambient = 1.0 - smoothstep(max(0.0, min(1.0, ((self._act_t or 0.0) - 0.8) / 2.5)))
            if ambient > 0.0:
                self._blit_darkness(screen, k, lantern, room, ambient)
                if self.light.active:
                    radius = T.GENERATOR["light_radius"] * k
                    d = max(2, int(round(2 * radius)))
                    key = ("generator_tint", d)
                    if key not in self._mask_cache:
                        self._mask_cache[key] = pygame.transform.smoothscale(self.light._tint_surface(), (d, d))
                    tint = self._mask_cache[key]
                    tint.set_alpha(int(255 * self.light.k * ambient))
                    lx, ly = lantern
                    screen.blit(tint, (int(round(lx - d / 2)), int(round(ly - d / 2))))
                    self.light.draw_source(screen, lantern)
            return
        if room in self.LIT_ROOMS:
            self._blit_darkness(screen, k, lantern, room)
        self.light.draw_tint(screen, lantern)
        self.light.draw_source(screen, lantern)

    def _blit_darkness(self, screen, k, lantern, room, ambient=1.0):
        dark = self._scaled_darkness(room, k)
        view = self._dark_view
        view.fill((0, 0, 0, 0))
        view.blit(dark, (0, 0), area=pygame.Rect(int(self.cam_x * k), int(self.cam_y * k), W, H))
        level = int(round(self.light.k * C.LANTERN_LEVELS))
        if level > 0:
            lx, ly = lantern
            r = (T.GENERATOR["light_radius"] if room == "generator" else C.LANTERN_RADIUS) * k
            d = max(2, int(round(2 * r)))
            key = (level, d)
            if key not in self._mask_cache:
                self._mask_cache[key] = pygame.transform.smoothscale(self.light._removal_mask(level), (d, d))
            view.blit(self._mask_cache[key], (int(round(lx - r)), int(round(ly - r))),
                      special_flags=pygame.BLEND_RGBA_MULT)
        view.set_alpha(int(255 * ambient))
        screen.blit(view, (0, 0))
        view.set_alpha(255)

    PANEL_RECT = (340, 600, 600, 84)        # x, y, w, h on the 1280 x 720 screen
    PORTRAIT_RECT = (354, 614, 56, 56)      # inside the frame, 14 px inset
    TEXT_RECT = (424, 612, 486, 60)

    def _draw_nir_panel(self, screen):
        """The Level 02 dialogue panel: same art, same rectangles, same text style."""
        a = self.guidance.alpha()
        if a <= 0.0 or self.guidance.current is None:
            return


        px, py, pw, ph = self.PANEL_RECT
        layer = pygame.Surface((pw, ph), pygame.SRCALPHA)
        panel, ppos = self.images.fit("hud/nir_dialogue_panel.png", (0, 0, pw, ph))
        layer.blit(panel, ppos)
        nx, ny, nw, nh = self.PORTRAIT_RECT
        portrait, npos = self.images.fit("hud/nir_portrait.png", (nx - px, ny - py, nw, nh))
        layer.blit(portrait, npos)
        tx, ty, tw, th = self.TEXT_RECT
        icon = PICTOGRAM_FOR_TEXT.get(self.guidance.current)

        text(layer, self.fonts, "Nir", (tx - px, ty - py), size=22, color=(120, 74, 28),
             anchor="topleft", shadow=False)
        lines = wrap(self.fonts, self.guidance.current, tw - (52 if icon else 0), size=22)
        for i, ln in enumerate(lines[:2]):
            text(layer, self.fonts, ln, (tx - px, ty - py + 26 + i * 26), size=22, color=(44, 28, 18),
                 anchor="topleft", shadow=False)
        icon = PICTOGRAM_FOR_TEXT.get(self.guidance.current)
        if icon:
            img, ipos = self.images.fit(icon if "/" in icon else "level03/guidance/%s.png" % icon,
                                        (tx - px + tw - 46, ty - py + 4, 42, 42))
            layer.blit(img, ipos)
        layer.set_alpha(int(255 * a))
        screen.blit(layer, (px, py))

    def _screen_art(self, rel, width_world, alpha=255):
        """Painted sprite at a world width, in screen pixels (for the modal)."""
        key = (rel, round(width_world, 1), alpha)
        cache = self._cache_screen
        if key not in cache:
            src = self.images.load(rel)
            w = max(1, int(width_world * GEN_SCALE))
            h = max(1, int(src.get_height() * w / src.get_width()))
            img = pygame.transform.smoothscale(src, (w, h))
            if alpha != 255:
                img.set_alpha(alpha)
            cache[key] = img
        return cache[key]

    def _modal_art(self):
        if "modal" not in self._cache_screen:
            self._cache_screen["modal"] = pygame.transform.smoothscale(
                self.images.load("level03/final/console_modal.png"), (W, H))
        return self._cache_screen["modal"]

    def _key_art(self, key, box_w, box_h):
        """The real key PNG fitted inside a screen box (aspect kept)."""
        rel = {"gold": "level03/final/golden_key_reference.png",
               "blue": "level03/final/blue_key_reference.png",
               "purple": "level03/objects/purple_key.png"}[key]
        ck = ("key", key, box_w, box_h)
        if ck not in self._cache_screen:
            src = self.images.load(rel)
            s = min(box_w / src.get_width(), box_h / src.get_height())
            self._cache_screen[ck] = pygame.transform.smoothscale(
                src, (max(1, int(src.get_width() * s)), max(1, int(src.get_height() * s))))
        return self._cache_screen[ck]

    def _blit_key_centred(self, screen, key, cx, cy, box=100):
        img = self._key_art(key, box, box)
        screen.blit(img, img.get_rect(center=(int(cx), int(cy))))

    def _draw_modal(self, screen):
        dim = pygame.Surface((W, H), pygame.SRCALPHA)
        dim.fill((0, 0, 0, 150))
        screen.blit(dim, (0, 0))
        screen.blit(self._modal_art(), (0, 0))
        glow_t = self._ui_t

        for key in KEYS:
            if self.level.console.installed(key) and key not in self._fly:
                gx, gy = self._socket_centre(key)
                glow = self._screen_art("objects/glow.png", 230.0,
                                        int(150 + 80 * math.sin(glow_t * 3.0)))
                screen.blit(glow, glow.get_rect(center=(int(gx), int(gy))))
                self._blit_key_centred(screen, key, gx, gy, box=110)
        # loose keys in the tray
        for key in KEYS:
            if key not in self.level.owned or self.level.console.installed(key):
                continue
            if key in self._fly or (self.drag and self.drag[0] == key):
                continue
            c = self._key_rect(key).center
            self._blit_key_centred(screen, key, c[0], c[1])

        for key in KEYS:
            p = self._fly_pos(key)
            if p is not None:
                self._blit_key_centred(screen, key, p[0], p[1])
        if self.drag:
            key, pos, off = self.drag
            self._blit_key_centred(screen, key, pos[0] + off[0], pos[1] + off[1])
        self._draw_start_button(screen)
        hint = self.level.console_ready_text()
        ht = self.fonts.get(24).render(hint, True, (240, 230, 200))
        screen.blit(ht, ht.get_rect(midbottom=(W // 2, H - 14)))
        if self.message_t > 0:
            surf = self.fonts.get(24).render(self.message, True, (240, 240, 240))
            screen.blit(surf, surf.get_rect(midbottom=(W // 2, H - 44)))

    def _draw_start_button(self, screen):
        """START lives in the console's own orb: no rectangular button image is drawn (the old"""
        rect = self._start_rect()
        if self.level.console.can_start():
            pulse = int(120 + 100 * math.sin(self._ui_t * 3.0))
            glow = self._screen_art("objects/glow.png", 300.0, max(0, min(255, pulse)))
            screen.blit(glow, glow.get_rect(center=rect.center))


    RECHARGE_W = 96.0

    def _draw_station(self, screen, k, x, floor_y):
        """The original recharge structure standing on the floor, with a faint secondary glow behind it."""
        glow = self._art("objects/glow.png", 150.0).copy()
        glow.set_alpha(int(70 + 40 * math.sin(self._anim_t * 2.4)))
        self._blit_world_centre(screen, glow, x, floor_y - 52.0, k)
        st = self._art("level03/objects/recharge_station.png", self.RECHARGE_W)
        self._blit_world(screen, st, x - st.get_width() / 2.0, floor_y - st.get_height(), k)

    def _draw_recharge_station(self, screen, k, pos):
        self._draw_station(screen, k, pos[0], pos[1])

    def _draw_guide_sign(self, screen, k, pos):
        x, floor_y = pos
        sign = self._art("level03/guidance/guide_generator.png", round(265.0 / k, 2))
        self._blit_world(screen, sign, x - sign.get_width() / 2.0, floor_y - sign.get_height(), k)

    def _draw_purple_key(self, screen, k, cx, cy, width, alpha, t):
        glow = self._art("objects/glow.png", 260.0 * width / 112.0).copy()
        glow.set_alpha(max(0, min(255, int(alpha * (0.22 + 0.10 * math.sin(t * 3.0))))))  # restrained halo
        self._blit_world(screen, glow, cx - glow.get_width() / 2.0, cy - glow.get_height() / 2.0, k)
        key = self._art("level03/objects/purple_key.png", width).copy()
        key.set_alpha(max(0, min(255, int(alpha))))
        self._blit_world(screen, key, cx - key.get_width() / 2.0, cy - key.get_height() / 2.0, k)

    def _draw_barrier(self, screen, k, pos, alpha):
        if alpha <= 0.5:
            return
        art = self._art("level03/objects/key_barrier.png", 190.0).copy()
        art.set_alpha(int(max(0, min(255, alpha))))
        self._blit_world_centre(screen, art, pos[0], pos[1], k)

    def _draw_summit(self, screen, k):
        su = T.SUMMIT
        px, py = su["pedestal"]
        t = self.level.time
        taken = self.level.flag("purple_taken")
        self._draw_recharge_station(screen, k, su["recharge"])
        if taken:                                    # sign appears once the key is collected
            self._draw_guide_sign(screen, k, su["arrow"])
        if not self.level.flag("barrier_lifted"):
            pulse = 0.88 + 0.12 * math.sin(self._anim_t * 2.0)
            self._draw_barrier(screen, k, su["barrier_center"], 255 * pulse)
        elif not taken:

            out = min(1.0, getattr(self, "_barrier_out", 0.0) + getattr(self, "_frame_dt", 0.0) / 1.2)
            self._barrier_out = out
            settle = 70.0 + 25.0 * math.sin(self._anim_t * 1.6)
            a = settle + (255.0 - settle) * (1.0 - smoothstep(out))
            self._draw_barrier(screen, k, (px, py - 95.0 + math.sin(self._anim_t * 2.2) * 7.0), a)
        if self.level.flag("barrier_lifted") and not taken:
            bob = math.sin(self._anim_t * 2.2) * 7.0
            self._draw_purple_key(screen, k, px, py - 95.0 + bob, 112.0, 255, self._anim_t)
            for i in range(10):                          # motes drifting around the key
                ang = i * 0.63 + self._anim_t * 0.9
                r = 70.0 + 14.0 * math.sin(self._anim_t * 1.7 + i)
                mx = px + math.cos(ang) * r
                my = py - 95.0 + math.sin(ang) * r * 0.8 + bob
                col = (230, 200, 255) if i % 2 else (255, 215, 120)
                sx, sy = self._to_screen(mx, my)
                pygame.draw.circle(screen, col, (int(sx), int(sy)), max(1, int(2.5 * k)))
        elif self._purple_fx_t is not None:              # collection: swell, fade, burst
            f = self._purple_fx_t
            grow = 1.0 + 0.6 * smoothstep(min(1.0, f / 0.6))
            fade = 1.0 - smoothstep(min(1.0, max(0.0, (f - 0.4) / 1.0)))
            self._draw_purple_key(screen, k, px, py - 95.0, 112.0 * grow, int(255 * fade), t)
            for i in range(14):
                ang = i * (math.tau / 14.0)
                r = 40.0 + 220.0 * min(1.0, f / 1.2)
                sx, sy = self._to_screen(px + math.cos(ang) * r, py - 95.0 + math.sin(ang) * r * 0.7)
                pygame.draw.circle(screen, (230, 200, 255) if i % 2 else (255, 215, 120),
                                   (int(sx), int(sy)), max(1, int(3 * k * fade + 1)))


    def _draw_activation(self, screen, k):
        if self._act_t is None:
            return
        t = self._act_t
        if t < 1.0:                                      # the console interface fades out
            fade = self._modal_art().copy()
            fade.set_alpha(int(255 * (1.0 - smoothstep(t / 1.0))))
            screen.blit(fade, (0, 0))
        b = smoothstep(min(1.0, max(0.0, (t - 0.8) / 2.5)))   # illumination builds up
        if t >= 0.8:
            spin = 540.0 * smoothstep(min(1.0, (t - 0.8) / 4.0))
            room_glow = self._art("objects/glow.png", 620.0).copy()
            room_glow.set_alpha(int(120 * b))
            self._blit_world_centre(screen, room_glow, 838.0, 372.0, k)
            core = self._art("level03/objects/generator_core.png", T.GENERATOR["core_d"])
            rotated = pygame.transform.rotate(core, -spin)
            self._blit_world_centre(screen, rotated, 838.0, 372.0, k)
            for i in range(22):                           # energy particles spiral outward
                ph = (t * 0.55 + i / 22.0) % 1.0
                ang = i * 0.9 + t * 1.2
                r = 60.0 + 210.0 * ph
                sx, sy = self._to_screen(838.0 + math.cos(ang) * r, 372.0 + math.sin(ang) * r * 0.75)
                col = (200, 150, 255) if i % 2 else (255, 215, 120)
                dim = 0.3 + 0.7 * b * (1.0 - ph)
                pygame.draw.circle(screen, tuple(int(c * dim) for c in col), (int(sx), int(sy)),
                                   max(1, int(3 * k)))


    def _blit_world_centre(self, screen, surf, cx, cy, k):
        """Blit a world-space sprite centred on world (cx, cy)."""
        self._blit_world(screen, surf, cx - surf.get_width() / 2.0, cy - surf.get_height() / 2.0, k)

