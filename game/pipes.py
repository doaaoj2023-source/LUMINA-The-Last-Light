"""Pipe puzzle rules."""
import copy
import json
import os
from dataclasses import dataclass, field
from typing import Optional, Set, Tuple

from . import config as C

CONFIG_PATH = os.path.join(C.DATA, "puzzle02.json")
DIRS = ((-1, 0), (0, 1), (1, 0), (0, -1))          # N, E, S, W as (dr, dc)
SOURCE = (2, 0)
SOURCE_PORT = 3                                     # W
OUTLET = (3, 4)
OUTLET_PORT = 1                                     # E
ROWS = COLS = 5
TIMER_SECONDS = 90.0

with open(CONFIG_PATH, encoding="utf-8") as _f:
    CONFIG = json.load(_f)
SPRITE_PORTS = CONFIG["sprite_ports"]
INITIAL = CONFIG["initial"]


def ports_of(piece: dict) -> Set[int]:
    return {(p + piece["rotation"]) % 4 for p in SPRITE_PORTS[piece["type"]]}


def flow(board) -> Tuple[Set[Tuple[int, int]], bool]:
    """Cells reached by water from the source, and whether the outlet is reached."""
    if SOURCE_PORT not in ports_of(board[SOURCE[0]][SOURCE[1]]):
        return set(), False
    seen = {SOURCE}
    todo = [SOURCE]
    while todo:
        r, c = todo.pop()
        for p in ports_of(board[r][c]):
            dr, dc = DIRS[p]
            a, b = r + dr, c + dc
            if 0 <= a < ROWS and 0 <= b < COLS and (p + 2) % 4 in ports_of(board[a][b]) and (a, b) not in seen:
                seen.add((a, b))
                todo.append((a, b))
    solved = OUTLET in seen and OUTLET_PORT in ports_of(board[OUTLET[0]][OUTLET[1]])
    return seen, solved


@dataclass
class PipePuzzle:
    board: list = field(default_factory=lambda: copy.deepcopy(INITIAL))
    remaining: float = TIMER_SECONDS
    active: bool = False          # timer running
    solved: bool = False
    failed: bool = False          # timed out; needs an explicit retry
    rotations: int = 0

    # Queries
    @property
    def wet_cells(self) -> Set[Tuple[int, int]]:
        return flow(self.board)[0]

    def time_text(self) -> str:
        s = int(round(self.remaining))
        return "%d:%02d" % (s // 60, s % 60)

    @property
    def can_rotate(self) -> bool:
        return self.active and not self.failed and not self.solved

    # Actions
    def start(self) -> bool:
        """Start the timer."""
        if self.solved:
            return False
        if self.failed:
            self.new_attempt()
        if self.active:
            return False
        self.active = True
        return True

    def new_attempt(self):
        self.board = copy.deepcopy(INITIAL)
        self.remaining = TIMER_SECONDS
        self.active = False
        self.solved = False
        self.failed = False
        self.rotations = 0

    def rotate(self, r: int, c: int) -> bool:
        """Turn one piece a quarter turn."""
        if not self.can_rotate or not (0 <= r < ROWS and 0 <= c < COLS):
            return False
        cell = self.board[r][c]
        cell["rotation"] = (cell["rotation"] + 1) % 4
        self.rotations += 1
        self.solved = flow(self.board)[1]
        if self.solved:
            self.active = False
        return self.solved

    def restart(self):
        """Reset the pieces only."""
        if self.can_rotate:
            self.board = copy.deepcopy(INITIAL)

    def tick(self, dt: float) -> bool:
        """Advance the timer."""
        if not self.active:
            return False
        self.remaining = max(0.0, self.remaining - max(0.0, dt))
        if self.remaining <= 0.0:
            self.active = False
            self.failed = True
            return True
        return False

    def cell_at(self, x: float, y: float) -> Optional[Tuple[int, int]]:
        gx, gy = CONFIG["grid_origin"]
        size = CONFIG["cell_size"]
        c = int((x - gx) // size)
        r = int((y - gy) // size)
        if 0 <= r < ROWS and 0 <= c < COLS and gx <= x < gx + COLS * size and gy <= y < gy + ROWS * size:
            return r, c
        return None
