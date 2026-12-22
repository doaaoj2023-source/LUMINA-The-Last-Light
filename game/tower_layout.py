"""Power Tower geometry and positions."""
from typing import Dict, List, Tuple

# Tower

TOWER_IMG = (1086, 1448)
SHAFT_X = (446.0, 636.0)              # clear shaft between the two pillars
CABIN_CX = 541.0                      # shaft centre
CABIN_W = 176.0
CABIN_DRAW_W = 200.0
CABIN_FLOOR_FRAC = 598.0 / 803.0
CABIN_SPEED = 170.0                   # px/s, cabin cruise speed
CABIN_ACCEL = 420.0


STOP_Y = (1386.0, 1246.0, 886.0, 672.0, 333.0)   # measured ledge tops in the tower background
STOP_NAMES = ("Ground floor", "Mechanical landing", "Shadow landing", "Safety landing", "Summit")

STOP_SYSTEM = (None, "mechanical", "shadow", "safety", None)
SUMMIT_STOP = 4
TOWER_KILL_Y = 1500.0                 # below the ground floor = fell down the shaft
TOWER_SPAWN = (250.0, STOP_Y[0])      # Lumina starts on the left of the ground floor

TOWER_FLOORS = (
    ("ground_L", 0.0, 446.0, STOP_Y[0]), ("ground_R", 636.0, 1086.0, STOP_Y[0]),
    ("mech_L", 0.0, 450.0, STOP_Y[1]), ("mech_R", 635.0, 1086.0, STOP_Y[1]),
    ("shadow_L", 0.0, 430.0, STOP_Y[2]), ("shadow_R", 655.0, 1086.0, STOP_Y[2]),
    ("safety_L", 0.0, 440.0, STOP_Y[3]), ("safety_R", 645.0, 1086.0, STOP_Y[3]),
    ("summit_L", 45.0, 440.0, STOP_Y[4]), ("summit_R", 640.0, 1086.0, STOP_Y[4]),
)


DOORS = {
    "mechanical": {"stop": 1, "door_x": 905.0, "spawn_x": 825.0, "sign_x": 700.0,
                   "arrow": "arrow_right", "guide": "guide_mechanical"},
    "shadow":     {"stop": 2, "door_x": 190.0, "spawn_x": 110.0, "sign_x": 300.0,
                   "arrow": "arrow_left", "guide": "guide_shadow"},
    "safety":     {"stop": 3, "door_x": 960.0, "spawn_x": 880.0, "sign_x": 700.0,
                   "arrow": "arrow_right", "guide": "guide_safety"},
}
SUMMIT_DOOR = {"stop": 4, "door_x": 1000.0, "spawn_x": 920.0, "sign_x": 760.0}
SIGN_SIZE = (96.0, 110.0)
GUIDE_WIDTH = 180.0
LIFT_PANEL_DX = 150.0                 # unused: the cabin has one ride prompt

# Pistons
PISTON_RAISED_TOP = 170.0
PISTON_EXTENDED_TOP = 300.0
PISTON_HEAD_W = 140.0
PISTON_HEAD_H = 97.0                  # 140 * 806 / 1160 (art proportion)
PISTON_CAP_W = 150.0
PISTON_ROD_W = 16.0                   # extendable shaft width (piston_rod.png)
PISTON_ROD_TOP = 140.0
COMPLETE_HOLD = 2.2
COMPLETE_FADE = 0.7                 # fade to black and back
PISTON_SETTLE_SPEED = 260.0
PISTON_PHASES = (("raised", 1.1), ("warning", 0.45), ("extend", 0.30),
                 ("hold", 0.6), ("retract", 0.45))
PISTON_CYCLE = sum(d for _, d in PISTON_PHASES)

# Guards
GUARD_BODY = (0.62, 0.55)
GUARD_HITBOX = 56.0
GUARD_HOME_Y = 474.0
GUARD_PATROL_SPEED = 0.35             # x MOVE_SPEED
GUARD_CHASE_SPEED = 0.75
GUARD_RETREAT_SPEED = 0.90
GUARD_ACCEL = 600.0
GUARD_DETECT_X = 300.0
GUARD_DETECT_Y = 200.0
GUARD_LIGHT_ENTER = 0.25
GUARD_LIGHT_EXIT = 0.08
GUARD_HOVER_TIME = 1.0
GUARD_DISSOLVE_TIME = 1.0             # 8 frames
GUARD_CHASE_MARGIN = 240.0            # pursuit stays inside its zone +/- margin
DAMAGE_COOLDOWN = 1.5

# Crumbling
CRUMBLE_WARNING = 0.95
CRUMBLE_BREAK_TIME = 0.6              # collapse_01 -> collapse_05 rubble
CRUMBLE_CLEAR_TIME = 0.8              # rubble fades away, then the platform is gone

ROCK_DUST_TIME = 0.6
ROCK_WARN_TIME = 0.8                  # ground warning, at least 0.8 s
ROCK_FALL_TOP = 36.0
ROCK_INTERVAL = 5.0
ROCK_SIZE = 40.0
ROCK_LANES = ((1200.0, 430.0), (1530.0, 430.0))

# Chambers
CHAMBER_LEFT_EXIT = 24.0              # walking this far left returns to the tower

Surf = Tuple[str, float, float, float]  # id, x0, x1, top y

