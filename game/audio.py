"""Background music and crossfades."""
import os
from typing import List, Optional

import pygame

from . import config as C

MUSIC_END = pygame.USEREVENT + 1
CROSSFADE = 3.0


class Music:
    def __init__(self):
        self.enabled = False
        self.volume = C.DEFAULT_MUSIC_VOLUME
        self.duck = 1.0
        self._sounds: List[pygame.mixer.Sound] = []
        self._channels: List[Optional[pygame.mixer.Channel]] = [None, None]
        self._current = 0          # index of the track now playing
        self._elapsed = 0.0        # seconds into the current track
        self._fading = None        # (from_channel, to_channel, t) during a crossfade
        self._started = False
        try:
            self.enabled = pygame.mixer.get_init() is not None
        except pygame.error:
            self.enabled = False

    # Setup
    def _load(self):
        if self._sounds or not self.enabled:
            return
        for rel in C.MUSIC_TRACKS:
            path = os.path.join(C.ASSETS, rel)
            if os.path.exists(path):
                try:
                    self._sounds.append(pygame.mixer.Sound(path))
                except pygame.error:
                    pass
        if len(self._sounds) < 1:
            self.enabled = False

    def start(self):
        if not self.enabled or self._started:
            return
        self._load()
        if not self.enabled:
            return
        self._started = True
        self._channels = [pygame.mixer.Channel(0), pygame.mixer.Channel(1)]
        self._current = 0
        self._play(0, self._channels[0], self._target_volume())

    def _target_volume(self):
        return self.volume * self.duck

    def _play(self, index: int, channel, volume: float):
        channel.set_volume(volume)
        channel.play(self._sounds[index % len(self._sounds)])
        self._elapsed = 0.0

    # Playback
    def update(self, dt: float):
        if not self._started or not self.enabled or len(self._sounds) < 1:
            return
        if self._fading is not None:
            src, dst, t = self._fading
            t += dt
            k = min(1.0, t / CROSSFADE)
            src.set_volume(self._target_volume() * (1 - k))
            dst.set_volume(self._target_volume() * k)
            if k >= 1.0:
                src.stop()
                self._fading = None
            else:
                self._fading = (src, dst, t)
            return
        self._elapsed += dt
        length = self._sounds[self._current % len(self._sounds)].get_length()
        if len(self._sounds) > 1 and self._elapsed >= length - CROSSFADE:
            self._current = (self._current + 1) % len(self._sounds)
            cur = self._channels[0] if self._channels[0].get_busy() else self._channels[1]
            nxt = self._channels[1] if cur is self._channels[0] else self._channels[0]
            self._play(self._current, nxt, 0.0)
            self._fading = (cur, nxt, 0.0)
        elif len(self._sounds) == 1 and self._elapsed >= length:
            self._play(0, self._channels[0], self._target_volume())

    def stop(self, fade_ms: int = 600):
        """Stop the playlist (fade out) so another track (ending) can take over."""
        for ch in self._channels:
            if ch is not None:
                try:
                    ch.fadeout(fade_ms)
                except pygame.error:
                    pass
        self._fading = None
        self._started = False

    def handle_event(self, event):
        """Kept for app.py; playback is driven by update()."""
        return

    def set_duck(self, value: float):
        self.duck = max(0.0, min(1.0, value))
        if self._fading is None:
            for ch in self._channels:
                if ch is not None and ch.get_busy():
                    ch.set_volume(self._target_volume())

    # Settings
    def set_volume(self, value: float):
        self.volume = max(0.0, min(1.0, value))
        for ch in self._channels:
            if ch is not None and ch.get_busy():
                ch.set_volume(self._target_volume())
