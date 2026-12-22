"""Ending scene timing."""
MUSIC_LENGTH = 26.0
IMAGES = ("ending_01.png", "ending_02.png", "ending_03.png", "ending_04.png")

TRANSITIONS = ((0.0, 4.5, 0, 0), (4.5, 5.5, 0, 1), (5.5, 9.5, 1, 1), (9.5, 10.5, 1, 2),
               (10.5, 14.5, 2, 2), (14.5, 15.5, 2, 3), (15.5, 1e9, 3, 3))
LOGO_START = 21.0
LOGO_FADE = 5.0                  # the golden logo fades in 21-26 s
BUTTON_FADE = 1.0


def smoothstep(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


class EndingTimeline:
    def __init__(self):
        self.t = 0.0
        self.skipped = False

    def update(self, dt: float):
        self.t += dt

    def image_mix(self):
        """(index_a, index_b, mix) - draw a fully, then b with alpha = mix (both opaque)."""
        for start, end, a, b in TRANSITIONS:
            if self.t < end:
                if a == b:
                    return a, a, 0.0
                return a, b, smoothstep((self.t - start) / (end - start))
        return 3, 3, 0.0

    def logo_alpha(self) -> float:
        return smoothstep((self.t - LOGO_START) / LOGO_FADE)

    @property
    def music_done(self) -> bool:
        return self.t >= MUSIC_LENGTH

    def button_alpha(self) -> float:
        if not self.music_done:
            return 0.0
        return smoothstep((self.t - MUSIC_LENGTH) / BUTTON_FADE)

    def skip(self):
        """Skip to the final state (only once the first image is on screen)."""
        if not self.skipped:
            self.skipped = True
            self.t = max(self.t, MUSIC_LENGTH)
