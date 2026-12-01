"""ショートアニメ 第1話「さいごのいちご」を作る（縦型 1080x1920・約30秒・効果音とBGMつき）。

キャラクター（オリジナル）
  もちぽよ … おもちのようにまるい白いいきもの。頭に小さな芽。のんびり・食いしん坊。
  ふてにゃん … ずんぐりしたオレンジのねこ。半目・ほっぺにばんそうこう。かわいいけど、にくらしい。

使い方: python anime/ep01.py [出力先.mp4]
必要なもの: Python（Pillow, numpy）と ffmpeg
"""
from __future__ import annotations

import math
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920          # 出力サイズ
SS = 4 / 3                 # 描画は1440x2560で行い、縮小してなめらかにする
FPS = 30
DUR = 30.0
FONT = "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"
SR = 44100

INK = (70, 52, 48)
BG_TOP, BG_BOT = (255, 236, 226), (255, 214, 214)
MOCHI = (255, 253, 248)
CHEEK = (255, 170, 170)
NEKO = (247, 168, 92)
NEKO_D = (222, 132, 62)
TABLE = (214, 160, 112)


# ---------------------------------------------------------------- 小道具
def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def back(t: float) -> float:
    """少し行きすぎて戻る（ぽよん感）。"""
    t = max(0.0, min(1.0, t))
    c = 1.9
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


def seg(t: float, a: float, b: float) -> float:
    return max(0.0, min(1.0, (t - a) / (b - a)))


class Pen:
    """1080x1920 の座標で書くと、内部の大きいキャンバスに描く。"""

    def __init__(self, img: Image.Image):
        self.d = ImageDraw.Draw(img)

    @staticmethod
    def s(v):
        return v * SS

    def ellipse(self, cx, cy, rx, ry, fill=None, outline=INK, width=7):
        s = self.s
        self.d.ellipse([s(cx - rx), s(cy - ry), s(cx + rx), s(cy + ry)], fill=fill,
                       outline=outline, width=int(s(width)) if outline else 0)

    def rect(self, x0, y0, x1, y1, fill, outline=INK, width=7, r=0):
        s = self.s
        self.d.rounded_rectangle([s(x0), s(y0), s(x1), s(y1)], radius=s(r), fill=fill,
                                 outline=outline, width=int(s(width)) if outline else 0)

    def line(self, pts, fill=INK, width=7):
        self.d.line([(self.s(x), self.s(y)) for x, y in pts], fill=fill, width=int(self.s(width)), joint="curve")
        for x, y in (pts[0], pts[-1]):
            r = width / 2
            self.ellipse(x, y, r, r, fill=fill, outline=None)

    def arc(self, cx, cy, rx, ry, start, end, width=7, fill=INK):
        s = self.s
        self.d.arc([s(cx - rx), s(cy - ry), s(cx + rx), s(cy + ry)], start, end, fill=fill, width=int(s(width)))

    def poly(self, pts, fill, outline=INK, width=7):
        self.d.polygon([(self.s(x), self.s(y)) for x, y in pts], fill=fill)
        if outline:
            self.line(list(pts) + [pts[0]], outline, width)

    def text(self, x, y, txt, size, fill=INK, anchor="mm", stroke=0, stroke_fill=(255, 255, 255)):
        if self.s(size) < 2:
            return
        f = ImageFont.truetype(FONT, int(self.s(size)))
        self.d.text((self.s(x), self.s(y)), txt, font=f, fill=fill, anchor=anchor,
                    stroke_width=int(self.s(stroke)), stroke_fill=stroke_fill, align="center", spacing=int(self.s(10)))


def background(img: Image.Image):
    grad = np.linspace(0, 1, img.height)[:, None, None]
    top, bot = np.array(BG_TOP), np.array(BG_BOT)
    arr = (top * (1 - grad) + bot * grad).astype(np.uint8)
    img.paste(Image.fromarray(np.repeat(arr, img.width, axis=1)))


