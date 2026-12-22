"""Player health, energy and objectives."""
import json
import os
from typing import Dict

import pygame

from . import config as C
from .assets import Fonts, Images
from .ui import text

_PATCH = None


def visual_patch() -> dict:
    global _PATCH
    if _PATCH is None:
        with open(os.path.join(C.DATA, "visual_patch.json"), encoding="utf-8") as f:
            _PATCH = json.load(f)
    return _PATCH


ENERGY_NATIVE_W = 423          # hud/energy_empty.png and energy_fill_aligned.png
ENERGY_CLIP_NATIVE = (78, 387)
ENERGY_RECT = (112, 54, 210, 56)
KEY_FRAME_RECT = (1040, 10, 170, 66)
COMPONENT_ICONS = {"rope": "objects/rope.png", "planks": "objects/planks.png", "hook": "objects/hook.png"}


class HUD:
    def __init__(self, images: Images, fonts: Fonts):
        self.images = images
        self.fonts = fonts
        hp = visual_patch()["hud"]
        self.portrait_rect = tuple(hp["lumina_portrait_rect"])
        self.heart_rects = [tuple(r) for r in hp["heart_rects"]]
        self.energy_rect = ENERGY_RECT
        self.key_rect = tuple(hp["key_counter_rect"])
        self.inv_rects = [tuple(r) for r in hp["inventory_rects"]]
        self.objective_rect = tuple(hp["objective_rect"])
        self.pause_rect = tuple(hp["pause_rect"])

    # Pieces
    def _portrait(self, screen):
        x, y, w, h = self.portrait_rect
        surf, pos = self.images.fit("hud/lumina_portrait.png", (x, y, w, h))
        screen.blit(surf, pos)

    def _hearts(self, screen, health: int, max_hearts: int):
        for i, rect in enumerate(self.heart_rects[:max_hearts]):
            name = "hud/heart_full.png" if i < health else "hud/heart_empty.png"
            surf, pos = self.images.fit(name, rect)
            screen.blit(surf, pos)

    def _energy(self, screen, energy: float):
        ex, ey, ew, eh = self.energy_rect
        empty, pos = self.images.fit("hud/energy_empty.png", (ex, ey, ew, eh))
        screen.blit(empty, pos)

        size = empty.get_size()
        fill = self.images.load("hud/energy_fill_aligned.png", size)
        fw, fh = size
        k = fw / ENERGY_NATIVE_W
        x0 = round(ENERGY_CLIP_NATIVE[0] * k)
        x1 = round(ENERGY_CLIP_NATIVE[1] * k)
        frac = max(0.0, min(1.0, energy / C.ENERGY_MAX))
        clip_w = int(round((x1 - x0) * frac))
        if clip_w > 0:
            screen.blit(fill.subsurface(pygame.Rect(x0, 0, clip_w, fh)), (pos[0] + x0, pos[1]))
        pct = "%d%%" % round(frac * 100)
        text(screen, self.fonts, pct, (ex + ew + 10, ey + eh // 2), size=24, color=C.CREAM, anchor="midleft")

    def _key_counter(self, screen, keys: int, total: int):
        """Permanent Generator Keys: framed three-slot counter, shared by every level."""
        x, y, w, h = KEY_FRAME_RECT
        frame, fpos = self.images.fit("level02/v2/ui/key_counter_frame.png", (x, y, w, h))
        screen.blit(frame, fpos)
        slots = (("key_gold_collected", "key_gold_locked"),
                 ("key_blue_collected", "key_blue_locked"),
                 ("key_purple_collected", "key_third_locked"))   # purple key: actual icon in slot 3
        for i in range(min(3, total)):
            got, locked = slots[i]
            name = got if (got and i < keys) else locked
            img, ipos = self.images.fit("level02/v2/ui/%s.png" % name, (x + 14 + i * 50, y + 12, 42, 42))
            if not (got and i < keys):
                img = img.copy()
                img.set_alpha(120)                       # restrained silhouette until collected
            screen.blit(img, ipos)
        text(screen, self.fonts, "%d/%d" % (keys, total), (x + w // 2, y + h + 12), size=22,
             color=C.GOLD, anchor="center")

    def _inventory(self, screen, have: Dict[str, bool]):
        for (name, rect) in zip(("rope", "planks", "hook"), self.inv_rects):
            x, y, w, h = rect
            slot, pos = self.images.fit("hud/slot.png", rect)
            screen.blit(slot, pos)
            icon, ipos = self.images.fit(COMPONENT_ICONS[name], (x + 9, y + 8, w - 18, h - 16))
            if have.get(name):
                screen.blit(icon, ipos)
                pygame.draw.circle(screen, C.GOLD, (x + w - 8, y + 8), 4)     # completion dot
            else:
                dim = icon.copy()
                dim.set_alpha(125)                                          # muted when missing
                screen.blit(dim, ipos)

    def _objective(self, screen, msg: str):
        x, y, w, h = self.objective_rect
        if not msg:
            return

        panel = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(panel, (14, 10, 30, 215), panel.get_rect(), border_radius=h // 2)
        pygame.draw.rect(panel, (*C.GOLD, 255), panel.get_rect(), 2, border_radius=h // 2)
        screen.blit(panel, (x, y))
        text(screen, self.fonts, msg, (x + w // 2, y + h // 2), size=22, color=C.CREAM, shadow=False)

    def _pause(self, screen):
        x, y, w, h = self.pause_rect
        surf, pos = self.images.fit("hud/button.png", (x, y, w, h))
        screen.blit(surf, pos)
        bar_w = 4
        cx, cy = x + w // 2, y + h // 2
        pygame.draw.rect(screen, C.GOLD, (cx - 6, cy - 7, bar_w, 14))
        pygame.draw.rect(screen, C.GOLD, (cx + 2, cy - 7, bar_w, 14))

    # Whole hud
    def draw(self, screen, health: int, max_hearts: int, energy: float, keys: int, keys_total: int,
             have: Dict[str, bool], objective: str):
        self._portrait(screen)
        self._hearts(screen, health, max_hearts)
        self._energy(screen, energy)
        self._key_counter(screen, keys, keys_total)
        self._inventory(screen, have)
        self._objective(screen, objective)
        self._pause(screen)
