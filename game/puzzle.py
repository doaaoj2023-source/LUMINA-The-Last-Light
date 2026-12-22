"""Memory card puzzle."""
import random
from typing import List, Optional

PREVIEW, PLAYING, WON, TIMEOUT = "preview", "playing", "won", "timeout"
DOWN, UP, MATCHED = "down", "up", "matched"


class Card:
    def __init__(self, face: int):
        self.face = face
        self.state = DOWN

    @property
    def revealed(self) -> bool:
        return self.state in (UP, MATCHED)


class MemoryPuzzle:
    PAIRS = 4

    def __init__(self, duration=60.0, preview=3.0, mismatch=1.0, hints=1, rng: Optional[random.Random] = None):
        self.duration = duration
        self.preview_time = preview
        self.mismatch_time = mismatch
        self.max_hints = hints
        self.rng = rng or random.Random()
        self.new_attempt()

    # Attempts
    def new_attempt(self):
        """Fresh shuffle, full 60 s."""
        self.time_left = self.duration
        self.hints_left = self.max_hints
        self.state = PREVIEW
        self.preview_left = self.preview_time
        self._shuffle()

    def _shuffle(self):
        faces = [i for i in range(self.PAIRS) for _ in range(2)]
        self.rng.shuffle(faces)
        self.cards: List[Card] = [Card(f) for f in faces]
        for c in self.cards:
            c.state = UP if self.state == PREVIEW else DOWN
        self.first: Optional[int] = None
        self.pending: List[int] = []         # the two mismatched cards waiting to flip back
        self.pending_timer = 0.0
        self.hint_cards: List[int] = []
        self.hint_timer = 0.0

    def restart(self):
        """Restart button: re-shuffle but NEVER give back time (no free resets)."""
        if self.state in (WON, TIMEOUT):
            return
        was_preview = self.state == PREVIEW
        self._shuffle()
        if was_preview:
            self.state = PREVIEW
            self.preview_left = self.preview_time
            for c in self.cards:
                c.state = UP
        else:
            self.state = PLAYING
            for c in self.cards:
                c.state = DOWN

    # Query
    @property
    def pairs_found(self) -> int:
        return sum(1 for c in self.cards if c.state == MATCHED) // 2

    @property
    def locked(self) -> bool:
        """True while input must be ignored (preview, mismatch delay, hint, end)."""
        return self.state != PLAYING or self.pending_timer > 0 or self.hint_timer > 0

    def time_text(self) -> str:
        secs = max(0, int(-(-self.time_left // 1)))      # ceil
        return "%02d:%02d" % (secs // 60, secs % 60)

    def face_visible(self, i: int) -> bool:
        c = self.cards[i]
        return c.revealed or i in self.hint_cards

    # Inputs
    def click(self, i: int) -> Optional[str]:
        if self.locked or not (0 <= i < len(self.cards)):
            return None
        c = self.cards[i]
        if c.state != DOWN or i == self.first:
            return None
        c.state = UP
        if self.first is None:
            self.first = i
            return "flip"
        a, b = self.first, i
        self.first = None
        if self.cards[a].face == self.cards[b].face:
            self.cards[a].state = self.cards[b].state = MATCHED
            if self.pairs_found == self.PAIRS:
                self.state = WON
                return "win"
            return "match"
        self.pending = [a, b]
        self.pending_timer = self.mismatch_time
        return "mismatch"

    def hint(self) -> bool:
        if self.state != PLAYING or self.hints_left <= 0 or self.locked or self.first is not None:
            return False
        remaining = {}
        for idx, c in enumerate(self.cards):
            if c.state == DOWN:
                remaining.setdefault(c.face, []).append(idx)
        pairs = [v for v in remaining.values() if len(v) == 2]
        if not pairs:
            return False
        self.hint_cards = self.rng.choice(pairs)
        self.hint_timer = 1.0
        self.hints_left -= 1
        return True

    # Update
    def update(self, dt: float) -> List[str]:
        events: List[str] = []
        if self.state == PREVIEW:
            self.preview_left -= dt
            if self.preview_left <= 0:
                for c in self.cards:
                    if c.state == UP:
                        c.state = DOWN
                self.state = PLAYING
                events.append("preview_end")
            return events
        if self.state != PLAYING:
            return events
        self.time_left -= dt
        if self.pending_timer > 0:
            self.pending_timer -= dt
            if self.pending_timer <= 0:
                for i in self.pending:
                    self.cards[i].state = DOWN
                self.pending = []
                self.pending_timer = 0.0
        if self.hint_timer > 0:
            self.hint_timer -= dt
            if self.hint_timer <= 0:
                self.hint_cards = []
                self.hint_timer = 0.0
        if self.time_left <= 0:
            self.time_left = 0.0
            self.state = TIMEOUT
            events.append("timeout")
        return events
