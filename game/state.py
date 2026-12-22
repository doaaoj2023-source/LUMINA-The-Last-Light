"""Level state and progress for the current session."""
from dataclasses import dataclass, field
from typing import Dict, Optional

from . import config as C

LEVELS = [
    {"id": "level01", "number": 1, "title": "Broken Crossing", "key": "Golden Key", "implemented": True},
    {"id": "level02", "number": 2, "title": "The Flooded Station", "key": "Blue Key", "implemented": True},
    {"id": "level03", "number": 3, "title": "The Power Tower", "key": "Violet Key", "implemented": True},
]


@dataclass
class LevelState:
    flags: Dict[str, bool] = field(default_factory=dict)
    hearts: int = C.MAX_HEARTS
    energy: float = C.ENERGY_MAX
    lantern_on: bool = False
    room: str = ""
    x: float = 0.0               # last safe position (continue point)
    y: float = 0.0
    said: Dict[str, bool] = field(default_factory=dict)   # one-time dialogue lines

    def flag(self, name: str) -> bool:
        return bool(self.flags.get(name, False))

    def to_dict(self) -> dict:
        return {"flags": {k: v for k, v in self.flags.items() if v}, "hearts": self.hearts,
                "energy": round(self.energy, 2), "room": self.room, "x": self.x, "y": self.y,
                "said": list(self.said)}

    @staticmethod
    def from_dict(d: dict) -> "LevelState":
        s = LevelState()
        s.flags = {str(k): bool(v) for k, v in dict(d.get("flags", {})).items()}
        s.hearts = max(1, min(C.MAX_HEARTS, int(d.get("hearts", C.MAX_HEARTS))))
        s.energy = max(0.0, min(C.ENERGY_MAX, float(d.get("energy", C.ENERGY_MAX))))
        s.room = str(d.get("room", ""))
        s.x = float(d.get("x", 0))
        s.y = float(d.get("y", 0))
        s.said = {str(k): True for k in d.get("said", [])}
        return s


@dataclass
class Progress:
    unlocked: list = field(default_factory=lambda: ["level01"])
    completed: list = field(default_factory=list)
    keys: list = field(default_factory=list)              # ids of levels whose key was collected
    music_volume: float = C.DEFAULT_MUSIC_VOLUME
    sfx_volume: float = C.DEFAULT_SFX_VOLUME
    snapshot: Optional[dict] = None                         # continue point
    snapshot_level: str = ""

    # Queries
    @property
    def key_count(self) -> int:
        return len(self.keys)

    def has_save(self) -> bool:
        return self.snapshot is not None or bool(self.completed)

    def grant_key(self, level_id: str) -> bool:
        """Give a level's key once (called on physical pickup)."""
        if level_id in self.keys:
            return False
        self.keys.append(level_id)
        return True

    def is_unlocked(self, level_id: str) -> bool:
        return level_id in self.unlocked

    def is_completed(self, level_id: str) -> bool:
        return level_id in self.completed

    # Changes
    def complete_level(self, level_id: str) -> bool:
        """Mark a level done, give its key ONCE and unlock the next one."""
        new_key = level_id not in self.keys
        if new_key:
            self.keys.append(level_id)
        if level_id not in self.completed:
            self.completed.append(level_id)
        ids = [l["id"] for l in LEVELS]
        i = ids.index(level_id)
        if i + 1 < len(ids) and ids[i + 1] not in self.unlocked:
            self.unlocked.append(ids[i + 1])
        self.snapshot = None
        self.snapshot_level = ""
        return new_key

    def new_game(self):
        """New Game: wipe story progress but keep the audio settings."""
        self.unlocked = ["level01"]
        self.completed = []
        self.keys = []
        self.snapshot = None
        self.snapshot_level = ""


    def to_dict(self) -> dict:
        return {"version": 1, "unlocked": self.unlocked, "completed": self.completed, "keys": self.keys,
                "music_volume": round(self.music_volume, 3), "sfx_volume": round(self.sfx_volume, 3),
                "snapshot": self.snapshot, "snapshot_level": self.snapshot_level}

    @staticmethod
    def from_dict(d: dict) -> "Progress":
        ids = {l["id"] for l in LEVELS}
        p = Progress()
        p.unlocked = [i for i in d.get("unlocked", ["level01"]) if i in ids] or ["level01"]
        if "level01" not in p.unlocked:
            p.unlocked.insert(0, "level01")
        p.completed = [i for i in d.get("completed", []) if i in ids]
        p.keys = [i for i in d.get("keys", []) if i in ids]
        p.music_volume = max(0.0, min(1.0, float(d.get("music_volume", C.DEFAULT_MUSIC_VOLUME))))
        p.sfx_volume = max(0.0, min(1.0, float(d.get("sfx_volume", C.DEFAULT_SFX_VOLUME))))
        snap = d.get("snapshot")
        p.snapshot = snap if isinstance(snap, dict) else None
        p.snapshot_level = str(d.get("snapshot_level", "")) if p.snapshot else ""
        return p
