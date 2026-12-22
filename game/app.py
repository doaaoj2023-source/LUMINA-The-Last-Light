"""Application window, input and screen navigation."""
from __future__ import annotations

from typing import Optional

import pygame

from . import config as C
from .assets import Fonts, Images, Sounds
from .audio import Music
from .level_logic import LevelOne
from .level02_logic import Level02
from .level02_view import Level02Scene
from .level_view import LevelScene
from .tower_view import Level03Scene
from .ending_view import EndingScene
from .state import Progress
from .ui import Button, Hitboxes, Slider, text
from . import level_select, level_complete_view

W, H = C.LOGICAL_W, C.LOGICAL_H


MENU_BOXES = {
    "new_game": (130, 256, 340, 58),
    "continue": (137, 326, 310, 51),
    "select_level": (137, 386, 310, 51),
    "settings": (137, 447, 310, 51),
    "exit": (137, 509, 310, 51),
}
SELECT_BOXES = level_select.SELECT_BOXES
SETTINGS_BOXES = {
    "apply": (588, 527, 198, 48),
    "restore": (806, 527, 211, 48),
    "back": (1037, 527, 178, 48),
}
SETTINGS_TRACKS = {"music": (873, 252, 252, 8), "sfx": (873, 314, 252, 8)}
PAUSE_BOXES = {
    "resume": (637, 260, 351, 52),
    "restart": (637, 328, 351, 52),
    "settings": (637, 396, 351, 52),
    "menu": (637, 465, 351, 52),
}
GAMEOVER_BOXES = {"retry": (708, 360, 410, 72), "menu": (720, 460, 383, 66)}
COMPLETE_BOXES = level_complete_view.COMPLETE_BOXES


