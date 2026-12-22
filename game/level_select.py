"""Level map and unlock states."""
from __future__ import annotations

LEVEL_IDS = ("level01", "level02", "level03")
TITLES = ("Broken Crossing", "The Flooded Station", "The Power Tower")

SOURCE_SIZE = (1672, 941)
LOGICAL_SIZE = (1280, 720)
def point(x, y):
    return round(x * LOGICAL_SIZE[0] / SOURCE_SIZE[0]), round(y * LOGICAL_SIZE[1] / SOURCE_SIZE[1])
def box(x, y, w, h):
    left, top = point(x, y)
    right, bottom = point(x+w, y+h)
    return left, top, right-left, bottom-top
SELECT_BOXES = {
    "level01": box(445, 557, 277, 123),
    "level02": box(836, 485, 288, 125),
    "level03": box(1285, 557, 283, 123),
    "settings_gear": box(1306, 815, 292, 68),
    "back": box(106, 815, 259, 68),
}
CENTERS = tuple(point(x,y) for x,y in ((581,593),(978,523),(1423,593)))
COUNTER_CENTER = point(1490,99)
KEY_ART = (
    "objects/key_gold.png",
    "level02/objects/blue_key.png",
    "level03/objects/purple_key.png",
)

def can_play(progress, level_id):
    """A key pickup alone is not a win."""
    if level_id not in LEVEL_IDS:
        return False
    return all(progress.is_completed(lv) for lv in LEVEL_IDS[:LEVEL_IDS.index(level_id)])

def state_for(progress, level_id):
    if not can_play(progress, level_id):
        return "LOCKED"
    return "REPLAY" if progress.is_completed(level_id) else "PLAY"

def done_count(progress):
    return sum(progress.is_completed(lv) for lv in LEVEL_IDS)

def locked_message(progress, level_id):
    for previous in LEVEL_IDS[:LEVEL_IDS.index(level_id)]:
        if not progress.is_completed(previous):
            return "Complete " + TITLES[LEVEL_IDS.index(previous)] + " first."
    return ""

def sync_buttons(boxes, progress):
    for lv in LEVEL_IDS:
        enabled = can_play(progress, lv)
        boxes.set_enabled(lv, enabled)
        if not enabled:
            boxes.buttons[lv].hover = False

def _lock(pg, canvas, cx, cy):
    """Warm gold padlock: no permanent state drawn into the artwork."""
    gold, mid, dark = (255,217,146),(203,148,68),(38,24,35)
    pg.draw.circle(canvas, (110,68,38), (cx,cy-5), 9, 4)
    pg.draw.circle(canvas, gold, (cx,cy-6), 8, 3)
    pg.draw.rect(canvas, (121,79,40), (cx-12,cy-3,24,18), border_radius=5)
    pg.draw.rect(canvas, mid, (cx-11,cy-4,22,17), border_radius=4)
    pg.draw.rect(canvas, gold, (cx-11,cy-4,22,17), width=1, border_radius=4)
    pg.draw.line(canvas, (255,235,182), (cx-7,cy-2),(cx+7,cy-2),1)
    pg.draw.circle(canvas, dark,(cx,cy+3), 3)
    pg.draw.rect(canvas,dark,(cx-1,cy+3,3,6),border_radius=1)

def _halo(pg, canvas, cx, cy, hovered):

    layer=pg.Surface((96,96),pg.SRCALPHA)
    for r in range(36,24,-1):
        a=round((36-r)* (5 if hovered else 2))
        pg.draw.circle(layer,(255,190,90,a),(48,48),r,2)
    canvas.blit(layer,(cx-48,cy-48))


class LevelSelectView:
    def __init__(self, images, fonts, boxes):
        self.images = images
        self.fonts = fonts
        self.boxes = boxes

    def draw(self, canvas, progress):
        images, fonts, boxes = self.images, self.fonts, self.boxes
        import pygame
        from .ui import text
        canvas.blit(images.load("ui/select_map_final.png", LOGICAL_SIZE),(0,0))

        lx,ly,lw,lh=box(696,-34,280,210)
        canvas.blit(images.load("ui/logo.png",(lw,lh)),(lx,ly))
        sync_buttons(boxes, progress)
        gold = (255,218,151)
        for i, lv in enumerate(LEVEL_IDS):
            cx, cy = CENTERS[i]
            state = state_for(progress,lv)
            hovered = boxes.buttons[lv].hover
            if state == "LOCKED":
                _lock(pygame,canvas,cx,cy)
            elif state == "REPLAY":
                if hovered:
                    _halo(pygame,canvas,cx,cy,True)
                sprite,pos = images.fit(KEY_ART[i],(cx-17,cy-18,34,36))
                canvas.blit(sprite,pos)
                pygame.draw.lines(canvas,gold,False,[(cx+10,cy+12),(cx+14,cy+16),(cx+21,cy+8)],2)
            else:
                _halo(pygame,canvas,cx,cy,hovered)
                color=(255,242,194) if hovered else gold
                pygame.draw.polygon(canvas,(117,71,35),[(cx-8,cy-11),(cx-8,cy+14),(cx+14,cy+2)])
                pygame.draw.polygon(canvas,color,[(cx-9,cy-12),(cx-9,cy+12),(cx+13,cy)])
                pygame.draw.line(canvas,(255,247,213),(cx-8,cy-10),(cx+9,cy),1)
            if hovered and state != "LOCKED":

                x,y,w,h=SELECT_BOXES[lv]
                text(canvas,fonts,"Replay" if state=="REPLAY" else "Play",(cx,y+h+12),size=18,color=gold)
        text(canvas,fonts,f"{progress.key_count} / 3",COUNTER_CENTER,size=25,color=gold,style="bold")

        for name in ("back","settings_gear"):
            if boxes.buttons[name].hover:
                x,y,w,h=SELECT_BOXES[name]
                pygame.draw.line(canvas,gold,(x+36,y+h-4),(x+w-36,y+h-4),2)
