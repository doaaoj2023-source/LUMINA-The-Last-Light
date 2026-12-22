"""Shared game settings and constants."""
import os

# Paths

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
DATA = os.path.join(ROOT, "data")

# Display
GAME_TITLE = "LUMINA: THE LAST LIGHT"
LOGICAL_W, LOGICAL_H = 1280, 720
FPS = 60
PHYSICS_DT = 1.0 / 120.0          # fixed physics step (seconds)
MAX_FRAME_TIME = 0.1              # clamp huge frames (window drag, breakpoints)

# Physics


PLAYER_W = 34
PLAYER_H = 82
MOVE_SPEED = 240.0
CLIMB_SPEED = 95.0                # ladder climb, px/s
GROUND_ACCEL = 2400.0
AIR_ACCEL = 1700.0
GROUND_FRICTION = 3000.0
JUMP_VELOCITY = -560.0
GRAVITY = 1120.0
MAX_FALL_SPEED = 900.0
STEP_UP = 24.0                    # automatic step height while walking
STEP_DOWN = 22.0
COYOTE_TIME = 0.09
JUMP_BUFFER = 0.10
JUMP_CUT_VELOCITY = -260.0        # releasing jump early shortens the jump
DROP_IGNORE_TIME = 0.30
LUMINA_VISUAL_HEIGHT = 126
LUMINA_SCALE = 0.25

NIR_SCALE = 0.135                 # companion ~ 55 px tall

# Health
MAX_HEARTS = 3
INVULNERABLE_TIME = 1.5
HURT_LOCK_TIME = 0.28

# Lantern
ENERGY_MAX = 100.0
ENERGY_DRAIN_PER_SEC = 5.0        # only while the lantern is on

# Gameplay
FADE_TIME = 0.3
SCREEN_FADE_TIME = 0.3            # menu <-> screen transitions
INTERACT_COOLDOWN = 0.25
NIR_LINE_TIME = 3.5               # Nir message on screen
NIR_FADE_TIME = 0.2
NIR_COOLDOWN = 8.0                # no new Nir message sooner than this
NIR_MAX_WORDS = 8

# Audio
DEFAULT_MUSIC_VOLUME = 0.8
DEFAULT_SFX_VOLUME = 0.9


# Colours
GOLD = (244, 205, 120)
GOLD_DARK = (196, 150, 70)
CREAM = (250, 238, 214)
PURPLE_DARK = (34, 22, 58)

# Lantern light
LANTERN_RADIUS = 265              # logical px, radius of the removal mask
LANTERN_STRENGTH = 0.96
LANTERN_UP_TIME = 0.35            # activation ramp
LANTERN_DOWN_TIME = 0.30          # deactivation ramp
LANTERN_LEVELS = 8                # pre-built removal masks (k = 0 .. 1)
LANTERN_SOURCE_ALPHA = 0.40       # small golden source glow, max alpha


LANTERN_HAND = {"right": (347.0, 306.0), "left": (165.0, 306.0)}
LUMINA_PIVOT = (264.0, 605.0)     # feet anchor inside the frame (manifest pivot_px)

# Golden key
KEY_CENTER_WORLD = (1995, 345)
KEY_HEIGHT = 100


MUSIC_TRACKS = [os.path.join("audio", "music", "track_magical_era.mp3"),
                os.path.join("audio", "music", "track_adventure_time.mp3")]
