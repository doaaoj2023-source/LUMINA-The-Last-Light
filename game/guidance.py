"""Nir dialogue timing."""
from typing import Optional

from . import config as C

STALE_AFTER = 16.0


class Guidance:
    def __init__(self):
        self.current: Optional[str] = None
        self.elapsed = 0.0
        self.cooldown = 0.0
        self.pending: Optional[str] = None
        self.pending_age = 0.0

    @staticmethod
    def valid(text: str) -> bool:
        return 0 < len(text.split()) <= C.NIR_MAX_WORDS

    def offer(self, text: str) -> bool:
        """Ask for a message."""
        if not self.valid(text):
            raise ValueError("Nir message too long: %r" % text)
        if self.current is None and self.cooldown <= 0.0 and self.pending is None:
            self._start(text)
            return True

        self.pending = text
        self.pending_age = 0.0
        return True

    def _start(self, text: str):
        self.current = text
        self.elapsed = 0.0

    def update(self, dt: float):
        if self.current is not None:
            self.elapsed += dt
            if self.elapsed >= C.NIR_LINE_TIME:
                self.current = None
                self.cooldown = C.NIR_COOLDOWN
        elif self.cooldown > 0.0:
            self.cooldown = max(0.0, self.cooldown - dt)
        if self.pending is not None:
            self.pending_age += dt
            if self.pending_age > STALE_AFTER:
                self.pending = None
            elif self.current is None and self.cooldown <= 0.0:
                text = self.pending
                self.pending = None
                self._start(text)

    def cancel(self, text: str):
        """Drop a line that is no longer true (e.g."""
        if self.current == text:
            self.current = None
            self.elapsed = 0.0
            self.cooldown = min(self.cooldown, 0.5)
        if self.pending == text:
            self.pending = None

    def clear(self):
        """Drop every line, current and pending (room change, challenge restart)."""
        self.current = None
        self.elapsed = 0.0
        self.cooldown = 0.0
        self.pending = None
        self.pending_age = 0.0

    def alpha(self) -> float:
        """0..1 visibility of the current line (fade in / out)."""
        if self.current is None:
            return 0.0
        fade = C.NIR_FADE_TIME
        t_in = self.elapsed / fade
        t_out = (C.NIR_LINE_TIME - self.elapsed) / fade
        return max(0.0, min(1.0, t_in, t_out))
