"""Buttons, sliders and text."""
from dataclasses import dataclass
from typing import Optional, Tuple

import pygame

from .assets import Fonts, Images
from . import config as C

Box = Tuple[int, int, int, int]


@dataclass
class Button:
    name: str
    box: Box
    enabled: bool = True
    hover: bool = False

    def contains(self, pos) -> bool:
        x, y, w, h = self.box
        return x <= pos[0] < x + w and y <= pos[1] < y + h


class Hitboxes:
    """Holds the buttons of one screen and answers hover / click questions."""

    def __init__(self, buttons):
        self.buttons = {b.name: b for b in buttons}

    def update_hover(self, pos):
        for b in self.buttons.values():
            b.hover = b.enabled and b.contains(pos)

    def at(self, pos) -> Optional[str]:
        for b in self.buttons.values():
            if b.enabled and b.contains(pos):
                return b.name
        return None

    def set_enabled(self, name: str, value: bool):
        self.buttons[name].enabled = value


def draw_glow(screen, images: Images, box: Box, alpha: int = 70):
    """Subtle hover highlight drawn over existing art."""
    x, y, w, h = box
    glow = images.load("objects/glow.png")
    gw, gh = glow.get_size()
    scale = max(w / gw, h / gh) * 1.25
    size = (int(gw * scale), int(gh * scale))
    g = pygame.transform.smoothscale(glow, size).copy()
    g.set_alpha(alpha)
    screen.blit(g, (x + w // 2 - size[0] // 2, y + h // 2 - size[1] // 2))


def text(screen, fonts: Fonts, msg: str, pos, size=26, color=C.CREAM, style="semibold",
         anchor="center", shadow=True):
    font = fonts.get(size, style)
    surf = font.render(msg, True, color)
    rect = surf.get_rect()
    setattr(rect, anchor, pos)
    if shadow:
        sh = font.render(msg, True, (12, 6, 24))
        screen.blit(sh, rect.move(2, 2))
    screen.blit(surf, rect)
    return rect


def wrap(fonts: Fonts, msg: str, width: int, size=24, style="semibold"):
    font = fonts.get(size, style)
    words, lines, cur = msg.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if font.size(trial)[0] <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


class Slider:
    """Horizontal slider driven by mouse press / drag over its track."""

    def __init__(self, track: Box, value: float):
        self.track = track
        self.value = max(0.0, min(1.0, value))
        self.dragging = False

    def _set_from_x(self, x):
        tx, ty, tw, th = self.track
        self.value = max(0.0, min(1.0, (x - tx) / tw))

    def hit(self, pos) -> bool:
        tx, ty, tw, th = self.track
        return tx - 14 <= pos[0] <= tx + tw + 14 and ty - 18 <= pos[1] <= ty + th + 18

    def mouse_down(self, pos) -> bool:
        if self.hit(pos):
            self.dragging = True
            self._set_from_x(pos[0])
            return True
        return False

    def mouse_move(self, pos):
        if self.dragging:
            self._set_from_x(pos[0])

    def mouse_up(self):
        self.dragging = False

    def knob_x(self) -> int:
        tx, ty, tw, th = self.track
        return int(tx + tw * self.value)

    def draw(self, screen, images: Images, fonts: Fonts, pct_pos):
        tx, ty, tw, th = self.track

        pygame.draw.line(screen, (60, 44, 96), (tx, ty), (tx + tw, ty), 3)
        pygame.draw.line(screen, C.GOLD, (tx, ty), (self.knob_x(), ty), 3)
        knob = images.load("ui/slider_knob.png", (34, 34))
        screen.blit(knob, (self.knob_x() - 17, ty - 17))
        text(screen, fonts, "%d%%" % round(self.value * 100), pct_pos, size=26, color=C.CREAM, anchor="midleft")


def draw_prompt(screen, fonts, key: str, label: str, center_x: int, top_y: int, clamp_rect):
    """Readable action prompt: a large key cap plus a short label (used by both levels)."""
    import pygame as _pg
    font = fonts.get(28, "semibold")
    tw = font.size(label)[0]
    cap = 44
    width = 12 + cap + 12 + tw + 18
    height = 52
    x = int(center_x - width / 2)
    x = max(clamp_rect[0], min(clamp_rect[0] + clamp_rect[2] - width, x))
    y = max(clamp_rect[1], min(clamp_rect[1] + clamp_rect[3] - height, top_y))
    box = _pg.Surface((width, height), _pg.SRCALPHA)
    _pg.draw.rect(box, (14, 10, 30, 225), box.get_rect(), border_radius=14)
    _pg.draw.rect(box, (*C.GOLD, 255), box.get_rect(), 2, border_radius=14)
    screen.blit(box, (x, y))
    cap_rect = _pg.Rect(x + 10, y + (height - cap) // 2, cap, cap)
    _pg.draw.rect(screen, (46, 36, 74), cap_rect, border_radius=10)
    _pg.draw.rect(screen, C.GOLD, cap_rect, 2, border_radius=10)
    text(screen, fonts, key, cap_rect.center, size=28, color=C.GOLD, anchor="center", shadow=False)
    text(screen, fonts, label, (x + 12 + cap + 12, y + height // 2), size=28, color=C.CREAM,
         anchor="midleft", shadow=False)
