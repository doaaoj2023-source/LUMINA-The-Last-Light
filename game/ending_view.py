"""Final cinematic and return button."""
import math
import os
import random

import pygame

from . import ending_logic as E
from .assets import Images, path as asset_path

W, H = 1280, 720
MUSIC_REL = "audio/music/ending_light_magic_full.mp3"   # the complete original recording
MUSIC_START = 15.0
CLICK_REL = "audio/sfx/click.wav"
END_DIR = "level03/ending/"
BUTTON_REL = END_DIR + "return_to_main_menu_button.png.png"

BUTTON_W = 380.0
BUTTON_CENTRE = (935.0, 550.0)
HOVER_SCALE = 1.05                    # 104-106 % as specified
HOVER_SPEED = 6.0                     # 1/s, ease toward the hover scale
HOVER_BRIGHT = 14
PRESS_TIME = 0.14
PRESS_DIP = 0.05                      # subtle press-down
FLASH_UP = 0.7                        # s: overlay rises to full warm-white
FLASH_DOWN = 0.8                      # s: overlay clears onto the first city image
FLASH_COLOUR = (255, 244, 222)


IDLE_FILES = ("ending_05.png", "ending_06.png")
IDLE_START = 15.5
IDLE_HOLD = 0.4
IDLE_BLEND = 0.22                     # s of local blending at each pose change
IDLE_SEQ = (3, 4, 5)                  # frame indices: 04, 05, 06, then back to 04
HAIR_TAIL_RECT = (115, 230, 544, 444)

SPARKLE_COUNT = 60
SPARKLE_DEPTH_SPEED = (0.6, 0.85, 1.0)   # far, middle, near: drift speed multiplier
SPARKLE_DEPTH_ALPHA = (0.55, 0.8, 1.0)                 # far, middle, near: opacity multiplier
SPARKLE_COLOURS = ((255, 206, 112), (255, 236, 190), (255, 248, 232))   # gold, champagne, warm white
SPARKLE_ON = 10.5
SPARKLE_FADE_IN = 2.5
SPARKLE_FADE_OUT = 0.6


def _smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def _sparkle_textures():
    """Pre-rendered once: a soft halo about 5 px in radius and a 2 px bright core, per colour."""
    halo_base = pygame.Surface((11, 11), pygame.SRCALPHA)
    for r, alpha in ((5, 36), (4, 64), (3, 104), (2, 150), (1, 220)):
        pygame.draw.circle(halo_base, (255, 255, 255, alpha), (5, 5), r)
    core_base = pygame.Surface((2, 2), pygame.SRCALPHA)
    core_base.fill((255, 255, 255, 255))
    out = []
    for col in SPARKLE_COLOURS:
        halo = halo_base.copy()
        halo.fill((col[0], col[1], col[2], 255), special_flags=pygame.BLEND_RGB_MULT)
        core = core_base.copy()
        core.fill((col[0], col[1], col[2], 255), special_flags=pygame.BLEND_RGB_MULT)
        out.append((halo, core))
    return out


def _make_sparkles(count, seed):
    """Independent position, depth, drift speed (px/s), sway, colour and lifetime (s) for each sparkle."""
    rng = random.Random(seed)
    out = []
    for i in range(count):
        depth = i % 3
        out.append({"x": rng.uniform(10, W - 10), "y": rng.uniform(10, H - 10),
                    "life": rng.uniform(3.0, 6.0), "off": rng.uniform(0.0, 6.0),
                    "speed": rng.uniform(12.0, 28.0) * SPARKLE_DEPTH_SPEED[depth],
                    "sway": rng.uniform(3.0, 9.0), "wf": rng.uniform(0.3, 0.7),
                    "p": rng.uniform(0.0, math.tau), "col": i % len(SPARKLE_COLOURS),
                    "alpha": SPARKLE_DEPTH_ALPHA[depth]})
    return out


def _scaled(surf, width):
    h = max(1, int(round(surf.get_height() * width / surf.get_width())))
    return pygame.transform.smoothscale(surf, (max(1, int(round(width))), h))


