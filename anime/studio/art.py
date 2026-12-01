"""きれいなデジタル絵のための描画の小道具（Pillow + numpy）。

方針
- パーツごとに「形（マスク）」を作り、グラデーションで塗る
- 線は黒ではなく、塗りの色を暗くした色。形を太らせて下に敷くので、角まできれいにつながる
- 影・ハイライト・ほっぺはぼかして重ねる（アニメ塗り＋やわらかい光）
- 2倍の大きさで描いてから縮小し、ふちをなめらかにする
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

RGB = tuple[int, int, int]


def darker(c: RGB, k: float = 0.55, hue_shift: RGB = (10, -8, 4)) -> RGB:
    """線の色: 塗りを暗くして少し赤みを足す（黒い線より柔らかく見える）。"""
    return tuple(int(max(0, min(255, v * k + h))) for v, h in zip(c, hue_shift))


def mix(a: RGB, b: RGB, t: float) -> RGB:
    return tuple(int(x * (1 - t) + y * t) for x, y in zip(a, b))


class Canvas:
    """size×size の正方形キャンバスに、0〜1000 の座標系で描く。"""

    def __init__(self, size: int):
        self.size = size
        self.k = size / 1000
        self.img = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    # --- 形（マスク）
    def mask(self) -> Image.Image:
        return Image.new("L", (self.size, self.size), 0)

    def ellipse(self, m: Image.Image, cx, cy, rx, ry, fill=255):
        k = self.k
        ImageDraw.Draw(m).ellipse([(cx - rx) * k, (cy - ry) * k, (cx + rx) * k, (cy + ry) * k], fill=fill)
        return m

    def poly(self, m: Image.Image, pts, fill=255):
        ImageDraw.Draw(m).polygon([(x * self.k, y * self.k) for x, y in pts], fill=fill)
        return m

    def stroke(self, m: Image.Image, pts, width, fill=255):
        k = self.k
        d = ImageDraw.Draw(m)
        d.line([(x * k, y * k) for x, y in pts], fill=fill, width=int(width * k), joint="curve")
        r = width / 2
        for x, y in (pts[0], pts[-1]):
            d.ellipse([(x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k], fill=fill)
        return m

    def arc(self, m: Image.Image, cx, cy, rx, ry, a0, a1, width, fill=255):
        """丸い端の弧（目を閉じた線、口など）。"""
        import math
        pts = [(cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a)))
               for a in np.linspace(a0, a1, 24)]
        return self.stroke(m, pts, width, fill)

    # --- 塗り
    def expand(self, m: Image.Image, w: float) -> Image.Image:
        """形を w だけ太らせる（線用）。ぼかし→しきい値で角も丸くなる。"""
        r = max(1, w * self.k)
        b = m.filter(ImageFilter.GaussianBlur(r * 0.6))
        return b.point(lambda v: 0 if v < 6 else 255 if v > 40 else int((v - 6) * 7.5))

    def paint(self, m: Image.Image, color, opacity: float = 1.0):
        layer = Image.new("RGBA", self.img.size, color + (0,) if len(color) == 3 else color)
        alpha = m if opacity == 1 else m.point(lambda v: int(v * opacity))
        layer.putalpha(alpha)
        self.img.alpha_composite(layer)

    def gradient(self, m: Image.Image, light: RGB, shade: RGB, angle: float = 0.35, center=(0.35, 0.25)):
        """上が明るく下が暗い、ななめの丸いグラデーション（形の中だけ）。"""
        n = self.size
        y, x = np.mgrid[0:n, 0:n] / n
        bbox = m.getbbox()
        if not bbox:
            return
        x0, y0, x1, y1 = (v / n for v in bbox)
        cx, cy = x0 + (x1 - x0) * center[0], y0 + (y1 - y0) * center[1]
        d = np.sqrt(((x - cx) / max(x1 - x0, 1e-3)) ** 2 + ((y - cy) / max(y1 - y0, 1e-3)) ** 2)
        t = np.clip(d / 1.0, 0, 1) ** 1.4
        a, b = np.array(light, float), np.array(shade, float)
        rgb = (a * (1 - t[..., None]) + b * t[..., None]).astype(np.uint8)
        layer = Image.fromarray(rgb, "RGB").convert("RGBA")
        layer.putalpha(m)
        self.img.alpha_composite(layer)

    def inner_shadow(self, m: Image.Image, color: RGB, dx=25, dy=35, blur=30, opacity=0.45):
        """形のふちの右下側に落ちる影（立体感）。"""
        off = ImageChops.offset(m, int(-dx * self.k), int(-dy * self.k))
        sh = ImageChops.subtract(m, off).filter(ImageFilter.GaussianBlur(blur * self.k))
        sh = ImageChops.multiply(sh, m)
        self.paint(sh, color, opacity)

    def glow(self, clip: Image.Image, cx, cy, rx, ry, color: RGB = (255, 255, 255), blur=25, opacity=0.8):
        """ぼかした光や色（ハイライト・ほっぺ）を、形の中だけに置く。"""
        g = self.ellipse(self.mask(), cx, cy, rx, ry).filter(ImageFilter.GaussianBlur(blur * self.k))
        self.paint(ImageChops.multiply(g, clip), color, opacity)

    def drop_shadow(self, m: Image.Image, color=(120, 70, 80), dy=20, blur=18, opacity=0.25):
        sh = ImageChops.offset(m, 0, int(dy * self.k)).filter(ImageFilter.GaussianBlur(blur * self.k))
        self.paint(sh, color, opacity)


@dataclass
class Part:
    """塗り・線つきのパーツ1つ。"""
    mask: Image.Image
    light: RGB
    shade: RGB
    line: RGB | None = None
    line_w: float = 9
    shadow: bool = True
    highlight: tuple | None = None   # (cx, cy, rx, ry)
    extras: list = field(default_factory=list)


def draw_part(c: Canvas, p: Part):
    if p.line:
        c.paint(c.expand(p.mask, p.line_w), p.line)
    c.gradient(p.mask, p.light, p.shade)
    if p.shadow:
        c.inner_shadow(p.mask, darker(p.shade, 0.8, (0, 0, 0)))
    if p.highlight:
        c.glow(p.mask, *p.highlight, blur=22, opacity=0.75)
