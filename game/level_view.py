"""Broken Crossing drawing and input."""
import math
from typing import Optional

import pygame

from . import config as C
from . import physics as P
from .assets import Fonts, Images, Sounds, load_json
from .entities import Lift, Thorn
from .guidance import Guidance
from .hud import HUD, visual_patch
from .level_logic import LevelOne, eval_condition
from .lighting import LanternLight
from .puzzle import MemoryPuzzle, TIMEOUT, WON
from .ui import draw_prompt, Button, Hitboxes, draw_glow, text, wrap

WORLD_H = 724
VIEW_W, VIEW_H = C.LOGICAL_W, C.LOGICAL_H


IMPORTANT = {"bridge_patch", "gate_lock", "rope_chest", "planks_chest", "lever", "checkpoint"}
PUZZLE_FACES = ["puzzle/card_flower.png", "puzzle/card_lantern.png",
                "puzzle/card_mushroom.png", "puzzle/card_crystal.png"]
RUNE_DOOR = {"rune_leaf": "door1", "rune_crystal": "door2", "rune_moon": "door3"}
# Two-chest inspection panel (screen space).
CHEST_BOXES = {0: (430, 250, 250, 300), 1: (760, 250, 250, 300)}
CHEST_CLOSE = (1120, 110, 60, 60)
SIGN_CENTER_WORLD = (1175, 330)   # visual_patch hub.bridge_sign_anchor_world
SIGN_SIZE = (120, 138)
ANIM_NAMES = ("idle", "walk", "run", "jump", "fall", "land", "interact")


class Animator:
    """Plays a list of frames from a manifest."""

    def __init__(self, images: Images, manifest: dict, scale: float):
        self.images = images
        self.scale = scale
        self.pivot = manifest["pivot_px"]
        self.anims = {}
        for name, a in manifest["animations"].items():
            if name not in ANIM_NAMES:
                continue
            frames = a["frames"]
            self.anims[name] = {"fps": float(a["fps"]), "right": [f["right"] for f in frames],
                                "left": [f["left"] for f in frames],
                                "loop": name not in ("jump", "fall", "land", "interact")}
        self.cache = {}

    def frame(self, name: str, t: float, facing: int):
        a = self.anims.get(name) or self.anims["idle"]
        n = len(a["right"])
        i = int(t * a["fps"])
        i = i % n if a["loop"] else min(i, n - 1)
        side = "right" if facing >= 0 else "left"
        rel = a[side][i]
        key = (rel, self.scale)
        if key not in self.cache:
            src = self.images.load(rel)
            w, h = src.get_size()
            self.cache[key] = pygame.transform.smoothscale(src, (round(w * self.scale), round(h * self.scale)))
        return self.cache[key]