def dots(p: Pen, t: float):
    """背景の水玉（ゆっくり動く）。"""
    for i in range(14):
        x = (i * 173 + t * 20) % 1180 - 50
        y = (i * 311) % 1500 + 80
        p.ellipse(x, y, 16, 16, fill=(255, 246, 240), outline=None)


def bubble(p: Pen, x, y, txt, size=64, tail=(0, 1), pop=1.0, w=None):
    if pop <= 0:
        return
    sc = back(pop)
    lines = txt.split("\n")
    bw = (w or max(len(l) for l in lines) * size + 90) * sc
    bh = (len(lines) * size * 1.25 + 70) * sc
    tx, ty = x + tail[0] * 40, y + bh / 2 + 50 * tail[1]
    p.poly([(x - 30, y + bh / 2 - 10), (x + 30, y + bh / 2 - 10), (tx, ty)], fill=(255, 255, 255))
    p.rect(x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2, fill=(255, 255, 255), r=50 * sc)
    p.poly([(x - 24, y + bh / 2 - 14), (x + 24, y + bh / 2 - 14), (tx, ty - 14)], fill=(255, 255, 255), outline=None)
    if sc > 0.6:
        p.text(x, y, txt, size * sc)


# ---------------------------------------------------------------- キャラ
def mochipoyo(p: Pen, cx, cy, t, mood="happy", squash=0.0, look=0.0, chew=0.0):
    """もちぽよ。squash>0 でつぶれる、look で目線（-1左〜1右）。"""
    rx, ry = 190 * (1 + squash * 0.25), 150 * (1 - squash * 0.25)
    cy = cy + 150 - ry
    # 影
    p.ellipse(cx, cy + ry + 8, rx * 0.9, 22, fill=(240, 190, 185), outline=None)
    # 芽
    sx, sy = cx + 10, cy - ry + 6
    sway = math.sin(t * 3) * 6
    p.line([(sx, sy), (sx + sway, sy - 50)], fill=(110, 170, 90), width=9)
    p.ellipse(sx + sway - 26, sy - 58, 26, 14, fill=(150, 210, 120), outline=(90, 140, 70), width=5)
    p.ellipse(sx + sway + 24, sy - 66, 24, 13, fill=(150, 210, 120), outline=(90, 140, 70), width=5)
    # からだ
    p.ellipse(cx, cy, rx, ry, fill=MOCHI)
    # 手
    p.ellipse(cx - rx + 10, cy + 40, 34, 26, fill=MOCHI, width=6)
    p.ellipse(cx + rx - 10, cy + 40, 34, 26, fill=MOCHI, width=6)
    ex = look * 18
    # ほっぺ
    p.ellipse(cx - 105 + ex, cy + 30, 34, 20, fill=CHEEK, outline=None)
    p.ellipse(cx + 105 + ex, cy + 30, 34, 20, fill=CHEEK, outline=None)
    if mood == "shock":
        for s in (-1, 1):
            p.ellipse(cx + s * 62 + ex, cy - 20, 34, 40, fill=(255, 255, 255), width=6)
            p.ellipse(cx + s * 62 + ex, cy - 20, 9, 9, fill=INK, outline=None)
        p.ellipse(cx + ex, cy + 60, 22, 30, fill=(150, 70, 70), width=6)
    elif mood == "cry":
        for s in (-1, 1):
            p.arc(cx + s * 62 + ex, cy - 10, 26, 18, 200, 340, width=8)
            # なみだ
            drop = (t * 2.5 + (0.5 if s > 0 else 0)) % 1
            p.ellipse(cx + s * 70 + ex, cy + 10 + drop * 120, 12, 18, fill=(140, 200, 255), outline=None)
        p.arc(cx + ex, cy + 80, 30, 22, 200, 340, width=7)
    else:
        blink = (t % 3.1) < 0.12
        for s in (-1, 1):
            if blink or mood == "bliss":
                p.arc(cx + s * 62 + ex, cy - 5, 22, 16, 200, 340, width=8)
            else:
                p.ellipse(cx + s * 62 + ex, cy - 15, 19, 25, fill=INK, outline=None)
                p.ellipse(cx + s * 62 + ex + 6, cy - 25, 7, 8, fill=(255, 255, 255), outline=None)
        if chew > 0:
            mw = 16 + 10 * abs(math.sin(chew * math.pi * 6))
            p.ellipse(cx + ex, cy + 45, mw, 12, fill=(150, 70, 70), width=5)
        else:
            p.arc(cx - 14 + ex, cy + 30, 14, 14, 20, 160, width=6)
            p.arc(cx + 14 + ex, cy + 30, 14, 14, 20, 160, width=6)


