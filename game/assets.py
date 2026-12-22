"""Cached images, fonts and sounds."""
import json
import os
from typing import Dict, Optional, Tuple

import pygame

from . import config as C


def path(*parts: str) -> str:
    return os.path.join(C.ASSETS, *parts)


class Images:
    def __init__(self):
        self._cache: Dict[Tuple[str, Optional[Tuple[int, int]]], pygame.Surface] = {}

    @staticmethod
    def resolve(rel: str) -> str:
        if rel.startswith("assets/characters/"):
            return rel[len("assets/"):]
        if rel.startswith("assets/"):
            return "objects/" + rel[len("assets/"):]
        return rel

    def load(self, rel: str, size: Optional[Tuple[int, int]] = None) -> pygame.Surface:
        rel = self.resolve(rel)
        key = (rel, size)
        if key not in self._cache:
            surf = pygame.image.load(path(rel)).convert_alpha()
            if size is not None:
                surf = pygame.transform.smoothscale(surf, size)
            self._cache[key] = surf
        return self._cache[key]

    def fit(self, rel: str, box: Tuple[int, int, int, int]) -> Tuple[pygame.Surface, Tuple[int, int]]:
        """Scale an image to fit inside box (x, y, w, h) keeping its aspect ratio."""
        bx, by, bw, bh = box
        src = self.load(rel)
        sw, sh = src.get_size()
        k = min(bw / sw, bh / sh)
        size = (max(1, round(sw * k)), max(1, round(sh * k)))
        surf = self.load(rel, size)
        return surf, (bx + (bw - size[0]) // 2, by + (bh - size[1]) // 2)


class Fonts:
    FILES = {"regular": "CrimsonText-Regular.ttf", "semibold": "CrimsonText-SemiBold.ttf",
             "italic": "CrimsonText-Italic.ttf", "bold": "CrimsonText-Bold.ttf"}

    def __init__(self):
        pygame.font.init()
        self._cache = {}

    def get(self, size: int, style: str = "semibold") -> pygame.font.Font:
        key = (style, size)
        if key not in self._cache:
            f = path("fonts", self.FILES.get(style, self.FILES["semibold"]))
            try:
                self._cache[key] = pygame.font.Font(f, size)
            except (OSError, FileNotFoundError):
                self._cache[key] = pygame.font.SysFont("georgia,serif", size)
        return self._cache[key]


class Sounds:
    """Sound effects."""

    COOLDOWN = {"jump": 0.12, "land": 0.12, "flip": 0.05, "click": 0.05, "damage": 0.4,
                "door": 0.3, "shimmer": 0.3, "rock_warn": 0.5, "piston_warn": 0.6, "error": 0.3}

    def __init__(self):
        self._sounds: Dict[str, Optional[pygame.mixer.Sound]] = {}
        self._last: Dict[str, int] = {}
        self._loops: Dict[str, object] = {}
        self.volume = C.DEFAULT_SFX_VOLUME

    def _get(self, name: str):
        if name not in self._sounds:
            snd = None
            try:
                if pygame.mixer.get_init():
                    snd = pygame.mixer.Sound(path("audio", "sfx", name + ".wav"))
            except (pygame.error, FileNotFoundError, OSError):
                snd = None
            self._sounds[name] = snd
        return self._sounds[name]

    def play(self, name: str, volume: float = 1.0):
        snd = self._get(name)
        if snd is None:
            return
        now = pygame.time.get_ticks()
        cool = self.COOLDOWN.get(name, 0.0) * 1000
        if now - self._last.get(name, -10_000) < cool:
            return
        self._last[name] = now
        snd.set_volume(max(0.0, min(1.0, self.volume * volume)))
        snd.play()

    def start_loop(self, name: str, volume: float = 1.0):
        """A looping effect (elevator travel)."""
        if name in self._loops:
            return
        snd = self._get(name)
        if snd is None:
            return
        snd.set_volume(max(0.0, min(1.0, self.volume * volume)))
        self._loops[name] = snd.play(loops=-1)

    def stop_loop(self, name: str):
        channel = self._loops.pop(name, None)
        if channel is not None:
            channel.stop()


def load_json(rel: str) -> dict:
    with open(path(rel), "r", encoding="utf-8") as f:
        return json.load(f)
