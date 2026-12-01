"""キャラクター（オリジナル）。表情・口の形・まばたき・手のポーズごとに絵を作ってキャッシュする。

もちぽよ   … おもちのような白いいきもの。頭に双葉。のんびり・食いしん坊・泣き虫。
ふてにゃん … ずんぐりした茶トラねこ。半目・片まゆ・ほっぺにばんそうこう。かわいいけど、にくらしい。

口の形は a / i / u / e / o / n（閉じ）。声の母音に合わせて口パクに使う。
"""
from __future__ import annotations

import math
from functools import lru_cache

from PIL import Image

from .art import Canvas, Part, darker, draw_part

SPRITE = 1200  # 描画サイズ（あとで縮小）

MOUTHS = ("n", "a", "i", "u", "e", "o")

# ------------------------------------------------------------------ 共通パーツ
MOUTH_IN = (200, 85, 100)
TONGUE = (255, 140, 150)


def mouth(c: Canvas, cx, cy, shape: str, scale=1.0, line=(90, 50, 55), smile=True):
    """口。n は ω 型（ねこ）か にっこり線、それ以外は開いた口。"""
    s = scale
    if shape == "n":
        m = c.mask()
        if smile:
            c.arc(m, cx - 16 * s, cy, 16 * s, 13 * s, 10, 170, 7 * s)
            c.arc(m, cx + 16 * s, cy, 16 * s, 13 * s, 10, 170, 7 * s)
        else:
            c.stroke(m, [(cx - 20 * s, cy + 6 * s), (cx + 20 * s, cy + 6 * s)], 7 * s)
        c.paint(m, line)
        return
    size = {"a": (30, 30), "i": (32, 12), "u": (14, 16), "e": (28, 20), "o": (20, 26)}[shape]
    rx, ry = size[0] * s, size[1] * s
    m = c.ellipse(c.mask(), cx, cy + ry * 0.4, rx, ry)
    c.paint(c.expand(m, 6 * s), line)
    c.paint(m, MOUTH_IN)
    if shape in ("a", "o", "e"):
        t = c.ellipse(c.mask(), cx, cy + ry * 1.0, rx * 0.65, ry * 0.45)
        from PIL import ImageChops
        c.paint(ImageChops.multiply(t, m), TONGUE)


def eye(c: Canvas, cx, cy, kind: str, s=1.0, iris=(70, 45, 50), line=(70, 45, 50), look=(0, 0)):
    lx, ly = look[0] * 8 * s, look[1] * 6 * s
    if kind in ("closed", "happy"):
        m = c.mask()
        c.arc(m, cx, cy + 8 * s, 26 * s, 18 * s, 200, 340, 9 * s)
        c.paint(m, line)
        return
    if kind == "sad":
        m = c.mask()
        c.arc(m, cx, cy - 6 * s, 26 * s, 18 * s, 20, 160, 9 * s)
        c.paint(m, line)
        return
    if kind == "shock":
        m = c.ellipse(c.mask(), cx, cy, 30 * s, 36 * s)
        c.paint(c.expand(m, 6 * s), line)
        c.paint(m, (255, 255, 255))
        c.paint(c.ellipse(c.mask(), cx + lx, cy + ly, 8 * s, 8 * s), iris)
        return
    # ふつうの目: 縦長の黒目＋グラデ＋2つのハイライト（キラキラ）
    m = c.ellipse(c.mask(), cx + lx, cy + ly, 22 * s, 30 * s)
    c.gradient(m, (110, 75, 80), (35, 20, 25), center=(0.5, 0.85))
    c.glow(m, cx + lx, cy + ly + 18 * s, 14 * s, 8 * s, (190, 140, 150), blur=6, opacity=0.8)
    c.paint(c.ellipse(c.mask(), cx + lx + 7 * s, cy + ly - 11 * s, 9 * s, 11 * s), (255, 255, 255))
    c.paint(c.ellipse(c.mask(), cx + lx - 8 * s, cy + ly + 10 * s, 4 * s, 4 * s), (255, 255, 255))
    if kind == "sparkle":
        star = [(cx + lx + 9 * s * math.cos(a) * (1 if i % 2 == 0 else 0.4),
                 cy + ly - 2 * s + 9 * s * math.sin(a) * (1 if i % 2 == 0 else 0.4))
                for i, a in enumerate([j * math.pi / 4 - math.pi / 2 for j in range(8)])]
        c.paint(c.poly(c.mask(), star), (255, 255, 230))


