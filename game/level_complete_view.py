"""Level completion screen and reward animation."""
from __future__ import annotations

import math

LEVEL_IDS = ("level01", "level02", "level03")
TITLES = ("Broken Crossing", "The Flooded Station", "The Power Tower")
KEY_ART = ("objects/key_gold.png", "level02/objects/blue_key.png", "level03/objects/purple_key.png")


def point(x, y):
    return round(x * 1280 / 1672), round(y * 720 / 941)


def box(x, y, w, h):
    left, top = point(x, y)
    right, bottom = point(x + w, y + h)
    return left, top, right - left, bottom - top


COMPLETE_BOXES = {
    "replay": box(490, 805, 328, 72),
    "continue": box(849, 805, 330, 72),
}


def victory_data(level_id, progress):
    i = LEVEL_IDS.index(level_id)
    return TITLES[i], KEY_ART[i], f"{progress.key_count} / 3", (
        "Adventure Complete!" if i == 2 else "Next Level Unlocked!"
    )


def ease(value):
    value = max(0.0, min(1.0, value))
    return value * value * (3.0 - 2.0 * value)


class LevelCompleteView:
    REVEAL_START = 0.24
    REVEAL_END = 1.12
    COUNT_TIME = 1.20
    BUTTON_TIME = 1.48
    GOLD = (255, 218, 150)
    KEY_CENTER = point(835, 398)
    COUNTER_CENTER = point(976, 688)

    def __init__(self, images, fonts, boxes):
        self.images = images
        self.fonts = fonts
        self.boxes = boxes
        self.elapsed = 0.0
        self.before = 0
        self.after = 0
        self.first_win = False
        self._active = False
        self._key_sprites = {}

    def begin(self, count, first_win):
        self.elapsed = 0.0
        self.after = count
        self.first_win = first_win
        self.before = max(0, count - int(first_win))
        self._active = True
        for button in self.boxes.buttons.values():
            button.hover = False

    @property
    def ready(self):
        return not self._active or self.elapsed >= self.BUTTON_TIME

    @property
    def display_count(self):
        return self.before if self.elapsed < self.COUNT_TIME else self.after

    @property
    def music_duck(self):
        return 0.30 + 0.70 * ease((self.elapsed - 1.40) / 0.9)

    def update(self, dt):
        if not self._active:
            return []
        old = self.elapsed
        self.elapsed += max(0.0, dt)
        sounds = []
        if old < 0.12 <= self.elapsed:
            sounds.append("victory")
        if self.first_win and old < self.COUNT_TIME <= self.elapsed:
            sounds.append("insert_sparkle")
        return sounds

    def _sprite(self, rel):
        if rel not in self._key_sprites:
            image = self.images.load(rel)
            image = image.subsurface(image.get_bounding_rect()).copy()
            self._key_sprites[rel] = image
        return self._key_sprites[rel]

    def _glow(self, canvas, center, width, alpha):
        glow = self.images.load("objects/glow.png", (width, width)).copy()
        glow.set_alpha(int(max(0, min(255, alpha))))
        canvas.blit(glow, glow.get_rect(center=center))

    def _draw_reward(self, canvas, key):
        import pygame
        t = self.elapsed
        reveal = ease((t - self.REVEAL_START) / (self.REVEAL_END - self.REVEAL_START))
        cx, cy = self.KEY_CENTER
        if reveal <= 0:
            self._glow(canvas, (cx, cy + 88), 110, 55 * ease(t / self.REVEAL_START))
            return

        bob = 4 * math.sin(max(0, t - self.REVEAL_END) * 2.3) * reveal
        center = (cx, round(cy + (1 - reveal) * 70 + bob))
        pulse = math.sin(math.pi * reveal)
        self._glow(canvas, center, 160, (80 + 90 * pulse) * reveal)
        source = self._sprite(key)
        sw, sh = source.get_size()
        fit = min(132 / sw, 139 / sh)
        scale = fit * (0.35 + 0.65 * reveal + 0.08 * pulse)
        sprite = pygame.transform.smoothscale(source, (max(1, round(sw * scale)), max(1, round(sh * scale))))
        sprite.set_alpha(round(255 * reveal))
        canvas.blit(sprite, sprite.get_rect(center=center))

        # Small gold sparkles bloom from the reward and fade.
        burst = (t - 0.70) / 1.20
        if 0 < burst < 1:
            layer = pygame.Surface((240, 240), pygame.SRCALPHA)
            for i in range(18):
                angle = i * math.tau / 18 + 0.45 * burst
                radius = 28 + 65 * ease(burst) + (i % 3) * 7
                x = round(120 + math.cos(angle) * radius)
                y = round(120 + math.sin(angle) * radius)
                alpha = round(210 * math.sin(math.pi * burst))
                r = 1 + int(i % 4 == 0)
                pygame.draw.circle(layer, (255, 218, 139, alpha // 3), (x, y), r + 2)
                pygame.draw.circle(layer, (255, 243, 205, alpha), (x, y), r)
            canvas.blit(layer, (cx - 120, cy - 120))

    def draw(self, canvas, level_id, progress):
        import pygame
        from .ui import text

        images, fonts, boxes = self.images, self.fonts, self.boxes
        canvas.blit(images.load("ui/level_complete_sanctuary.png", (1280, 720)), (0, 0))
        x, y, w, h = box(735, -25, 200, 150)
        canvas.blit(images.load("ui/logo.png", (w, h)), (x, y))
        title, key, _, message = victory_data(level_id, progress)
        text(canvas, fonts, title, point(835, 226), size=32, color=self.GOLD, style="semibold")

        if self._active:
            self._draw_reward(canvas, key)
            count = self.display_count
            pulse = math.sin(math.pi * max(0, min(1, (self.elapsed - self.COUNT_TIME) / 0.50)))
            pulse *= int(self.first_win)
        else:
            sprite, pos = images.fit(key, box(749, 308, 172, 182))
            canvas.blit(sprite, pos)
            count, pulse = progress.key_count, 0

        if pulse > 0:
            self._glow(canvas, self.COUNTER_CENTER, 92, 115 * pulse)
        text(canvas, fonts, f"{count} / 3", self.COUNTER_CENTER,
             size=28 + round(6 * pulse), color=self.GOLD, style="bold")
        if not self._active or self.elapsed >= self.COUNT_TIME:
            text(canvas, fonts, message, point(835, 738), size=26, color=self.GOLD, style="semibold")
        if self.ready:
            for name, (x, y, w, h) in COMPLETE_BOXES.items():
                if boxes.buttons[name].hover:
                    pygame.draw.line(canvas, (255, 230, 166), (x + 30, y + h - 4), (x + w - 30, y + h - 4), 2)