def futenyan(p: Pen, cx, cy, t, mood="smug", paw=None, chew=0.0):
    """ふてにゃん。paw=(x,y) で手を伸ばす。"""
    # しっぽ
    wag = math.sin(t * 4) * 30
    p.line([(cx + 150, cy + 120), (cx + 230, cy + 40 + wag), (cx + 240, cy - 40 + wag)], fill=INK, width=44)
    p.line([(cx + 150, cy + 120), (cx + 230, cy + 40 + wag), (cx + 240, cy - 40 + wag)], fill=NEKO, width=30)
    # からだ
    p.ellipse(cx, cy + 70, 180, 140, fill=NEKO)
    p.ellipse(cx, cy + 90, 100, 80, fill=(255, 230, 200), outline=None)
    # 耳
    for s in (-1, 1):
        p.poly([(cx + s * 70, cy - 150), (cx + s * 150, cy - 250), (cx + s * 165, cy - 110)], fill=NEKO)
        p.poly([(cx + s * 95, cy - 160), (cx + s * 145, cy - 220), (cx + s * 150, cy - 140)], fill=(255, 190, 170), outline=None)
    # 頭
    p.ellipse(cx, cy - 60, 175, 140, fill=NEKO)
    # しま
    for dx in (-35, 0, 35):
        p.line([(cx + dx, cy - 195), (cx + dx * 0.8, cy - 160)], fill=NEKO_D, width=12)
    # 目（半目＝にくらしい）
    for s in (-1, 1):
        ex, ey = cx + s * 65, cy - 70
        if mood == "smug":
            p.ellipse(ex, ey, 30, 22, fill=(255, 255, 255), width=6)
            p.ellipse(ex - 6, ey + 6, 11, 11, fill=INK, outline=None)
            p.rect(ex - 36, ey - 26, ex + 36, ey - 2, fill=NEKO, outline=None)
            p.line([(ex - 32, ey - 2), (ex + 32, ey - 2)], width=7)
            # まゆ（片方だけ上げる）
            p.line([(ex - 26, ey - 42 - (12 if s > 0 else 0)), (ex + 26, ey - 36 - (s > 0) * 22)], width=7)
        else:  # bliss
            p.arc(ex, ey, 24, 16, 200, 340, width=8)
    # 口 ω
    my = cy - 15
    if chew > 0:
        mw = 14 + 10 * abs(math.sin(chew * math.pi * 6))
        p.ellipse(cx, my + 8, mw, 10, fill=(150, 70, 70), width=5)
    else:
        p.arc(cx - 15, my, 15, 13, 10, 170, width=6)
        p.arc(cx + 15, my, 15, 13, 10, 170, width=6)
    p.ellipse(cx, my - 18, 10, 7, fill=(230, 110, 110), outline=None)
    # ひげ
    for s in (-1, 1):
        for k in (-1, 1):
            p.line([(cx + s * 110, my - 10 + k * 8), (cx + s * 190, my - 20 + k * 20)], width=4)
    # ほっぺのばんそうこう
    bx, by = cx + 110, cy - 20
    p.poly([(bx - 34, by - 2), (bx + 20, by - 26), (bx + 34, by + 2), (bx - 20, by + 26)], fill=(250, 220, 180), width=4)
    # 手
    if paw:
        px, py = paw
        p.line([(cx - 130, cy + 40), (px, py)], fill=INK, width=64)
        p.line([(cx - 130, cy + 40), (px, py)], fill=NEKO, width=50)
        p.ellipse(px, py, 38, 32, fill=(255, 235, 215), width=6)
    else:
        p.ellipse(cx - 110, cy + 150, 46, 32, fill=NEKO, width=6)
    p.ellipse(cx + 110, cy + 150, 46, 32, fill=NEKO, width=6)