class LevelScene:
    """One play-through of Level 01."""

    def __init__(self, app, logic: LevelOne):
        self.app = app
        self.g = logic
        self.images: Images = app.images
        self.fonts: Fonts = app.fonts
        self.sounds: Sounds = app.sounds
        self.vp = visual_patch()
        self.hud = HUD(self.images, self.fonts)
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
        self.hover_pos = (0, 0)
        self.puzzle: Optional[MemoryPuzzle] = None
        self.hollow_hint = 0.0          # first-entry lantern icon (seconds left)
        self.lit_in_hollow = False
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
        self.acc = 0.0
        self.hitboxes = Hitboxes([
            Button("chest_0", CHEST_BOXES[0]),
            Button("chest_1", CHEST_BOXES[1]),
            Button("chest_close", CHEST_CLOSE),
        ])
        self.snap_camera()

    # Helpers
    def ctx(self):
        return self.g.ctx()

    def snap_camera(self):
        p = self.g.player
        self.cam_x = self._cam_target(p.x, p.facing)
        self.cam_y = 2.0

    def _cam_target(self, px, facing):
        t = px - VIEW_W / 2 + facing * 90
        return max(0.0, min(self.g.room.world_w - VIEW_W, t))

    def _sound(self, name, vol=1.0):
        self.sounds.play(name, vol)

    def _handle_events(self, events):
        for ev in events:
            k = ev["type"]
            if k == "jump":
                self._sound("jump", 0.7)
            elif k == "land":
                self.land_timer = 0.18
                self._sound("land", 0.5)
            elif k == "land_hard":
                self.land_timer = 0.18
                self._sound("land", 0.9)
            elif k == "damage":
                self._sound("damage")
            elif k == "fade":
                self.fade = 1.0
            elif k == "room":
                self.snap_camera()
                self.nir_x, self.nir_y = self.g.player.x - 40, self.g.player.y
                if ev.get("room") == "hollow":
                    self.hollow_hint = 8.0
                    self.lit_in_hollow = False
            elif k == "charge":
                self._sound("charge")
            elif k == "lantern_on":
                self._sound("lantern_on")
                self.lit_in_hollow = True
            elif k == "lantern_off":
                self._sound("lantern_off")
            elif k == "chest_open":
                self._sound("chest")
            elif k == "chest_taken":
                self._sound("collect")
                self.app.on_collect(ev.get("reward"))
            elif k == "lever":
                self._sound("lever")
            elif k in ("lift_move", "lift_arrive"):
                self._sound("lift", 0.6)
            elif k == "bridge_repaired":
                self._sound("bridge")
            elif k == "repair_fail":
                self._sound("error")
            elif k == "blocked":
                self._sound("error", 0.6)
            elif k == "cave_found":
                self._sound("match", 0.8)
            elif k == "guidance_cancel":
                self.guidance.cancel(ev.get("text", ""))
            elif k == "wrong_door":
                self._sound("door", 0.6)
            elif k == "chest_empty":
                self._sound("click")
            elif k == "open_chests":
                self._sound("door")
            elif k == "open_puzzle":
                self._sound("door")
            elif k == "gate_open":
                self._sound("unlock")
            elif k == "key_collected":
                self._sound("unlock")
            elif k == "level_complete":
                self.app.level_complete()
            elif k == "game_over":
                self.app.game_over()
            elif k == "save_request":
                self.app.save_snapshot(self)
            elif k == "click":
                self._sound("click", 0.6)
            elif k == "respawn":
                self.fade = 0.6

    # Update
    def update(self, dt: float):
        dt = min(dt, C.MAX_FRAME_TIME)
        self.anim_t += dt
        self.nir_t += dt
        self.land_timer = max(0.0, self.land_timer - dt)
        self.interact_timer = max(0.0, self.interact_timer - dt)
        self.fade = max(0.0, self.fade - dt / C.FADE_TIME)
        self.hollow_hint = max(0.0, self.hollow_hint - dt)


        while self.g.dialogue_queue:
            self.guidance.offer(self.g.dialogue_queue.pop(0))
        self.guidance.update(dt)

        if self.g.puzzle_open:               # timer runs only while the panel is open
            self._update_puzzle(dt)


        self.light.set_target(self.g.state.lantern_on, self.g.state.energy)
        self.light.update(dt)

        self.acc += dt
        steps = 0
        while self.acc >= C.PHYSICS_DT and steps < 12:
            if self.g.puzzle_open or self.g.modal:
                intent = P.Intent()          # the world is frozen while a panel is open
            else:
                intent = self._intent()
            self.prev_x, self.prev_y = self.g.player.x, self.g.player.y
            self.g.update(C.PHYSICS_DT, intent)
            self._handle_events(self.g.events)
            self.g.events.clear()
            self.acc -= C.PHYSICS_DT
            steps += 1
            self.jump_queued = False
        if steps >= 12:
            self.acc = 0.0
        if steps == 0 and not hasattr(self, "prev_x"):
            self.prev_x, self.prev_y = self.g.player.x, self.g.player.y

        # Lumina animation state
        p = self.g.player
        if not p.grounded:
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
        self._update_camera(dt)

    def _intent(self):
        keys = pygame.key.get_pressed()
        move = 0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            move -= 1
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            move += 1
        jump_held = bool(keys[pygame.K_SPACE] or keys[pygame.K_w] or keys[pygame.K_UP])
        pressed = self.jump_queued
        return P.Intent(move=move, jump_pressed=pressed, jump_held=jump_held,
                        down_held=bool(keys[pygame.K_s] or keys[pygame.K_DOWN]))

    def _update_camera(self, dt):
        p = self.g.player
        rx, _ = self._render_pos()
        target = self._cam_target(rx, p.facing)
        k = 1 - math.exp(-dt * 6.0)
        self.cam_x += (target - self.cam_x) * k

    def _update_nir(self, dt):
        """Smooth follow: Nir trails Lumina on the side opposite her facing."""
        p = self.g.player
        behind = -p.facing * 46
        tx, ty = p.x + behind, p.y
        k = 1 - math.exp(-dt * 5.0)
        self.nir_x += (tx - self.nir_x) * k
        self.nir_y += (ty - self.nir_y) * min(1.0, k * 1.5)
        dist = abs(tx - self.nir_x)
        if not p.grounded:
            self.nir_state = "jump"
        elif dist > 120:
            self.nir_state = "run"
        elif dist > 6:
            self.nir_state = "walk"
        else:
            self.nir_state = "idle"

    # Puzzle
    def _update_puzzle(self, dt):
        if self.puzzle is None:
            cfg = self.g.puzzle_cfg or {}
            self.puzzle = MemoryPuzzle(duration=cfg.get("timer", 60), preview=cfg.get("preview", 3),
                                       mismatch=cfg.get("mismatch", 1), hints=cfg.get("hints", 1))
        if self.puzzle.state == TIMEOUT:

            self.puzzle.new_attempt()
            return
        events = self.puzzle.update(dt)
        if "timeout" in events:
            self._sound("error")
            self.g.puzzle_timeout()
        if self.puzzle.state == WON and self.g.puzzle_open:
            self._sound("win")
            self.g.puzzle_won()

    def puzzle_open(self):
        return self.g.puzzle_open

    def puzzle_click(self, pos):
        if self.puzzle is None:
            return
        pz = self.vp["puzzle"]
        for i, box in enumerate(pz["card_rects"]):
            if _inside(pos, box):
                ev = self.puzzle.click(i)
                if ev == "flip":
                    self._sound("flip")
                elif ev == "match":
                    self._sound("match")
                elif ev == "mismatch":
                    self._sound("mismatch")
                return
        if _inside(pos, pz["restart_hitbox"]):
            self._sound("click")
            self.puzzle.restart()
        elif _inside(pos, pz["hint_hitbox"]):
            if self.puzzle.hint():
                self._sound("charge", 0.5)
        elif _inside(pos, pz["close_hitbox"]):
            self._sound("click")
            self.g.puzzle_closed()

    # Input
    def handle_event(self, event):
        if event.type == pygame.MOUSEMOTION:
            self.hover_pos = event.pos
            return
        if self.g.modal == "hollow_chests" and event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._chest_click(event.pos)
            return
        if self.g.puzzle_open:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                self.puzzle_click(event.pos)
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self.g.puzzle_closed()
            return
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.g.modal:
                    self.g.close_modal()
                else:
                    self.app.open_pause()
            elif event.key == pygame.K_e:
                if self.g.modal == "hollow_chests":
                    self.g.confirm_chest()
                    self._handle_events(self.g.events)
                    self.g.events.clear()
                    return
                if self.g.modal:
                    return
                self.g.interact()
                self.interact_timer = 0.3
            elif event.key == pygame.K_l:
                self.g.toggle_lantern()
            elif event.key in (pygame.K_SPACE, pygame.K_w, pygame.K_UP):
                self.jump_queued = True
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and not self.g.modal:
            if _inside(event.pos, self.vp["hud"]["pause_rect"]):
                self.app.open_pause()

    def _chest_click(self, pos):
        if _inside(pos, CHEST_CLOSE):
            self.g.close_modal()
            return
        for i, box in CHEST_BOXES.items():
            if _inside(pos, box):
                self.g.choose_chest(i)
                self._handle_events(self.g.events)
                self.g.events.clear()
                return

    # Draw
    def draw(self, screen: pygame.Surface):
        cx, cy = int(round(self.cam_x)), int(round(self.cam_y))
        room = self.g.room
        screen.blit(self.images.load(room.image), (-cx, -cy))              # 1 background
        self._draw_placements(screen, cx, cy, important=False)            # 2 scenery
        lv = self._lantern_view(cx, cy)
        self.light.draw_darkness(screen, room.key, (cx, cy), lv)          # 3 darkness - lantern
        self.light.draw_tint(screen, lv)                                  # 4 warm world tint
        self._draw_placements(screen, cx, cy, important=True)             #   important objects
        self._draw_world_objects(screen, cx, cy)
        self._draw_key(screen, cx, cy)
        self._draw_sign(screen, cx, cy)
        self._draw_characters(screen, cx, cy)
        self.light.draw_source(screen, lv)                                # 5 lantern source glow
        self._draw_prompt(screen, cx, cy)                                 # 7 prompts
        self.hud.draw(screen, self.g.state.hearts, C.MAX_HEARTS, self.g.state.energy,      # 6 HUD
                      self.app.progress.key_count, 3,
                      {"rope": self.g.flag("rope"), "planks": self.g.flag("planks"),
                       "hook": self.g.hook_taken}, self._objective())
        self._draw_nir_panel(screen)
        if self.g.modal == "hollow_chests":
            self._draw_chest_modal(screen)                               # 8 panels
        if self.g.puzzle_open:
            self._draw_puzzle(screen)
        if self.fade > 0:
            veil = pygame.Surface((VIEW_W, VIEW_H))
            veil.fill((4, 2, 12))
            veil.set_alpha(int(255 * self.fade))
            screen.blit(veil, (0, 0))

    # Geometry
    def _render_pos(self):
        """Lumina's feet position blended between physics steps (no judder)."""
        p = self.g.player
        px, py = getattr(self, "prev_x", p.x), getattr(self, "prev_y", p.y)
        if abs(p.x - px) > 60 or abs(p.y - py) > 60:
            return p.x, p.y
        a = max(0.0, min(1.0, self.acc / C.PHYSICS_DT))
        return px + (p.x - px) * a, py + (p.y - py) * a

    def _lumina_origin(self, cx, cy):
        """Top-left of Lumina's frame in viewport space (feet anchor, stable)."""
        x, y = self._render_pos()
        s = C.LUMINA_SCALE
        return x - cx - C.LUMINA_PIVOT[0] * s, y - cy - C.LUMINA_PIVOT[1] * s

    def _lantern_view(self, cx, cy):
        """Approximate lantern hand in viewport space (idle-pose anchor, see README)."""
        p = self.g.player
        ox, oy = self._lumina_origin(cx, cy)
        hx, hy = C.LANTERN_HAND["right" if p.facing >= 0 else "left"]
        s = C.LUMINA_SCALE
        return ox + hx * s, oy + hy * s

    # Placements
    def _placement_visible(self, pl) -> bool:
        cond = pl.get("condition")
        return not (cond and not eval_condition(cond, self.ctx()))

    def _draw_placements(self, screen, cx, cy, important: bool):
        for pl in self.g.room.placements:
            pid = pl["id"]
            if pid.startswith("rune_") or pid == "key_gold":
                continue
            if (pid in IMPORTANT) != important:
                continue
            if not self._placement_visible(pl):
                continue
            rel = pl["file"]
            if pl.get("switch_to") and self.g.flag(pl.get("reward", "")):
                rel = pl["switch_to"]
            if pl.get("switch_to"):
                self._draw_chest(screen, pl, rel, cx, cy)
            else:
                self._draw_fit(screen, rel, pl["rect"], cx, cy)

    def _draw_chest(self, screen, pl, rel, cx, cy):
        """Closed and open chests share one scale and bottom-centre anchor (no jump)."""
        x, y, w, h = pl["rect"]
        closed = self.images.load(pl["file"])
        cw, ch = closed.get_size()
        k = min(w / cw, h / ch)
        img = self.images.load(rel)
        iw, ih = img.get_size()
        size = (max(1, round(iw * k)), max(1, round(ih * k)))
        img = self.images.load(rel, size)
        bx = x + w / 2 - size[0] / 2 - cx
        by = y + h - size[1] - cy
        screen.blit(img, (round(bx), round(by)))

    def _draw_fit(self, screen, rel, rect, cx, cy, alpha=None):
        surf, pos = self.images.fit(rel, (int(rect[0]) - cx, int(rect[1]) - cy, int(rect[2]), int(rect[3])))
        if alpha is not None:
            surf = surf.copy()
            surf.set_alpha(alpha)
        screen.blit(surf, pos)

    def _draw_world_objects(self, screen, cx, cy):
        room = self.g.room
        if room.key == "challenge":
            for th in room.thorns:
                self._draw_thorn(screen, th, cx, cy)
            lift = room.lift
            self._draw_rope(screen, lift, cx, cy)
            rect = lift.rect()
            self._draw_fit(screen, "objects/moving_platform.png", (rect[0], rect[1], rect[2], rect[3]), cx, cy)
        if room.key == "hollow":
            self._draw_runes(screen, cx, cy)

    def _draw_runes(self, screen, cx, cy):
        """Hidden symbols show only with a strong lantern near the matching door."""
        strong = self.light.strong() and self.g.state.energy > 0
        for rune in self.g.room.runes:
            door = RUNE_DOOR[rune["id"]]
            if not (strong and self.g.near_door(door)):
                continue
            self._draw_fit(screen, rune["file"], rune["rect"], cx, cy)
            rx, ry, rw, rh = rune["rect"]
            draw_glow(screen, self.images, (rx - cx, ry - cy, rw, rh), alpha=60)
        if self.g.flag("rune_crystal_seen") and strong and self.g.near_door("door2"):

            door = next(t for t in self.g.room.triggers if t["id"] == "door2")
            x, y, w, h = door["rect"]
            draw_glow(screen, self.images, (x - cx, y - cy, w, h), alpha=28)

    def _draw_sign(self, screen, cx, cy):
        """Wooden guidance sign: arrow + rope / planks / hook slots (shown after discovery)."""
        if self.g.room.key != "hub" or not self.g.flag("bridge_inspected"):
            return
        sx, sy = SIGN_CENTER_WORLD
        w, h = SIGN_SIZE
        sign = self.images.load("objects/bridge_return_arrow.png", (w, h))
        screen.blit(sign, (int(sx - w / 2 - cx), int(sy - h / 2 - cy)))
        have = {"rope": self.g.flag("rope"), "planks": self.g.flag("planks"), "hook": self.g.hook_taken}
        icons = {"rope": "objects/rope.png", "planks": "objects/planks.png", "hook": "objects/hook.png"}
        for i, name in enumerate(("rope", "planks", "hook")):
            x = int(sx + w / 2 + 6 - cx)
            y = int(sy - h / 2 + 4 + i * 40 - cy)
            slot, pos = self.images.fit("hud/slot.png", (x, y, 34, 34))
            screen.blit(slot, pos)
            icon, ipos = self.images.fit(icons[name], (x + 6, y + 6, 22, 22))
            if not have[name]:
                icon = icon.copy()
                icon.set_alpha(70)
            screen.blit(icon, ipos)
            if have[name]:
                pygame.draw.circle(screen, C.GOLD, (x + 30, y + 6), 3)

    def _draw_key(self, screen, cx, cy):
        """Golden Key: 100 px tall, gentle float, soft glow."""
        if not self.g.flag("memory_solved") or self.g.flag("key_collected"):
            return
        kx, ky = self.vp["hub"]["key_center_world"]
        h = self.vp["hub"]["key_visual_height"]
        bob = math.sin(self.anim_t * 2.4) * 4.0
        glow_a = int(255 * (0.30 + 0.06 * math.sin(self.anim_t * 2.0)))
        glow = self.images.load("objects/glow.png", (170, 170)).copy()
        glow.set_alpha(max(0, min(255, glow_a)))
        screen.blit(glow, (int(kx - 85 - cx), int(ky - 85 + bob - cy)))
        kw = round(141 * h / 256)
        key = self.images.load("objects/key_gold.png", (kw, h))
        screen.blit(key, (int(kx - kw / 2 - cx), int(ky - h / 2 + bob - cy)))

    def _draw_thorn(self, screen, th: Thorn, cx, cy):
        vis = th.floor_y - th.top_y()
        if vis <= 0.5:
            return
        img = self.images.load("objects/thorn.png", (th.w, th.h))
        vis = min(th.h, vis)
        src = pygame.Rect(0, th.h - int(round(vis)), th.w, int(round(vis)))
        screen.blit(img.subsurface(src), (int(th.x - cx), int(th.floor_y - round(vis) - cy)))

    def _draw_rope(self, screen, lift: Lift, cx, cy):
        rh = self.images.load("objects/lift_rope.png").get_height()
        scale_w = 19
        rope = self.images.load("objects/lift_rope.png", (scale_w, rh))
        top_y = 100.0
        for ax, ay in lift.rope_anchors:
            ax_x = ax - cx
            length = max(1, int(lift.top - top_y + 6))
            y = int(top_y - cy)
            while length > 0:
                piece = min(length, rh)
                screen.blit(rope.subsurface(pygame.Rect(0, 0, scale_w, piece)), (int(ax_x) - scale_w // 2, y))
                y += piece
                length -= piece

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
            if p.facing < 0:
                nimg = pygame.transform.flip(nimg, True, False)
            nx = self.nir_x - cx - 256 * C.NIR_SCALE
            ny = self.nir_y - cy - 470 * C.NIR_SCALE
            screen.blit(nimg, (int(round(nx)), int(round(ny))))

    # Prompts
    def _draw_prompt(self, screen, cx, cy):
        info = self.g.prompt_info()
        if info is None and self.g.room.key == "hollow" and self.hollow_hint > 0 and not self.lit_in_hollow:
            info = ("L", "Lantern")
        if info is None or self.g.modal or self.g.puzzle_open:
            return
        key, label = info
        ox, oy = self._lumina_origin(cx, cy)
        p = self.g.player
        draw_prompt(screen, self.fonts, key, label, int(p.x - cx), int(oy - 70), (16, 92, VIEW_W - 32, VIEW_H - 150))

    def _objective(self):
        g = self.g
        if g.level_complete:
            return "Level complete"
        if not g.flag("bridge_inspected"):
            return "Explore the riverbank"
        if not g.flag("bridge_repaired"):
            missing = []
            if not g.flag("rope"):
                missing.append("Rope")
            if not g.flag("planks"):
                missing.append("Planks")
            if not g.hook_taken:
                missing.append("Hook")
            if missing:
                return "Find: " + ", ".join(missing)
            return "Restore the crossing"
        if not g.flag("memory_solved"):
            return "Solve the Memory Gate"
        return "Take the Golden Key"

    # Nir panel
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
        text(layer, self.fonts, "Nir", (tx - px, ty - py - 4), size=20, color=(120, 74, 28),
             anchor="topleft", shadow=False)
        lines = wrap(self.fonts, self.guidance.current, tw, size=23)
        for i, ln in enumerate(lines[:2]):
            text(layer, self.fonts, ln, (tx - px, ty - py + 18 + i * 27), size=23, color=(44, 28, 18),
                 anchor="topleft", shadow=False)
        layer.set_alpha(int(255 * a))
        screen.blit(layer, (px, py))

    # Modals
    def _draw_chest_modal(self, screen):
        veil = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
        veil.fill((6, 3, 16, 200))
        screen.blit(veil, (0, 0))
        text(screen, self.fonts, "Two chests sit behind the crystal door", (VIEW_W // 2, 120), size=34,
             color=C.GOLD, style="bold", anchor="midtop")
        text(screen, self.fonts, "Only one holds the Locking Hook. Use the lantern to see which.",
             (VIEW_W // 2, 170), size=22, anchor="midtop")
        for i, box in CHEST_BOXES.items():
            x, y, w, h = box
            if self.g.chest_glowing(i):
                draw_glow(screen, self.images, (x, y, w, h), alpha=110)
                mark, mpos = self.images.fit("puzzle/card_crystal.png", (x + w // 2 - 36, y + 10, 72, 60))
                screen.blit(mark, mpos)
            if (self.g.hook_taken or self.g.chest_opened) and i == 1:
                img, pos = self.images.fit("objects/chest_open.png", box)
            else:
                img, pos = self.images.fit("objects/chest_closed.png", box)
            screen.blit(img, pos)
            if i == 1 and self.g.chest_opened and not self.g.hook_taken:

                bob = round(3 * math.sin(pygame.time.get_ticks() / 450.0))
                hook, hpos = self.images.fit("objects/hook.png", (832, 262 + bob, 106, 118))
                screen.blit(hook, hpos)
        hint = ("Click the open chest or press E to take the Locking Hook"
                if self.g.chest_opened else "Click a chest   (Esc to close)")
        text(screen, self.fonts, hint, (VIEW_W // 2, 600), size=22, anchor="midtop")
        cx0, cy0, cw, ch = CHEST_CLOSE
        text(screen, self.fonts, "X", (cx0 + cw // 2, cy0 + ch // 2), size=36, color=C.GOLD)

    def _draw_puzzle(self, screen):
        if self.puzzle is None:
            return
        pz = self.vp["puzzle"]
        veil = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
        veil.fill((4, 2, 12, 150))
        screen.blit(veil, (0, 0))
        screen.blit(self.images.load(pz["template"]), (0, 0))   # cleared template (no baked values)
        p = self.puzzle
        for i, box in enumerate(pz["card_rects"]):
            c = p.cards[i]
            if p.face_visible(i):
                surf = self.images.load(PUZZLE_FACES[c.face], tuple(box[2:]))
            else:
                surf = self.images.load(pz["back"], tuple(box[2:]))
            if c.state == "matched":
                surf = surf.copy()
                surf.set_alpha(225)
            screen.blit(surf, (box[0], box[1]))
        tx, ty = pz["timer_center"]
        text(screen, self.fonts, p.time_text(), (tx, ty), size=30, color=C.GOLD)
        px, py = pz["pairs_center"]
        text(screen, self.fonts, "%d/4" % p.pairs_found, (px + 20, py), size=28, color=C.CREAM)
        hx, hy, hw, hh = pz["hint_hitbox"]
        text(screen, self.fonts, "%d left" % p.hints_left, (hx + hw // 2, hy + hh + 14), size=18,
             color=C.CREAM, anchor="midtop")
        if p.state == TIMEOUT:
            text(screen, self.fonts, "Time is up - you lost a heart", (VIEW_W // 2, 582), size=24, color=C.GOLD)
        if p.state == "preview":
            text(screen, self.fonts, "Remember the cards!", (VIEW_W // 2, 582), size=24, color=C.GOLD)


def _inside(pos, box):
    x, y, w, h = box
    return x <= pos[0] < x + w and y <= pos[1] < y + h