class App:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption(C.GAME_TITLE)
        self.window = pygame.display.set_mode((W, H), pygame.RESIZABLE)
        self.canvas = pygame.Surface((W, H))
        self.clock = pygame.time.Clock()
        self.images = Images()
        self.fonts = Fonts()
        self.sounds = Sounds()
        self.music = Music()
        self.progress = Progress()
        self.current_level = "level01"        # level being played (restart / retry use it)
        self.completed_level = "level01"      # level that the Level Complete screen is showing
        self.sounds.volume = self.progress.sfx_volume
        self.music.volume = self.progress.music_volume
        self.screen_name = "menu"
        self.prev_screen = "menu"
        self.level: LevelScene | None = None
        self.tower: Level03Scene | None = None
        self.ending: EndingScene | None = None
        self.message = ""
        self.message_t = 0.0
        self.toast = ""
        self.toast_t = 0.0
        self.running = True
        self.settings_sliders = {}
        self.settings_return = "menu"
        self.hover_pos = (0, 0)
        self.switch_t = 0.0
        self._build_hitboxes()
        self.select_view = level_select.LevelSelectView(self.images, self.fonts, self.boxes["select"])
        self.complete_view = level_complete_view.LevelCompleteView(self.images, self.fonts, self.boxes["complete"])

    # Setup
    def _build_hitboxes(self):
        self.boxes = {
            "menu": Hitboxes([Button(n, b, enabled=True) for n, b in MENU_BOXES.items()]),
            "select": Hitboxes([Button(n, b) for n, b in SELECT_BOXES.items() if b[2] > 0]),
            "settings": Hitboxes([Button(n, b) for n, b in SETTINGS_BOXES.items()]),
            "pause": Hitboxes([Button(n, b) for n, b in PAUSE_BOXES.items()]),
            "gameover": Hitboxes([Button(n, b) for n, b in GAMEOVER_BOXES.items()]),
            "complete": Hitboxes([Button(n, b) for n, b in COMPLETE_BOXES.items()]),
        }

    def start_audio(self):
        self.music.start()

    # Navigation
    def go(self, name: str):
        if self.screen_name == "complete" and name != "complete":
            self.music.set_duck(1.0)
        self.prev_screen = self.screen_name
        self.screen_name = name
        self.hover_pos = (0, 0)
        self.switch_t = C.SCREEN_FADE_TIME      # short non-blocking fade in; no sleep

    def back_from_settings(self):
        self.screen_name = self.settings_return

    def toast_msg(self, msg: str, seconds: float = 3.0):
        self.toast = msg
        self.toast_t = seconds

    def _continue_available(self) -> bool:
        return self.progress.snapshot is not None

    def new_game(self):
        self.progress.new_game()

        self.start_level(fresh=True, level_id="level01")

    def start_level(self, fresh: bool, level_id: Optional[str] = None):
        """Start (or resume) a level."""
        level_id = level_id or self.current_level
        self.current_level = level_id
        if level_id == "level03":
            self.level = None
            resume = None if fresh or self.progress.snapshot_level != "level03" else self.progress.snapshot
            self.tower = Level03Scene(self.images, self.fonts, owned_keys=self.progress.keys, snapshot=resume,
                                     sounds=self.sounds)
            self.music.set_volume(self.progress.music_volume)
            self.go("tower")
            return
        if level_id == "level02":
            logic, scene_cls = Level02(), Level02Scene
        else:
            logic, scene_cls = LevelOne(), LevelScene
        if not fresh and self.progress.snapshot and self.progress.snapshot_level == level_id:
            try:
                logic.restore(self.progress.snapshot)
            except (KeyError, TypeError, ValueError):
                logic = Level02() if level_id == "level02" else LevelOne()
        self.level = scene_cls(self, logic)
        self.music.set_volume(self.progress.music_volume)
        self.go("level")

    def continue_game(self):
        if self._continue_available():
            self.start_level(fresh=False, level_id=self.progress.snapshot_level or "level01")

    def open_pause(self):
        self.go("pause")

    def open_settings(self, return_to: str):
        self.settings_return = return_to
        self.settings_sliders = {
            "music": Slider(SETTINGS_TRACKS["music"], self.music.volume),
            "sfx": Slider(SETTINGS_TRACKS["sfx"], self.sounds.volume),
        }
        self.go("settings")

    # Game callbacks
    def save_snapshot(self, scene: LevelScene):
        self.progress.snapshot = scene.g.snapshot()
        self.progress.snapshot_level = scene.g.LEVEL_ID


    def on_collect(self, reward):
        if reward == "purple_key":
            self.progress.grant_key("level03")
            self.toast_msg("Collected: Purple Generator Key", 2.5)
        elif reward == "blue_key":
            self.progress.grant_key("level02")
            self.toast_msg("Collected: Blue Generator Key", 2.5)
        elif reward:
            self.toast_msg("Collected: " + {"rope": "Rope", "planks": "Wooden Planks", "hook": "Locking Hook"}.get(reward, reward), 2.5)

    def level_complete(self):
        done = self.level.g.LEVEL_ID
        self.completed_level = done
        first_win = not self.progress.is_completed(done)
        self.progress.complete_level(done)
        self.complete_view.begin(self.progress.key_count, first_win)
        self.music.set_duck(0.30)
        self.toast_t = 0.0
        self.progress.snapshot = None
        self.progress.snapshot_level = ""

        self.go("complete")

    def save_tower_checkpoint(self):
        """Level 03 keeps its own continue point: the last landing / chamber return reached."""
        if self.tower is None:
            return
        self.progress.snapshot = self.tower.level.snapshot()
        self.progress.snapshot_level = "level03"


    def finish_adventure(self):
        """Level 03 done: story complete, ending screen starts (music once)."""
        self.progress.complete_level("level03")
        self.progress.snapshot = None
        self.progress.snapshot_level = ""

        self.tower = None
        self.music.stop()
        self.ending = EndingScene(self.images, on_return=self._ending_done,
                                  from_frame=getattr(self, "_last_room_frame", None))
        self.go("ending")

    def _ending_done(self):
        self.ending = None
        self.music.start()
        self.go("menu")

    def game_over(self):
        self.sounds.play("gameover", 0.9)
        self.go("gameover")

    # Loop
    def run(self):
        self.start_audio()
        while self.running:
            dt = min(self.clock.tick(C.FPS) / 1000.0, C.MAX_FRAME_TIME)
            for event in pygame.event.get():
                self.handle_event(event)
            self.music.update(dt)
            self.update(dt)
            self.draw()
            if self.screen_name == "tower" and self.tower is not None and self.tower.level.room == "generator":
                snap = getattr(self.tower, "room_snapshot", None)   # room only: no HUD or prompt
                if snap is not None:
                    self._last_room_frame = snap.copy()     # for the cinematic crossfade
            pygame.display.flip()
        self.shutdown()

    def shutdown(self):
        pygame.quit()

    def update(self, dt):
        self.toast_t = max(0.0, self.toast_t - dt)
        self.switch_t = max(0.0, self.switch_t - dt)
        if self.screen_name in ("level",) and self.level is not None:
            self.level.update(dt)
        elif self.screen_name == "tower" and self.tower is not None:
            for ev in self.tower.update(dt, pygame.key.get_pressed()):
                if ev.get("type") == "key_collected" and ev.get("reward") == "purple_key":
                    self.on_collect("purple_key")
                elif ev.get("type") == "save_request":
                    self.save_tower_checkpoint()
                elif ev.get("type") == "game_over":
                    self.tower = None
                    self.game_over()
                    return
            if self.tower is not None and self.tower.level.flag("generator_started") \
                    and not getattr(self.tower, "_music_faded", False):
                self.tower._music_faded = True
                self.music.stop(fade_ms=4500)           # adventure music fades as the generator wakes
            if self.tower is not None and self.tower.level.level_complete:
                self.finish_adventure()
        elif self.screen_name == "complete":
            for sound in self.complete_view.update(dt):
                self.sounds.play(sound, 0.9)
            self.music.set_duck(self.complete_view.music_duck)
        elif self.screen_name == "ending" and self.ending is not None:
            self.ending.update(dt)
        elif self.screen_name == "pause" and self.level is not None:
            pass  # frozen: the world is not updated while paused

    # Events
    def _to_canvas(self, pos):
        ww, wh = self.window.get_size()
        k = min(ww / W, wh / H)
        ox, oy = (ww - W * k) / 2, (wh - H * k) / 2
        return int((pos[0] - ox) / k), int((pos[1] - oy) / k)

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            self.running = False
            return
        if self.switch_t > 0 and event.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
            return                      # freeze input during a screen change
        if event.type == pygame.VIDEORESIZE:
            self.window = pygame.display.set_mode((max(640, event.w), max(360, event.h)), pygame.RESIZABLE)
            return
        if hasattr(event, "pos"):
            event = _with_pos(event, self._to_canvas(event.pos))

        name = self.screen_name
        if name == "menu":
            self._menu_event(event)
        elif name == "select":
            self._select_event(event)
        elif name == "settings":
            self._settings_event(event)
        elif name == "level":
            if self.level is not None:
                self.level.handle_event(event)
        elif name == "tower" and self.tower is not None:
            self._tower_event(event)
        elif name == "ending" and self.ending is not None:
            self.ending.handle_event(event, self._to_canvas)
        elif name == "pause":
            self._pause_event(event)
        elif name == "gameover":
            self._gameover_event(event)
        elif name == "complete":
            self._complete_event(event)

    @staticmethod
    def music_end_event():
        from .audio import MUSIC_END
        return MUSIC_END

    def _click(self, screen, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            return self.boxes[screen].at(event.pos)
        return None

    def _hover(self, screen, event):
        if event.type == pygame.MOUSEMOTION:
            self.boxes[screen].update_hover(event.pos)

    def _menu_event(self, event):
        self._hover("menu", event)
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.running = False
        btn = self._click("menu", event)
        if btn is None:
            return
        self.sounds.play("click", 0.8)
        if btn == "new_game":
            self.new_game()
        elif btn == "continue":
            if self._continue_available():
                self.continue_game()
            else:
                self.toast_msg("No saved journey yet.")
        elif btn == "select_level":
            self.go("select")
        elif btn == "settings":
            self.open_settings("menu")
        elif btn == "exit":
            self.running = False

    def _select_event(self, event):
        boxes = self.boxes["select"]
        level_select.sync_buttons(boxes, self.progress)
        self._hover("select", event)
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.go("menu")
            return
        btn = self._click("select", event)
        if btn in level_select.LEVEL_IDS:
            self.sounds.play("click", 0.8)
            self.start_level(fresh=self.progress.is_completed(btn), level_id=btn)
        elif btn == "settings_gear":
            self.sounds.play("click", 0.8)
            self.open_settings("select")
        elif btn == "back":
            self.sounds.play("click", 0.8)
            self.go("menu")
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for lv in level_select.LEVEL_IDS:
                if not level_select.can_play(self.progress, lv) and boxes.buttons[lv].contains(event.pos):
                    self.toast_msg(level_select.locked_message(self.progress, lv))
                    break

    def _settings_event(self, event):
        sliders = self.settings_sliders
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for s in sliders.values():
                s.mouse_down(event.pos)
            self._hover("settings", event)
            btn = self.boxes["settings"].at(event.pos)
            if btn == "apply":
                self._apply_settings()
            elif btn == "restore":
                self._restore_defaults()
            elif btn == "back":
                self.back_from_settings()
            if sliders:
                self._preview_volumes()
        elif event.type == pygame.MOUSEMOTION:
            for s in sliders.values():
                s.mouse_move(event.pos)
            self._hover("settings", event)
            self._preview_volumes()
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            for s in sliders.values():
                s.mouse_up()
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.back_from_settings()

    def _preview_volumes(self):
        self.music.set_volume(self.settings_sliders["music"].value)
        self.sounds.volume = self.settings_sliders["sfx"].value

    def _apply_settings(self):
        self.progress.music_volume = self.settings_sliders["music"].value
        self.progress.sfx_volume = self.settings_sliders["sfx"].value

        self.toast_msg("Settings saved.")

    def _restore_defaults(self):
        self.settings_sliders["music"].value = C.DEFAULT_MUSIC_VOLUME
        self.settings_sliders["sfx"].value = C.DEFAULT_SFX_VOLUME
        self._preview_volumes()

    def _pause_event(self, event):
        self._hover("pause", event)
        back = "tower" if self.tower is not None else "level"
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.go(back)
            return
        btn = self._click("pause", event)
        if btn == "resume":
            self.go(back)
        elif btn == "restart":
            self.progress.snapshot = None

            self.start_level(fresh=True)
        elif btn == "settings":
            self.open_settings("pause")
        elif btn == "menu":
            if self.level is not None and not self.level.g.game_over:
                self.save_snapshot(self.level)
            self.save_tower_checkpoint()
            self.level = None
            self.tower = None
            self.go("menu")

    def _tower_event(self, event):
        t = self.tower
        if event.type == pygame.KEYDOWN:
            if t.handle_key(event.key):
                return
            if event.key == pygame.K_ESCAPE and not t.level.modal_open:
                self.open_pause()
            return
        if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEMOTION, pygame.MOUSEBUTTONUP) and t.level.modal_open:
            t.modal_mouse(event.type, event.pos)

    def _gameover_event(self, event):
        self._hover("gameover", event)
        btn = self._click("gameover", event)
        if btn == "retry":
            if self.current_level == "level03":
                self.start_level(fresh=False)      # Level 03 retries from its last checkpoint
            else:
                self.progress.snapshot = None
                self.start_level(fresh=True)
        elif btn == "menu":
            self.level = None
            self.tower = None
            self.go("menu")

    def _complete_event(self, event):
        if not self.complete_view.ready:
            return
        self._hover("complete", event)
        btn = self._click("complete", event)
        if btn == "replay":
            self.start_level(fresh=True, level_id=self.completed_level)
        elif btn == "continue":
            self.level = None
            self.go("select")

    # Draw
    def draw(self):
        c = self.canvas
        name = self.screen_name
        if name == "menu":
            self._draw_menu(c)
        elif name == "select":
            self._draw_select(c)
        elif name == "settings":
            self._draw_settings(c)
        elif name == "level" and self.level is not None:
            self.level.draw(c)
        elif name == "tower" and self.tower is not None:
            self.tower.draw(c)
        elif name == "ending" and self.ending is not None:
            self.ending.draw(c)
        elif name == "pause":
            self._draw_pause(c)
        elif name == "gameover":
            self._draw_gameover(c)
        elif name == "complete":
            self._draw_complete(c)
        else:
            c.fill((10, 6, 24))
        if self.toast_t > 0 and self.toast:
            self._draw_toast(c)
        if self.switch_t > 0:
            veil = pygame.Surface((W, H))
            veil.fill((4, 2, 12))
            veil.set_alpha(int(255 * self.switch_t / C.SCREEN_FADE_TIME))
            c.blit(veil, (0, 0))
        self._present()

    def _present(self):
        ww, wh = self.window.get_size()
        k = min(ww / W, wh / H)
        size = (int(W * k), int(H * k))
        scaled = pygame.transform.smoothscale(self.canvas, size) if k != 1 else self.canvas
        self.window.fill((0, 0, 0))
        self.window.blit(scaled, ((ww - size[0]) // 2, (wh - size[1]) // 2))

    def _draw_toast(self, c):
        text(c, self.fonts, self.toast, (W // 2, H - 26), size=24, color=C.GOLD, anchor="midbottom")

    def _hover_glow(self, c, screen):
        """Hover: a soft gold glow that follows the button's own box (no hard frame)."""
        for b in self.boxes[screen].buttons.values():
            if b.hover and b.enabled:
                x, y, w, h = b.box
                for grow, alpha in ((14, 18), (9, 30), (5, 46)):
                    glow = pygame.Surface((w + grow * 2, h + grow * 2), pygame.SRCALPHA)
                    pygame.draw.rect(glow, (*C.GOLD, alpha), glow.get_rect(), border_radius=16 + grow)
                    c.blit(glow, (x - grow, y - grow))

    def _draw_menu(self, c):
        has_save = self._continue_available()
        self.boxes["menu"].set_enabled("continue", has_save)
        c.blit(self.images.load("interfaces/main_menu.png"), (0, 0))
        if not has_save:
            x, y, w, h = MENU_BOXES["continue"]
            veil = pygame.Surface((w, h), pygame.SRCALPHA)
            veil.fill((8, 6, 16, 120))
            c.blit(veil, (x, y))
        self._hover_glow(c, "menu")

    def _draw_select(self, c):
        self.select_view.draw(c, self.progress)

    def _draw_settings(self, c):
        c.blit(self.images.load("ui/settings.png"), (0, 0))
        self._hover_glow(c, "settings")
        s = self.settings_sliders
        if s:
            s["music"].draw(c, self.images, self.fonts, (1150, 257))
            s["sfx"].draw(c, self.images, self.fonts, (1150, 319))

    def _draw_pause(self, c):
        c.blit(self.images.load("ui/pause.png"), (0, 0))
        self._hover_glow(c, "pause")

    def _draw_gameover(self, c):
        c.blit(self.images.load("ui/game_over.png"), (0, 0))
        self._hover_glow(c, "gameover")

    def _draw_complete(self, c):
        self.complete_view.draw(c, self.completed_level, self.progress)


def _with_pos(event, pos):
    """pygame events are immutable-ish: rebuild the same event type with a canvas position."""
    d = dict(event.__dict__)
    d["pos"] = pos
    return pygame.event.Event(event.type, d)
