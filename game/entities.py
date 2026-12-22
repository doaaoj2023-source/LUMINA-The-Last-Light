"""Moving platforms and hazards."""
from typing import Optional

from .physics import Rect


class Thorn:
    """Predictable hazard."""
    WARN_TIME = 0.45
    RISE_TIME = 0.30
    LOWER_TIME = 0.30
    WARN_FRACTION = 0.22
    DANGER_FRACTION = 0.45

    def __init__(self, spec: dict):
        self.id = spec["id"]
        high = spec["rect_high"]
        low = spec["rect_low"]
        self.x = low[0]
        self.w = low[2]
        self.h = low[3]
        self.floor_y = spec["floor_y"]
        self.cycle = spec["cycle_seconds"]
        self.safe = spec["safe_seconds"]
        self.phase = spec.get("phase_seconds", 0.0)
        self.t = 0.0
        self.rect_high = tuple(high)

    def update(self, dt: float):
        self.t += dt

    def fraction(self) -> float:
        """0 = hidden under the floor, 1 = fully risen."""
        tt = (self.t + self.phase) % self.cycle
        warn_start = self.safe - self.WARN_TIME
        if tt < warn_start:
            return 0.0
        if tt < self.safe:
            return self.WARN_FRACTION
        if tt < self.safe + self.RISE_TIME:
            k = (tt - self.safe) / self.RISE_TIME
            return self.WARN_FRACTION + (1 - self.WARN_FRACTION) * k
        if tt < self.cycle - self.LOWER_TIME:
            return 1.0
        return max(0.0, (self.cycle - tt) / self.LOWER_TIME)

    def top_y(self) -> float:
        return self.floor_y - self.h * self.fraction()

    def is_dangerous(self) -> bool:
        return self.fraction() >= self.DANGER_FRACTION

    def danger_rect(self) -> Optional[Rect]:
        if not self.is_dangerous():
            return None
        top = self.top_y() + 10              # ignore the very tip of the vines
        inset = 16
        return (self.x + inset, top, self.w - 2 * inset, self.floor_y - top)

    def is_warning(self) -> bool:
        return 0.0 < self.fraction() < self.DANGER_FRACTION


class Lift:
    moving = True
    droppable = False
    solid = True

    IDLE, WAIT_LOW, RISING, WAIT_HIGH, LOWERING = "idle", "wait_low", "rising", "wait_high", "lowering"

    def __init__(self, spec: dict):
        self.id = "lift"
        self.w, self.h = spec["size"]
        self.cx = spec["top_path"][0][0]
        self.low = float(spec["top_path"][0][1])
        self.high = float(spec["top_path"][1][1])
        self.speed = float(spec["speed"])
        self.dwell_low = 3.0                 # notes: lower stop starts with a 3 s dwell
        self.dwell_high = float(spec.get("dwell_seconds", 2.5))
        self.rope_anchors = [tuple(p) for p in spec.get("rope_anchors", [])]
        self.reset()

    def reset(self):
        self.top = self.low
        self.prev_top = self.low
        self.state = self.IDLE
        self.timer = 0.0
        self.ride_time = 0.0

    # Physics support interface
    def y_at(self, x: float) -> Optional[float]:
        if self.cx - self.w / 2 - 4 <= x <= self.cx + self.w / 2 + 4:
            return self.top
        return None

    def top_delta(self) -> float:
        return self.top - self.prev_top

    def dx_dy(self):
        return 0.0, self.top - self.prev_top

    # Control
    def activate(self) -> bool:
        if self.state != self.IDLE:
            return False
        self.state = self.WAIT_LOW
        self.timer = self.dwell_low
        return True

    def at_low(self) -> bool:
        return self.state == self.IDLE

    def update(self, dt: float, rider_on_board: bool) -> Optional[str]:
        self.prev_top = self.top
        event = None
        if self.state == self.WAIT_LOW:
            self.timer -= dt
            if self.timer <= 0:
                self.state = self.RISING
                self.ride_time = 0.0
                event = "lift_start"
        elif self.state == self.RISING:
            self.top = max(self.high, self.top - self.speed * dt)
            self.ride_time = self.ride_time + dt if rider_on_board else 0.0
            if self.top <= self.high:
                self.top = self.high
                self.state = self.WAIT_HIGH
                self.timer = self.dwell_high
                event = "lift_ridden" if self.ride_time >= 1.0 else "lift_top"
        elif self.state == self.WAIT_HIGH:
            self.timer -= dt
            if self.timer <= 0:
                self.state = self.LOWERING
        elif self.state == self.LOWERING:
            self.top = min(self.low, self.top + self.speed * dt)
            if self.top >= self.low:
                self.top = self.low
                self.state = self.IDLE
                event = "lift_home"
        return event

    def is_moving(self) -> bool:
        return self.state in (self.RISING, self.LOWERING)

    def rect(self) -> Rect:
        return (self.cx - self.w / 2, self.top, self.w, self.h)