MECHANICAL_SURFACES: List[Surf] = [
    ("m_start", 0.0, 489.0, 424.0),
    ("m_b", 554.0, 686.0, 424.0),
    ("m_c", 739.0, 948.0, 459.0),
    ("m_d", 949.0, 1166.0, 424.0),
    ("m_e", 1276.0, 1398.0, 424.0),
    ("m_f", 1486.0, 1745.0, 424.0),
    ("m_ctrl", 1700.0, 2172.0, 382.0),
]
MECHANICAL = {
    "world": (2172, 724),
    "spawn": (160.0, 424.0),
    "kill_y": 680.0,
    "surfaces": MECHANICAL_SURFACES,
    "checkpoints": ("m_start", "m_b", "m_d", "m_e", "m_f"),
    "pistons": ((330.0, 0.55), (815.0, 0.0), (1050.0, 1.1), (1415.0, 1.4)),   # x centre, phase offset (s)
    "controller": (2030.0, 382.0),                      # feet on the far ledge
    "controller_w": 150.0,
    "sign": (110.0, 424.0),
}

SHADOW_SURFACES: List[Surf] = [
    ("sh_main", 0.0, 1947.0, 534.0),
    ("sh_ledge", 1722.0, 2100.0, 432.0),
    ("sh_crate", 560.0, 700.0, 416.0),
    ("sh_step_low", 820.0, 904.0, 475.0),    # visible stone steps left of relay
    ("sh_step_high", 866.0, 930.0, 432.0),   # upper stair tread
    ("sh_mid", 904.0, 1150.0, 380.0),        # raised stone block carrying the energy relay
    ("sh_arch", 1160.0, 1262.0, 262.0),
]
SHADOW = {
    "world": (2172, 724),
    "spawn": (120.0, 534.0),
    "kill_y": 760.0,
    "surfaces": SHADOW_SURFACES,
    "checkpoints": ("sh_main",),
    "recharge": ((187.0, 534.0), (1048.0, 534.0)),
    "drain_per_sec": 12.0,

    "guard_zones": ((499.0, 924.0, 474.0), (960.0, 1180.0, 330.0), (1260.0, 1622.0, 420.0)),
    "relay": (1027.0, 380.0),
    "controller": (2000.0, 432.0),
    "controller_w": 150.0,
    "sign": (110.0, 534.0),
}


SAFETY_FIXED: List[Surf] = [                       # permanent surfaces only (entrance, launch, exit)
    ("s_entry", 0.0, 326.0, 525.0),                # painted entry approach (permanent)
    ("s_launch", 326.0, 466.0, 475.0),
    ("s_exit", 1742.0, 2172.0, 470.0),             # painted exit ledge, controller on it (permanent)
]

SAFETY_DRAWN_STABLE: Tuple[str, ...] = ()


SAFETY_CRUMBLE: List[Surf] = [
    ("a1", 500.0, 640.0, 478.0),
    ("a2", 735.0, 850.0, 400.0),     # Part A: second platform, clearly higher
    ("b1", 920.0, 1010.0, 500.0),    # Part B: lower, narrower; down-jump
    ("b2", 1100.0, 1290.0, 430.0),   # Part B: wide, up-jump
    ("b3", 1330.0, 1420.0, 370.0),
    ("c1", 1480.0, 1580.0, 430.0),   # Part C: timed down-jump
    ("c2", 1640.0, 1700.0, 360.0),   # Part C: narrow final step, up to the exit ledge
]


SAFETY_CORES = (
    ("core_1", 570.0, 420.0),        # early: above a1
    ("core_2", 1195.0, 372.0),       # middle: above b2
    ("core_3", 1670.0, 302.0),       # final: above c2
)
SAFETY_CORE_HALF = (26.0, 30.0)
SAFETY = {
    "world": (2172, 724),
    "spawn": (120.0, 525.0),
    "kill_y": 700.0,
    "fixed": SAFETY_FIXED,
    "crumble": SAFETY_CRUMBLE,
    "checkpoints": ("s_entry", "s_launch", "s_exit"),
    "cores": SAFETY_CORES,
    "controller": (2030.0, 468.0),
    "controller_w": 150.0,
    "sign": (95.0, 525.0),
}

SUMMIT = {
    "recharge": (1250.0, 765.0),
    "arrow": (1490.0, 765.0),
    "world": (1672, 941),
    "spawn": (200.0, 765.0),
    "floor": (60.0, 1612.0, 765.0),
    "pedestal": (838.0, 612.0),
    "barrier_wall": (760.0, 400.0, 160.0, 312.0),
    "barrier_center": (838.0, 560.0),
}

GENERATOR = {
    "world": (1672, 941),
    "spawn": (200.0, 755.0),
    "floor": (120.0, 1550.0, 755.0),
    "console": (838.0, 755.0),
    "console_radius": 110.0,
    "light_radius": 360.0,
    "seal_width": 250.0,
    "core_center": (838.0, 372.0),
    "core_d": 142.0,
    "orb": (838.0, 731.0, 92.0),                     # activation orb, native centre and radius
    "slots": {"gold": (546.0, 515.0), "blue": (838.0, 515.0), "purple": (1131.0, 515.0)},
    "slot_size": (130.0, 185.0),
}

ROOM_KILL = {"mechanical": 680.0, "shadow": 760.0, "safety": 700.0, "summit": 960.0, "generator": 960.0}

KEY_IDS = {"gold": "level01", "blue": "level02", "purple": "level03"}
SYSTEMS = ("mechanical", "shadow", "safety")