def cake(p: Pen, cx, cy, left=1.0, berry=True, berry_pos=None):
    """ショートケーキ。left=残りの量（0〜1）。"""
    p.ellipse(cx, cy + 70, 170, 34, fill=(255, 255, 255), width=6)  # お皿
    if left > 0.02:
        w = 140 * left
        p.rect(cx - w, cy - 10, cx + w * 0.2 + 10, cy + 70, fill=(255, 238, 190), r=10)
        p.rect(cx - w, cy - 30, cx + w * 0.2 + 10, cy - 5, fill=(255, 255, 255), r=10)
        p.rect(cx - w + 6, cy + 22, cx + w * 0.2 + 4, cy + 34, fill=(255, 140, 150), outline=None)
    if berry:
        bx, by = berry_pos or (cx - 20, cy - 60)
        p.poly([(bx - 34, by - 18), (bx + 34, by - 18), (bx, by + 40)], fill=(240, 70, 90), width=6)
        p.ellipse(bx, by - 18, 34, 18, fill=(240, 70, 90), outline=None)
        p.poly([(bx - 22, by - 26), (bx, by - 46), (bx + 22, by - 26), (bx, by - 18)], fill=(110, 180, 90), width=5)
        for dx, dy in ((-12, -4), (10, 2), (0, 18)):
            p.ellipse(bx + dx, by + dy, 3, 5, fill=(255, 230, 150), outline=None)


def table(p: Pen):
    p.rect(-20, 1320, 1100, 1420, fill=TABLE, width=8)
    p.rect(-20, 1420, 1100, 1960, fill=(230, 190, 150), outline=None)


def caption(p: Pen, txt):
    """画面下の字幕（音を消して見る人向け）。"""
    p.rect(60, 1640, 1020, 1800, fill=(255, 255, 255), r=40, width=6)
    p.text(540, 1720, txt, 58)