class EndingScene:
    def __init__(self, images: Images, on_return, from_frame=None):
        self.images = images
        self.on_return = on_return
        self.timeline = E.EndingTimeline()
        self.frames = [
            pygame.transform.smoothscale(images.load(END_DIR + name).convert(), (W, H))
            for name in E.IMAGES
        ]
        self.from_frame = from_frame.copy() if from_frame is not None else None

        self.frames += [pygame.transform.smoothscale(images.load(END_DIR + n).convert(), (W, H))
                        for n in IDLE_FILES]
        self.idle_parts = {i: self.frames[i].subsurface(HAIR_TAIL_RECT).copy() for i in (3, 4, 5)}
        self._sparkle_tex = _sparkle_textures()
        self.sparkles = _make_sparkles(SPARKLE_COUNT, 7)
        button = images.load(BUTTON_REL).convert_alpha()
        button = button.subsurface(button.get_bounding_rect()).copy()
        self.button = _scaled(button, BUTTON_W)
        self.button_rect = self.button.get_rect(center=BUTTON_CENTRE)
        self.flash = pygame.Surface((W, H))
        self.flash.fill(FLASH_COLOUR)
        self.transition_t = 0.0
        self.hovered = False
        self.hover_t = 0.0                           # 0..1 eased hover amount
        self.leaving = False
        self.leave_t = 0.0
        self.press_t = None
        self.music_on = False
        self.click = None
        self._start_music()
        self._load_click()

    # Music
    def _start_music(self):
        try:
            full = asset_path(MUSIC_REL)
            if os.path.exists(full):
                pygame.mixer.music.load(full)
                pygame.mixer.music.play(0, MUSIC_START)
                self.music_on = True
        except (pygame.error, OSError):
            self.music_on = False

    def _music_tick(self):
        """Every frame: when the recording reaches its natural end, play it again from 00:00."""
        if not self.music_on:
            return
        try:
            if not pygame.mixer.music.get_busy():
                pygame.mixer.music.play(0, 0.0)
        except pygame.error:
            self.music_on = False

    def _load_click(self):
        try:
            full = asset_path(CLICK_REL)
            if os.path.exists(full):
                self.click = pygame.mixer.Sound(full)
        except (pygame.error, OSError):
            self.click = None

    def _play_click(self):
        if self.click is not None:
            try:
                self.click.play()
            except pygame.error:
                pass

    def _stop_music(self):
        """Return to the menu: fade the cinematic music out and release the music channel."""
        if self.music_on:
            try:
                pygame.mixer.music.fadeout(600)
            except pygame.error:
                pass
        self.music_on = False

    # Frames
    def update(self, dt: float):
        if self.leaving:
            self.leave_t += dt
            if self.leave_t >= 1.0:
                self._stop_music()
                self.on_return()
            return
        self.timeline.update(dt)
        self.transition_t += dt
        self._music_tick()
        target = 1.0 if self.hovered and self.press_t is None else 0.0
        step = HOVER_SPEED * dt
        self.hover_t += max(-step, min(step, target - self.hover_t))
        if self.press_t is not None:
            self.press_t += dt
            if self.press_t >= PRESS_TIME:
                self.leaving = True
                self.leave_t = 0.0

    def _press_button(self):
        if self.press_t is None:
            self.press_t = 0.0
            self._play_click()

    def handle_event(self, event, to_canvas):
        if self.leaving or self.press_t is not None:
            return
        if event.type == pygame.MOUSEMOTION:
            pos = to_canvas(event.pos)
            self.hovered = self.button_rect.collidepoint(pos) and self.timeline.button_alpha() > 0.5
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = to_canvas(event.pos)
            if self.timeline.button_alpha() >= 1.0 and self.button_rect.collidepoint(pos):
                self._press_button()
        elif event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_SPACE):
                if self.timeline.button_alpha() >= 1.0:
                    self._press_button()

    def _draw_transition(self, screen):
        """One controlled white-gold fade: room -> warm white (full) -> first city image."""
        t = self.transition_t
        if self.from_frame is not None and t < FLASH_UP:
            screen.blit(self.from_frame, (0, 0))
            self.flash.set_alpha(int(255 * _smoothstep(t / FLASH_UP)))
            screen.blit(self.flash, (0, 0))
        elif self.from_frame is not None and t < FLASH_UP + FLASH_DOWN:
            k = 1.0 - _smoothstep((t - FLASH_UP) / FLASH_DOWN)
            self.flash.set_alpha(int(255 * k))
            screen.blit(self.frames[0], (0, 0))
            screen.blit(self.flash, (0, 0))

    def _draw_idle(self, screen):
        """ending_04 stays put; only the hair and tail region moves through 05 and 06 and back."""
        t = self.timeline.t - IDLE_START
        step = int(t // IDLE_HOLD)
        phase = t - step * IDLE_HOLD
        cur = IDLE_SEQ[step % len(IDLE_SEQ)]
        prev = IDLE_SEQ[(step - 1) % len(IDLE_SEQ)]
        x, y, _w, _h = HAIR_TAIL_RECT
        screen.blit(self.frames[IDLE_SEQ[0]], (0, 0))
        if step > 0 and phase < IDLE_BLEND:
            screen.blit(self.idle_parts[prev], (x, y))
            part = self.idle_parts[cur]
            part.set_alpha(int(255 * _smoothstep(phase / IDLE_BLEND)))
            screen.blit(part, (x, y))
            part.set_alpha(None)
        else:
            screen.blit(self.idle_parts[cur], (x, y))

    def _draw_sparkles(self, screen):
        t = self.timeline.t
        if t < SPARKLE_ON:
            return
        on = _smoothstep((t - SPARKLE_ON) / SPARKLE_FADE_IN)
        if self.leaving:
            on *= max(0.0, 1.0 - self.leave_t / SPARKLE_FADE_OUT)
        if on <= 0.0:
            return
        for sp in self.sparkles:
            sec = (t - SPARKLE_ON + sp["off"]) % sp["life"]     # elapsed seconds of this sparkle's life
            age = sec / sp["life"]
            env = min(1.0, age / 0.25, (1.0 - age) / 0.25)      # smooth fade-in and fade-out
            a = on * env * sp["alpha"]
            if a <= 0.0:
                continue
            x = sp["x"] + sp["sway"] * math.sin(sp["wf"] * t + sp["p"])
            y = sp["y"] - sp["speed"] * sec                      # px/s upward drift, real seconds
            if y < -12 or y > H + 12:
                continue
            halo, core = self._sparkle_tex[sp["col"]]
            halo.set_alpha(int(255 * a))
            screen.blit(halo, (int(x) - 5, int(y) - 5))
            core.set_alpha(int(255 * a))
            screen.blit(core, (int(x) - 1, int(y) - 1))

    def draw(self, screen: pygame.Surface):
        in_transition = self.from_frame is not None and self.transition_t < FLASH_UP + FLASH_DOWN
        if in_transition and self.timeline.t < 0.01 and self.transition_t < FLASH_UP:
            self._draw_transition(screen)
            return
        a, b, mix = self.timeline.image_mix()
        if not in_transition and self.timeline.t >= IDLE_START:
            self._draw_idle(screen)
        else:
            screen.blit(self.frames[a], (0, 0))
            if mix > 0.0 and b != a:
                self.frames[b].set_alpha(int(255 * mix))
                screen.blit(self.frames[b], (0, 0))
                self.frames[b].set_alpha(None)
        if in_transition:
            self._draw_transition(screen)
        self._draw_sparkles(screen)
        btn_a = self.timeline.button_alpha()
        if btn_a > 0.0:
            scale = 1.0 + (HOVER_SCALE - 1.0) * _smoothstep(self.hover_t)
            if self.press_t is not None:
                scale *= 1.0 - PRESS_DIP * math.sin(math.pi * min(1.0, self.press_t / PRESS_TIME))
            img = self.button
            if abs(scale - 1.0) > 1e-3:
                img = pygame.transform.smoothscale(
                    img, (max(1, int(img.get_width() * scale)), max(1, int(img.get_height() * scale))))
            rect = img.get_rect(center=self.button_rect.center)
            img = img.copy()
            if self.hover_t > 0.0:                    # subtle brightness change, no highlight rectangle
                img.fill((HOVER_BRIGHT, HOVER_BRIGHT, HOVER_BRIGHT, 0),
                         special_flags=pygame.BLEND_RGBA_ADD if hasattr(pygame, "BLEND_RGBA_ADD") else 0)
            img.set_alpha(int(255 * btn_a))
            screen.blit(img, rect.topleft)
        if self.leaving:
            fade = pygame.Surface((W, H))
            fade.fill((0, 0, 0))
            fade.set_alpha(int(255 * min(1.0, self.leave_t)))
            screen.blit(fade, (0, 0))
