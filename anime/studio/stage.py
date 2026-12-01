"""背景と小道具（ケーキなど）。一度描いたらキャッシュする。"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .art import Canvas, Part, darker, draw_part

W, H = 1920, 1080


def _vgrad(top, bot, w=W, h=H):
    g = np.linspace(0, 1, h)[:, None, None]
    arr = (np.array(top) * (1 - g) + np.array(bot) * g).astype(np.uint8)
    return Image.fromarray(np.repeat(arr, w, axis=1), "RGB").convert("RGBA")


def _rr(d: ImageDraw.ImageDraw, box, r, fill, outline=None, width=0):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


@lru_cache(maxsize=8)
def background(name: str) -> Image.Image:
    if name == "room":
        img = _vgrad((255, 241, 230), (252, 226, 214))
        d = ImageDraw.Draw(img)
        # かべの模様（ストライプ）
        for x in range(0, W, 90):
            d.rectangle([x, 0, x + 40, 700], fill=(255, 235, 224))
        # まど
        _rr(d, [1250, 120, 1720, 520], 30, (255, 255, 255), (200, 150, 140), 10)
        sky = _vgrad((170, 215, 255), (225, 240, 255), 440, 370)
        img.alpha_composite(sky, (1265, 135))
        d = ImageDraw.Draw(img)
        for cx, cy, r in ((1400, 300, 50), (1460, 290, 60), (1520, 305, 45)):
            d.ellipse([cx - r, cy - r * 0.6, cx + r, cy + r * 0.6], fill=(255, 255, 255))
        d.rectangle([1478, 135, 1492, 505], fill=(255, 255, 255))
        d.rectangle([1265, 318, 1705, 332], fill=(255, 255, 255))
        # カーテン
        for x0, x1 in ((1200, 1300), (1670, 1770)):
            _rr(d, [x0, 90, x1, 600], 40, (255, 190, 190), (220, 140, 145), 6)
        # 額縁
        _rr(d, [220, 170, 520, 420], 16, (255, 250, 235), (190, 140, 110), 12)
        d.ellipse([310, 230, 430, 330], fill=(255, 210, 120))
        d.polygon([(250, 400), (360, 300), (440, 360), (500, 300), (500, 400)], fill=(150, 205, 130))
        # ゆか
        floor = _vgrad((236, 196, 158), (214, 168, 128), W, H - 700)
        img.alpha_composite(floor, (0, 700))
        d = ImageDraw.Draw(img)
        for y in range(700, H, 70):
            d.line([(0, y), (W, y)], fill=(205, 160, 122), width=3)
        d.rectangle([0, 692, W, 706], fill=(200, 150, 120))
        # ラグ
        d.ellipse([360, 830, 1560, 1060], fill=(255, 214, 220))
        d.ellipse([420, 850, 1500, 1040], outline=(255, 240, 242), width=8)
        return img.filter(ImageFilter.GaussianBlur(1.2))
    if name == "park":
        img = _vgrad((150, 205, 255), (225, 242, 255))
        d = ImageDraw.Draw(img)
        for cx, cy, r in ((300, 180, 70), (380, 160, 90), (470, 185, 65), (1400, 230, 60), (1480, 210, 80)):
            d.ellipse([cx - r, cy - r * 0.6, cx + r, cy + r * 0.6], fill=(255, 255, 255))
        for i, (x, r, c) in enumerate(((100, 260, (140, 200, 120)), (600, 320, (125, 190, 110)),
                                        (1250, 300, (140, 200, 120)), (1800, 280, (125, 190, 110)))):
            d.ellipse([x - r, 560 - r * 0.5, x + r, 560 + r * 0.5], fill=c)
        ground = _vgrad((170, 220, 120), (130, 190, 95), W, H - 640)
        img.alpha_composite(ground, (0, 640))
        d = ImageDraw.Draw(img)
        rng = np.random.default_rng(3)
        for _ in range(60):
            x, y = rng.integers(0, W), rng.integers(680, H)
            c = [(255, 255, 255), (255, 220, 120), (255, 180, 200)][rng.integers(0, 3)]
            d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=c)
        return img.filter(ImageFilter.GaussianBlur(1.6))
    # card（タイトル・エンディング用）
    img = _vgrad((255, 228, 236), (255, 210, 200))
    d = ImageDraw.Draw(img)
    for i in range(40):
        x, y = (i * 263) % W, (i * 157) % H
        d.ellipse([x - 22, y - 22, x + 22, y + 22], fill=(255, 240, 244))
    return img


@lru_cache(maxsize=16)
def prop(name: str) -> Image.Image:
    """小道具。table_cake / table_cake_noberry / table_cake_eaten / table / pudding_empty"""
    c = Canvas(900)
    if name.startswith("table"):
        top = c.ellipse(c.mask(), 500, 560, 380, 90)
        leg = c.poly(c.mask(), [(470, 580), (530, 580), (545, 900), (455, 900)])
        draw_part(c, Part(leg, (205, 150, 110), (170, 115, 85), (120, 80, 60), 8, shadow=False))
        draw_part(c, Part(top, (230, 180, 135), (200, 145, 105), (120, 80, 60), 9, highlight=(400, 530, 150, 25)))
        plate = c.ellipse(c.mask(), 500, 540, 170, 40)
        draw_part(c, Part(plate, (255, 255, 255), (225, 225, 235), (160, 150, 170), 6, shadow=False))
    if name in ("table_cake", "table_cake_noberry", "table_cake_eaten"):
        eaten = name == "table_cake_eaten"
        x0, x1 = (440, 560) if eaten else (380, 620)
        sponge = c.poly(c.mask(), [(x0, 400), (x1, 400), (x1, 530), (x0, 530)])
        draw_part(c, Part(sponge, (255, 236, 190), (240, 205, 150), (180, 130, 90), 7, shadow=False))
        jam = c.poly(c.mask(), [(x0, 455), (x1, 455), (x1, 475), (x0, 475)])
        c.paint(jam, (240, 110, 130))
        cream = c.ellipse(c.mask(), 500, 400, (x1 - x0) / 2 + 6, 26)
        draw_part(c, Part(cream, (255, 255, 255), (240, 235, 240), (180, 160, 170), 7, shadow=False))
        if name == "table_cake":
            berry = c.poly(c.mask(), [(455, 355), (545, 355), (500, 440)])
            berry = c.expand(berry, 14)
            draw_part(c, Part(berry, (255, 90, 110), (210, 40, 70), (150, 30, 50), 7, highlight=(480, 370, 15, 10)))
            leaf = c.poly(c.mask(), [(470, 352), (500, 325), (530, 352), (500, 362)])
            draw_part(c, Part(leaf, (140, 200, 100), (90, 150, 70), (70, 110, 60), 5, shadow=False))
            for dx, dy in ((-15, 385), (12, 395), (0, 415)):
                c.paint(c.ellipse(c.mask(), 500 + dx, dy, 3, 5), (255, 235, 160))
    if name == "pudding_empty":
        cup = c.poly(c.mask(), [(380, 380), (620, 380), (580, 560), (420, 560)])
        draw_part(c, Part(cup, (235, 245, 255), (200, 215, 235), (130, 140, 170), 7, highlight=(450, 420, 30, 50)))
    return c.img