# ---------------------------------------------------------------- シーン
def frame(t: float) -> Image.Image:
    img = Image.new("RGB", (int(W * SS), int(H * SS)))
    background(img)
    p = Pen(img)
    dots(p, t)

    if t < 3.5:  # タイトル
        k = back(seg(t, 0.2, 1.0))
        p.text(540, 620, "もちぽよと\nふてにゃん", 130 * max(k, 0.01), stroke=12)
        if t > 1.2:
            p.text(540, 900, "第1話「さいごのいちご」", 64 * back(seg(t, 1.2, 1.7)), fill=(220, 80, 100), stroke=8)
        mochipoyo(p, 330, 1250, t, squash=0.3 * abs(math.sin(t * 6)) * (t < 2.5))
        futenyan(p, 760, 1230, t)
        return img

    table(p)
    # ------------------------------------------------ もちぽよがケーキを食べる
    if t < 10:
        lt = t - 3.5
        left = 1 - 0.85 * ease(seg(lt, 2.8, 6.0))
        cake(p, 620, 1260, left)
        chewing = 2.8 < lt < 6.0
        mochipoyo(p, 300, 1160, t, mood="bliss" if chewing else "happy", look=0.6,
                  squash=0.15 * abs(math.sin(lt * 8)) if chewing else 0, chew=lt if chewing else 0)
        if lt < 2.8:
            bubble(p, 360, 760, "いちごは\nさいごに たべるの", 62, tail=(-0.5, 1), pop=seg(lt, 0.3, 0.7))
            caption(p, "いちごは さいごに たべる派")
        else:
            bubble(p, 300, 820, "もぐもぐ…♡", 64, pop=seg(lt, 2.9, 3.2))
            caption(p, "だいじに とっておく")
        return img

    # ------------------------------------------------ ふてにゃんがのぞく
    if t < 15:
        lt = t - 10
        peek = ease(seg(lt, 0.3, 1.5))
        futenyan(p, 1300 - 420 * peek, 1180, t)
        cake(p, 620, 1260, 0.15)
        mochipoyo(p, 300, 1160, t, look=0.6 if lt < 3 else -0.6)
        if lt > 1.6:
            bubble(p, 820, 760, "ふーん", 70, tail=(0.3, 1), pop=seg(lt, 1.6, 2.0))
        if lt > 3.0:
            bubble(p, 300, 780, "ナプキン\nとってこよ", 58, pop=seg(lt, 3.0, 3.4))
        caption(p, "…あやしい かげ")
        return img

    # ------------------------------------------------ いちごを取られる
    if t < 20:
        lt = t - 15
        grab = ease(seg(lt, 0.4, 1.0))
        back_ = ease(seg(lt, 1.1, 1.7))
        start = (600, 1200)
        reach = (start[0] * grab + 880 * (1 - grab), start[1] * grab + 1220 * (1 - grab))
        reach = (reach[0] * (1 - back_) + 820 * back_, reach[1] * (1 - back_) + 1060 * back_)
        has_berry = lt > 1.0
        cake(p, 620, 1260, 0.15, berry=not has_berry)
        # もちぽよは後ろを向いている（あとで振りかえる）
        mx = 300 - 120 * ease(seg(lt, 0.0, 0.6)) + 120 * ease(seg(lt, 3.2, 3.6))
        mochipoyo(p, mx, 1160, t, look=-1 if lt < 3.2 else 0.6)
        futenyan(p, 880, 1180, t, paw=reach if lt < 1.8 else None,
                 chew=(lt - 1.8) if 1.8 < lt < 3.2 else 0,
                 mood="bliss" if 1.8 < lt < 3.2 else "smug")
        if has_berry and lt < 1.8:
            cake(p, 0, 0, 0, berry=True, berry_pos=(reach[0], reach[1] - 50))
        if 1.8 < lt < 3.2:
            bubble(p, 840, 760, "もぐ。", 76, pop=seg(lt, 1.8, 2.1))
        if lt > 3.4:
            bubble(p, 300, 780, "いただきま…", 60, pop=seg(lt, 3.4, 3.7))
        caption(p, "ひょいっ")
        return img

    # ------------------------------------------------ ショック → にくらしい一言
    if t < 25:
        lt = t - 20
        shake = math.sin(lt * 60) * 14 * (lt < 1.2)
        cake(p, 620, 1260, 0.15, berry=False)
        mochipoyo(p, 300 + shake, 1160, t, mood="shock" if lt < 2.0 else "cry")
        futenyan(p, 880, 1180, t)
        if lt < 2.0:
            p.text(300, 820, "！？", 150 * back(seg(lt, 0, 0.3)), fill=(230, 70, 90), stroke=10)
        else:
            bubble(p, 800, 760, "あまかった", 68, tail=(0.3, 1), pop=seg(lt, 2.0, 2.4))
        if lt > 3.2:
            bubble(p, 300, 760, "ぽよ…", 64, pop=seg(lt, 3.2, 3.5))
        caption(p, "もちぽよの いちごは もう ない")
        return img

    # ------------------------------------------------ 投票の案内
    lt = t - 25
    k = back(seg(lt, 0.1, 0.6))
    p.rect(90, 260, 990, 1170, fill=(255, 255, 255), r=60, width=8)
    p.text(540, 380, "つぎ どうする？", 92 * max(k, 0.01), fill=(220, 80, 100))
    for i, opt in enumerate(["A なきつく", "B しかえしする", "C いちごがりに いく"]):
        kk = back(seg(lt, 0.5 + i * 0.25, 0.9 + i * 0.25))
        if kk > 0:
            p.rect(170, 500 + i * 190, 910, 640 + i * 190, fill=(255, 240, 235), r=40, width=6)
            p.text(540, 570 + i * 190, opt, 66 * kk)
    p.text(540, 1110, "Xの投票で きまるよ", 58)
    mochipoyo(p, 300, 1420, t, mood="cry")
    futenyan(p, 790, 1440, t)
    p.text(540, 1790, "フォローして つづきを みてね", 60, stroke=8)
    return img


