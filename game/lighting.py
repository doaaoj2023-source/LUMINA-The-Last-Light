"""Dynamic lantern illumination."""
from typing import Dict, Optional, Tuple

import pygame

from . import config as C
from .assets import Images

VIEW = (C.LOGICAL_W, C.LOGICAL_H)


class LanternLight:
    def __init__(self, images: Images):
        self.images = images
        self.k = 0.0
        self.target = 0.0
        self._dark: Dict[str, pygame.Surface] = {}
        self._removal: Dict[int, pygame.Surface] = {}
        self._tint: Optional[pygame.Surface] = None
        self._glow: Optional[pygame.Surface] = None
        self._view = pygame.Surface(VIEW, pygame.SRCALPHA)
        self._diam = int(C.LANTERN_RADIUS * 2)

    # State
    def set_target(self, lantern_on: bool, energy: float):
        self.target = 1.0 if (lantern_on and energy > 0) else 0.0

    def update(self, dt: float):
        if self.k < self.target:
            self.k = min(self.target, self.k + dt / C.LANTERN_UP_TIME)
        elif self.k > self.target:
            self.k = max(self.target, self.k - dt / C.LANTERN_DOWN_TIME)

    @property
    def active(self) -> bool:
        return self.k > 0.02

    def strong(self) -> bool:
        """Illumination is strong enough to reveal hidden symbols."""
        return self.k >= 0.5

    # Caches
    def _darkness(self, room_key: str) -> pygame.Surface:
        if room_key not in self._dark:
            self._dark[room_key] = self.images.load("lighting/%s_darkness.png" % room_key)
        return self._dark[room_key]

    def _level(self) -> int:
        return int(round(self.k * C.LANTERN_LEVELS))

    def _removal_mask(self, level: int) -> pygame.Surface:
        if level not in self._removal:
            src = self.images.load("lighting/lantern_removal_k%d.png" % level)
            self._removal[level] = pygame.transform.smoothscale(src, (self._diam, self._diam))
        return self._removal[level]

    def _tint_surface(self) -> pygame.Surface:
        if self._tint is None:
            src = self.images.load("lighting/lantern_tint.png")
            self._tint = pygame.transform.smoothscale(src, (self._diam, self._diam))
        return self._tint

    def _glow_surface(self) -> pygame.Surface:
        if self._glow is None:
            src = self.images.load("objects/glow.png")
            self._glow = pygame.transform.smoothscale(src, (84, 84))
        return self._glow

    # Drawing
    def draw_darkness(self, screen: pygame.Surface, room_key: str, cam: Tuple[int, int],
                      lantern_view: Optional[Tuple[float, float]]):
        """Ambient darkness for the viewport, minus the lantern's local removal."""
        dark = self._darkness(room_key)
        self._view.fill((0, 0, 0, 0))
        self._view.blit(dark, (0, 0), area=pygame.Rect(cam[0], cam[1], VIEW[0], VIEW[1]))
        level = self._level()
        if level > 0 and lantern_view is not None:
            lx, ly = lantern_view
            mask = self._removal_mask(level)
            self._view.blit(mask, (int(round(lx - C.LANTERN_RADIUS)), int(round(ly - C.LANTERN_RADIUS))),
                            special_flags=pygame.BLEND_RGBA_MULT)
        screen.blit(self._view, (0, 0))

    def draw_tint(self, screen: pygame.Surface, lantern_view: Optional[Tuple[float, float]]):
        if self.k <= 0.01 or lantern_view is None:
            return
        tint = self._tint_surface()
        tint.set_alpha(int(255 * self.k))
        lx, ly = lantern_view
        screen.blit(tint, (int(round(lx - C.LANTERN_RADIUS)), int(round(ly - C.LANTERN_RADIUS))))

    def draw_source(self, screen: pygame.Surface, lantern_view: Optional[Tuple[float, float]]):
        if self.k <= 0.01 or lantern_view is None:
            return
        glow = self._glow_surface().copy()
        glow.set_alpha(int(255 * C.LANTERN_SOURCE_ALPHA * self.k))
        lx, ly = lantern_view
        screen.blit(glow, (int(round(lx - 42)), int(round(ly - 42))))