def tear_marks(c: Canvas, cx, cy, s=1.0):
    for dx in (-1, 1):
        m = c.mask()
        c.stroke(m, [(cx + dx * 58 * s, cy + 22 * s), (cx + dx * 62 * s, cy + 95 * s)], 16 * s)
        c.paint(m, (130, 200, 255), 0.85)


# ------------------------------------------------------------------ もちぽよ
MOCHI_L, MOCHI_S, MOCHI_LINE = (255, 255, 252), (236, 224, 228), (150, 110, 115)
LEAF_L, LEAF_S = (170, 225, 120), (95, 165, 85)


@lru_cache(maxsize=256)
def mochipoyo(expr: str = "normal", mouth_shape: str = "n", blink: bool = False, arms: str = "down",
              shadow: bool = True) -> Image.Image:
    """expr: normal / happy / sparkle / shock / cry / angry / sad / sleepy
    arms: down / up（ばんざい） / mouth（口に手） / point（指さし）"""
    c = Canvas(SPRITE)
    body = c.ellipse(c.mask(), 500, 600, 300, 240)
    if shadow:
        c.drop_shadow(c.ellipse(c.mask(), 500, 840, 260, 40), dy=0, blur=20, opacity=0.35)

    # 双葉
    stem = c.stroke(c.mask(), [(510, 372), (515, 300)], 16)
    draw_part(c, Part(stem, (130, 190, 100), (90, 150, 80), darker(LEAF_S), 7, shadow=False))
    for pts, hl in (([(515, 305), (440, 250), (410, 290), (470, 320)], (450, 280, 20, 10)),
                    ([(515, 300), (590, 230), (630, 270), (560, 315)], (585, 260, 22, 10))):
        leaf = c.poly(c.mask(), pts)
        leaf = c.expand(leaf, 14)
        draw_part(c, Part(leaf, LEAF_L, LEAF_S, darker(LEAF_S), 7, highlight=hl))

    # 手（ポーズ別）。からだの後ろに来るものは先に描く
    hands = {"down": [(225, 700), (775, 700)], "up": [(175, 470), (825, 470)],
             "mouth": [(420, 690), (580, 690)], "point": [(225, 700), (830, 560)]}[arms]
    behind = False
    def draw_hands():
        for hx, hy in hands:
            h = c.ellipse(c.mask(), hx, hy, 58, 46)
            draw_part(c, Part(h, MOCHI_L, MOCHI_S, MOCHI_LINE, 8, highlight=(hx - 15, hy - 15, 25, 15)))
    if behind:
        draw_hands()
    draw_part(c, Part(body, MOCHI_L, MOCHI_S, MOCHI_LINE, 10, highlight=(390, 450, 120, 60)))
    # おもちのつや
    c.glow(body, 620, 430, 40, 18, opacity=0.9)
    if not behind:
        draw_hands()

    # 顔
    ex, ey = 390, 590
    eyes = {"normal": "open", "happy": "happy", "sparkle": "sparkle", "shock": "shock", "cry": "closed",
            "angry": "open", "sad": "sad", "sleepy": "closed"}[expr]
    if blink and eyes in ("open", "sparkle"):
        eyes = "closed"
    for x in (ex, 1000 - ex):
        eye(c, x, ey, eyes, 1.25)
    # ほっぺ
    for x in (300, 700):
        c.glow(body, x, 665, 55, 30, (255, 150, 160), blur=14, opacity=0.75 if expr != "angry" else 1.0)
    if expr == "angry":  # ぷくっ＋怒りマーク
        m = c.mask()
        c.arc(m, 760, 400, 26, 26, 200, 290, 9)
        c.arc(m, 800, 400, 26, 26, 250, 340, 9)
        c.arc(m, 760, 440, 26, 26, 30, 120, 9)
        c.arc(m, 800, 440, 26, 26, 60, 150, 9)
        c.paint(m, (235, 80, 90))
        for x in (ex, 1000 - ex):  # つりまゆ
            mm = c.mask()
            d = 1 if x < 500 else -1
            c.stroke(mm, [(x - 30 * d, ey - 70), (x + 30 * d, ey - 45)], 10)
            c.paint(mm, MOCHI_LINE)
    if expr == "cry":
        tear_marks(c, 500, 590, 1.6)
    if expr == "sleepy":
        m = c.mask()
        c.stroke(m, [(700, 330), (760, 330), (700, 390), (760, 390)], 10)
        c.paint(m, (120, 140, 200))
    mouth(c, 500, 670, mouth_shape if expr != "shock" or mouth_shape != "n" else "o", 1.2,
          smile=expr not in ("sad", "cry", "angry"))
    return c.img