# ---------------------------------------------------------------- 音
def tone(freq, dur, vol=0.3, kind="sine", decay=6.0):
    n = int(SR * dur)
    tt = np.arange(n) / SR
    f = freq if np.isscalar(freq) else np.interp(tt, np.linspace(0, dur, len(freq)), freq)
    phase = 2 * np.pi * np.cumsum(np.full(n, f) if np.isscalar(f) else f) / SR
    w = np.sin(phase) if kind == "sine" else np.sign(np.sin(phase)) * 0.5
    return w * vol * np.exp(-tt * decay)


def soundtrack() -> np.ndarray:
    total = np.zeros(int(SR * (DUR + 0.5)))

    def put(at, snd):
        i = int(at * SR)
        total[i:i + len(snd)] += snd[: len(total) - i]

    # BGM: ゆるいペンタトニックのぽろぽろ
    scale = [523, 587, 659, 784, 880, 1047]
    pattern = [0, 2, 4, 2, 3, 1, 2, 0, 0, 2, 4, 5, 4, 2, 3, 2]
    beat = 0.3
    for k in range(int(DUR / beat)):
        at = k * beat
        if 20.0 <= at < 21.5:   # ショックの瞬間はBGMを止める
            continue
        note = scale[pattern[k % len(pattern)]] * (0.84 if 20 <= at < 25 else 1)
        put(at, tone(note, 0.28, 0.07, decay=9))
        if k % 4 == 0:
            put(at, tone(note / 4, 0.5, 0.08, decay=4))
    # 効果音
    put(0.2, tone([300, 900], 0.25, 0.4, decay=8))                 # ぽん（タイトル）
    put(1.2, tone([600, 1200], 0.18, 0.3, decay=10))
    for at in np.arange(6.3, 9.5, 0.45):                            # もぐもぐ
        put(at, tone([220, 160], 0.08, 0.25, decay=25))
    put(11.0, tone([200, 400, 200], 0.6, 0.15, kind="square", decay=3))  # にゅっ
    whoosh = np.random.default_rng(1).normal(0, 1, int(SR * 0.4)) * np.hanning(int(SR * 0.4)) * 0.18
    put(15.4, whoosh)                                               # ひょいっ
    put(16.0, tone([900, 1400], 0.12, 0.3, decay=12))
    for at in np.arange(16.8, 18.2, 0.35):
        put(at, tone([260, 180], 0.08, 0.25, decay=25))
    put(20.0, tone([110, 55], 1.2, 0.5, kind="square", decay=2))    # ガーン
    put(22.0, tone([700, 500], 0.4, 0.2, decay=5))                  # あまかった
    for i, at in enumerate((25.1, 25.6, 25.85, 26.1)):               # ぴろりん
        put(at, tone(784 * (1.12 ** i), 0.25, 0.25, decay=7))
    total /= max(1.0, np.abs(total).max() / 0.9)
    return total


def main(out: Path):
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        pcm = (soundtrack() * 32767).astype(np.int16)
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
             "-r", str(FPS), "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "medium", "-crf", "20",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out)],
            stdin=subprocess.PIPE)
        n = int(DUR * FPS)
        for i in range(n):
            img = frame(i / FPS).resize((W, H), Image.LANCZOS)
            ff.stdin.write(img.tobytes())
            if i % 150 == 0:
                print(f"{i}/{n}", flush=True)
        ff.stdin.close()
        ff.wait()
    print(f"書き出し: {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "output" / "ep01.mp4")