# ------------------------------------------------------------------ ふてにゃん
NEKO_L, NEKO_S, NEKO_LINE = (255, 196, 130), (230, 140, 80), (140, 75, 45)
BELLY_L, BELLY_S = (255, 245, 225), (245, 215, 185)
STRIPE = (215, 120, 60)


@lru_cache(maxsize=256)
def futenyan(expr: str = "smug", mouth_shape: str = "n", blink: bool = False, arms: str = "down",
             tail: int | None = 0, shadow: bool = True) -> Image.Image:
    """expr: smug / normal / grin（にやり）/ annoyed / surprised / bliss / laugh
    arms: down / reach（手を伸ばす）/ cross（うで組み）/ wave
    tail: しっぽの角度（-2〜2）。None なら描かない（futenyan_tail を別に回転させて重ねる用）"""
    c = Canvas(SPRITE)
    if shadow:
        c.drop_shadow(c.ellipse(c.mask(), 500, 900, 290, 40), dy=0, blur=20, opacity=0.35)
    if tail is not None:
        _tail(c, tail)
    _neko_body(c, expr, mouth_shape, blink, arms)
    return c.img


TAIL_PIVOT = (720, 820)  # しっぽの付け根（0〜1000の座標）


@lru_cache(maxsize=4)
def futenyan_tail() -> Image.Image:
    """しっぽだけの絵。付け根 TAIL_PIVOT を中心に回して使う。"""
    c = Canvas(SPRITE)
    _tail(c, 0)
    return c.img


def _tail(c: Canvas, tail: float):
    from PIL import ImageChops
    w = tail * 35
    tl = c.stroke(c.mask(), [(720, 820), (830, 740), (860 + w * 0.3, 620), (830 + w, 520)], 70)
    draw_part(c, Part(tl, NEKO_L, NEKO_S, NEKO_LINE, 9, highlight=(820, 640, 20, 60)))
    for y in (600, 680):
        m = c.stroke(c.mask(), [(825 + w * 0.5, y), (880 + w * 0.5, y + 10)], 16)
        from PIL import ImageChops
        c.paint(ImageChops.multiply(m, tl), STRIPE)


def _neko_body(c: Canvas, expr, mouth_shape, blink, arms):
    from PIL import ImageChops
    # からだ
    body = c.ellipse(c.mask(), 500, 740, 280, 200)
    draw_part(c, Part(body, NEKO_L, NEKO_S, NEKO_LINE, 10, highlight=(400, 640, 90, 40)))
    belly = c.ellipse(c.mask(), 500, 780, 160, 130)
    draw_part(c, Part(belly, BELLY_L, BELLY_S, None, shadow=False))

    # 足
    for x in (370, 630):
        f = c.ellipse(c.mask(), x, 905, 80, 45)
        draw_part(c, Part(f, NEKO_L, NEKO_S, NEKO_LINE, 8, shadow=False))
        for dx in (-22, 22):
            m = c.mask()
            c.stroke(m, [(x + dx, 880), (x + dx, 905)], 6)
            c.paint(m, NEKO_LINE)

    # 耳
    for d in (-1, 1):
        ear = c.poly(c.mask(), [(500 + d * 110, 260), (500 + d * 250, 120), (500 + d * 270, 330)])
        ear = c.expand(ear, 18)
        draw_part(c, Part(ear, NEKO_L, NEKO_S, NEKO_LINE, 10))
        inner = c.poly(c.mask(), [(500 + d * 150, 260), (500 + d * 235, 175), (500 + d * 245, 300)])
        c.paint(c.expand(inner, 10), (255, 175, 170))

    # 頭
    head = c.ellipse(c.mask(), 500, 420, 290, 215)
    draw_part(c, Part(head, NEKO_L, NEKO_S, NEKO_LINE, 10, highlight=(380, 300, 110, 50)))
    from PIL import ImageChops
    for dx in (-55, 0, 55):
        m = c.stroke(c.mask(), [(500 + dx, 210), (500 + dx * 0.8, 275)], 22)
        c.paint(ImageChops.multiply(m, head), STRIPE)
    for d in (-1, 1):
        m = c.stroke(c.mask(), [(500 + d * 290, 400), (500 + d * 230, 410)], 16)
        c.paint(ImageChops.multiply(m, head), STRIPE)
    muzzle = c.ellipse(c.mask(), 500, 500, 115, 70)
    c.paint(muzzle, BELLY_L, 0.85)

    # 目
    ex, ey = 385, 405
    kind = {"smug": "half", "normal": "open", "grin": "half", "annoyed": "flat", "surprised": "shock",
            "bliss": "happy", "laugh": "happy"}[expr]
    if blink and kind in ("open", "half", "flat"):
        kind = "closed"
    for i, x in enumerate((ex, 1000 - ex)):
        if kind in ("half", "flat"):
            # 半目: 白目＋黒目、上まぶたで半分かくす
            m = c.ellipse(c.mask(), x, ey, 42, 30)
            c.paint(c.expand(m, 7), NEKO_LINE)
            c.paint(m, (255, 255, 250))
            pupil = c.ellipse(c.mask(), x - 6, ey + 6, 16, 20)
            c.paint(ImageChops.multiply(pupil, m), (60, 40, 35))
            c.paint(ImageChops.multiply(c.ellipse(c.mask(), x - 1, ey - 2, 5, 5), m), (255, 255, 255))
            lid_y = ey - 2 if kind == "half" else ey + 4
            lid = c.poly(c.mask(), [(x - 60, ey - 60), (x + 60, ey - 60), (x + 60, lid_y), (x - 60, lid_y)])
            c.paint(ImageChops.multiply(lid, c.expand(m, 7)), NEKO_S)
            ln = c.stroke(c.mask(), [(x - 46, lid_y), (x + 46, lid_y)], 10)
            c.paint(ln, NEKO_LINE)
        else:
            eye(c, x, ey, {"open": "open", "shock": "shock", "happy": "happy", "closed": "closed"}[kind], 1.3,
                line=NEKO_LINE)
        # まゆ: smug/grin は右だけ上げる（にくらしさの決め手）
        b = c.mask()
        if expr in ("smug", "grin"):
            up = 30 if i == 1 else 0
            c.stroke(b, [(x - 36, ey - 62 - up), (x + 36, ey - 56 - up * 0.4)], 11)
        elif expr == "annoyed":
            d = 1 if i == 0 else -1
            c.stroke(b, [(x - 36 * d, ey - 70), (x + 36 * d, ey - 52)], 11)
        else:
            c.stroke(b, [(x - 30, ey - 66), (x + 30, ey - 66)], 10)
        c.paint(b, NEKO_LINE)

    # はな・ひげ
    c.paint(c.poly(c.mask(), [(482, 462), (518, 462), (500, 482)]), (225, 110, 120))
    for d in (-1, 1):
        for k in (-1, 0, 1):
            m = c.stroke(c.mask(), [(500 + d * 150, 495 + k * 14), (500 + d * 260, 480 + k * 30)], 5)
            c.paint(m, NEKO_LINE)
    # 口
    if expr in ("grin", "laugh") and mouth_shape == "n":
        m = c.mask()
        c.arc(m, 500, 500, 60, 40, 15, 165, 8)
        c.paint(m, NEKO_LINE)
    else:
        mouth(c, 500, 505, mouth_shape, 1.15, line=NEKO_LINE, smile=expr != "annoyed")
    # ほっぺ・ばんそうこう
    for x in (300, 700):
        c.glow(head, x, 500, 45, 24, (255, 140, 130), blur=12, opacity=0.55)
    band = c.poly(c.mask(), [(640, 470), (735, 430), (755, 470), (660, 512)])
    c.paint(c.expand(band, 6), NEKO_LINE)
    c.paint(band, (250, 225, 190))
    c.paint(c.poly(c.mask(), [(677, 462), (717, 446), (724, 462), (684, 478)]), (235, 200, 160))

    # 手
    paws = {"down": [(330, 790), (670, 790)], "reach": [(160, 640), (670, 790)],
            "cross": [(560, 690), (440, 700)], "wave": [(330, 790), (800, 470)]}[arms]
    for i, (px, py) in enumerate(paws):
        shoulder = (380 if i == 0 else 620, 650)
        if (px, py) not in ((330, 790), (670, 790)):
            arm = c.stroke(c.mask(), [shoulder, (px, py)], 90)
            draw_part(c, Part(arm, NEKO_L, NEKO_S, NEKO_LINE, 9, shadow=False))
        p = c.ellipse(c.mask(), px, py, 62, 52)
        draw_part(c, Part(p, NEKO_L, NEKO_S, NEKO_LINE, 9, highlight=(px - 15, py - 18, 25, 14)))
        for dx in (-20, 0, 20):
            m = c.stroke(c.mask(), [(px + dx, py + 20), (px + dx, py + 38)], 6)
            c.paint(m, NEKO_LINE)


CHARACTERS = {"もちぽよ": mochipoyo, "ふてにゃん": futenyan}
