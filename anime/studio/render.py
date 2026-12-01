"""台本（YAML）→ 動画（mp4, 1920x1080, 30fps）。

台本の1行（lines の要素）でできること:
  もちぽよ: セリフ          … そのキャラがしゃべる（声・口パク・字幕）
  ナレ: セリフ              … ナレーション（字幕は画面上部）
  expr / arms               … しゃべるキャラの表情・手
  set: {キャラ: {expr, arms, x, visible}}   … ほかのキャラの状態を変える
  act: ["ふてにゃん enter right", "もちぽよ jump", "もちぽよ shake",
        "もちぽよ exit left", "zoom もちぽよ", "zoom off"]
  fx: shock / sparkle / gloom / anger（しゃべるキャラの頭上に出る）
  se: pop / boing / whoosh / gaan / kira / mogu / pikon
  bg: room / park           … 背景
  prop: table_cake など / none
  bgm: calm / tension / sad / none
  wait: 秒                  … セリフのあとの間（既定 0.55）
  card: title / ending      … タイトル画面・エンディング画面
"""
from __future__ import annotations

import math
import subprocess
import tempfile
import wave
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import chars, sprites, stage
from .voice import SR, BlipVoice, VoicevoxVoice

W, H, FPS = 1920, 1080, 60
FONT = "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"
CHAR_PX = 600
GROUND = 930
NAME_COLOR = {"もちぽよ": (120, 170, 90), "ふてにゃん": (225, 130, 60), "ナレ": (150, 120, 160)}
OFF = {"left": -400, "right": W + 400}


def ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


@lru_cache(maxsize=64)
def font(size: int):
    return ImageFont.truetype(FONT, size)


@dataclass
class Actor:
    name: str
    x: float = 960
    visible: bool = True
    expr: str = "normal"
    arms: str = "down"


@dataclass
class Seg:
    start: float
    dur: float
    item: dict
    speaker: str | None = None
    text: str = ""
    mouth: list = field(default_factory=list)
    voice_len: float = 0
    before: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)
    bg: str = "room"
    prop: str | None = None
    zoom: str | None = None
    prev_zoom: str | None = None


# ------------------------------------------------------------------ 組み立て
def build(script: dict, voice) -> tuple[list[Seg], np.ndarray, list]:
    actors = {n: Actor(n, **c) for n, c in script.get("cast", {}).items()}
    segs, voices, ses, bgms = [], [], [], []
    t, bg, prop, zoom, bgm = 0.0, "room", None, None, "calm"
    for item in script["lines"]:
        before = {n: replace(a) for n, a in actors.items()}
        speaker = next((k for k in item if k in chars.CHARACTERS or k == "ナレ"), None)
        text = str(item.get(speaker, "")) if speaker else ""
        bg = item.get("bg", bg)
        prop = None if item.get("prop") == "none" else item.get("prop", prop)
        prev_zoom = zoom
        for a in item.get("act", []):
            parts = a.split()
            if parts[0] == "zoom":
                zoom = None if parts[1] == "off" else parts[1]
            elif parts[1] == "enter":
                before[parts[0]].x = OFF[parts[2]]
                before[parts[0]].visible = True
                actors[parts[0]].visible = True
            elif parts[1] == "exit":
                actors[parts[0]].x = OFF[parts[2]]
        if speaker in actors:
            for k in ("expr", "arms"):
                if k in item:
                    setattr(actors[speaker], k, item[k])
        for n, ch in item.get("set", {}).items():
            for k, v in ch.items():
                setattr(actors[n], k, v)
                if k == "visible" and v:
                    before[n].visible = True
        if "x" in item and speaker in actors:
            actors[speaker].x = item["x"]

        audio, mouth = (voice.say(text, speaker) if speaker and text else (np.zeros(0), []))
        vlen = len(audio) / SR
        if item.get("card"):
            dur = float(item.get("wait", 4.0))
        else:
            dur = max(vlen + float(item.get("wait", 0.55)), 0.8 if not text else 0)
            if any("enter" in a or "exit" in a for a in item.get("act", [])):
                dur = max(dur, 0.9)
        seg = Seg(t, dur, item, speaker, text, mouth, vlen, before,
                  {n: replace(a) for n, a in actors.items()}, bg, prop, zoom, prev_zoom)
        segs.append(seg)
        voices.append((t + 0.15, audio))
        if item.get("se"):
            ses.append((t, item["se"]))
        if item.get("bgm"):
            bgm = item["bgm"]
        bgms.append((t, dur, bgm))
        # 退場したキャラは消す
        for a in item.get("act", []):
            p = a.split()
            if len(p) > 2 and p[1] == "exit":
                actors[p[0]].visible = False
        t += dur
    return segs, mixdown(t, voices, ses, bgms), bgms


# ------------------------------------------------------------------ 音
def _tone(freq, dur, vol=0.3, kind="sine", decay=6.0):
    n = int(SR * dur)
    tt = np.arange(n) / SR
    f = np.full(n, float(freq)) if np.isscalar(freq) else np.interp(tt, np.linspace(0, dur, len(freq)), freq)
    ph = 2 * np.pi * np.cumsum(f) / SR
    w = np.sin(ph) if kind == "sine" else (np.sign(np.sin(ph)) * 0.4 if kind == "square" else
                                          np.sin(ph) + 0.4 * np.sin(2 * ph) + 0.2 * np.sin(3 * ph))
    return w * vol * np.exp(-tt * decay)


def se(name: str) -> np.ndarray:
    if name == "pop":
        return _tone([400, 1000], 0.18, 0.35, decay=12)
    if name == "boing":
        return _tone([180, 420, 200, 300], 0.45, 0.3, decay=5)
    if name == "whoosh":
        n = int(SR * 0.45)
        return np.random.default_rng(2).normal(0, 1, n) * np.hanning(n) * 0.15
    if name == "gaan":
        return _tone([150, 70], 1.4, 0.45, kind="square", decay=1.8) + _tone([75, 35], 1.4, 0.3, decay=1.5)
    if name == "kira":
        out = np.zeros(int(SR * 0.6))
        for i in range(4):
            s = int(SR * 0.07 * i)
            tn = _tone(1400 * 1.12 ** i, 0.3, 0.15, decay=9)
            out[s:s + len(tn)] += tn
        return out
    if name == "mogu":
        return np.concatenate([_tone([230, 160], 0.09, 0.3, decay=25), np.zeros(int(SR * 0.12))] * 4)
    if name == "pikon":
        return np.concatenate([_tone(880, 0.1, 0.25, decay=10), _tone(1320, 0.25, 0.25, decay=8)])
    return np.zeros(1)


def bgm_track(mood: str, dur: float, offset: float) -> np.ndarray:
    n = int(SR * dur)
    out = np.zeros(n + SR)
    if mood == "none":
        return out[:n]
    if mood == "calm":
        bpm, scale, prog, vol = 104, [523, 587, 659, 784, 880], [0, 2, 4, 2, 3, 1, 2, 4], 0.05
    elif mood == "tension":
        bpm, scale, prog, vol = 128, [440, 494, 523, 587, 659], [0, 0, 2, 1, 0, 0, 3, 2], 0.045
    else:  # sad
        bpm, scale, prog, vol = 70, [440, 523, 587, 659, 784], [4, 3, 2, 1, 2, 1, 0, 0], 0.05
    beat = 60 / bpm / 2
    k0 = int(math.ceil(offset / beat))
    k = k0
    while k * beat < offset + dur:
        at = k * beat - offset
        note = scale[prog[k % len(prog)]]
        s = int(at * SR)
        snd = _tone(note, beat * 1.6, vol, kind="harm", decay=7)
        out[s:s + len(snd)] += snd[: len(out) - s]
        if k % 4 == 0:
            b = _tone(note / 4, beat * 3.5, vol * 1.3, decay=2.5)
            out[s:s + len(b)] += b[: len(out) - s]
        k += 1
    return out[:n]


def mixdown(total: float, voices, ses, bgms) -> np.ndarray:
    out = np.zeros(int(SR * (total + 1)))

    def put(at, snd):
        i = int(at * SR)
        out[i:i + len(snd)] += snd[: max(0, len(out) - i)]

    for at, a in voices:
        put(at, a * 1.0)
    for at, name in ses:
        put(at, se(name))
    for at, dur, mood in bgms:
        put(at, bgm_track(mood, dur, at))
    return out / max(1.0, np.abs(out).max() / 0.95)


# ------------------------------------------------------------------ 絵
def mouth_at(seg: Seg, lt: float) -> str:
    vt = lt - 0.15
    for a, b, v in seg.mouth:
        if a <= vt < b:
            # 母音の後半は少し閉じぎみにして、パクパク感を出す
            return v if (vt - a) < (b - a) * 0.75 else ("n" if v in "iu" else "u" if v == "o" else "e" if v == "a" else "n")
    return "n"


def wrap(text: str, n: int = 30) -> str:
    lines, cur = [], ""
    for ch in text:
        cur += ch
        if len(cur) >= n and ch in "、。！？ 　…ー" or len(cur) >= n + 4:
            lines.append(cur.strip())
            cur = ""
    if cur.strip():
        lines.append(cur.strip())
    return "\n".join(lines)


@lru_cache(maxsize=256)
def subtitle(speaker: str, text: str) -> Image.Image:
    img = Image.new("RGBA", (W, 230), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    body = wrap(text)
    nl = body.count("\n") + 1
    h = 70 + nl * 62
    y0 = 230 - h - 20
    d.rounded_rectangle([160, y0, W - 160, 230 - 20], radius=36, fill=(255, 255, 255, 235),
                        outline=(120, 90, 90, 255), width=5)
    if speaker != "ナレ":
        c = NAME_COLOR.get(speaker, (120, 120, 120))
        d.rounded_rectangle([200, y0 - 34, 200 + 46 * len(speaker) + 50, y0 + 24], radius=26, fill=c)
        d.text((225, y0 - 5), speaker, font=font(40), fill="white", anchor="lm")
    d.multiline_text((W / 2, y0 + h / 2 + 6), body, font=font(54), fill=(70, 50, 55), anchor="mm",
                     align="center", spacing=14)
    return img


def draw_fx(img: Image.Image, kind: str, x: float, y: float, lt: float):
    d = ImageDraw.Draw(img)
    k = min(1.0, lt / 0.25)
    if kind == "shock":
        d.text((x + 150, y - 40), "！？", font=font(int(140 * (0.5 + 0.5 * k))), fill=(235, 80, 100),
               anchor="mm", stroke_width=8, stroke_fill="white")
    elif kind == "sparkle":
        for i, (dx, dy) in enumerate(((-230, -60), (220, -100), (260, 60), (-250, 80))):
            s = 26 + 10 * math.sin(lt * 8 + i)
            pts = [(x + dx + s * math.cos(a) * (1 if j % 2 == 0 else 0.35),
                    y + dy + s * math.sin(a) * (1 if j % 2 == 0 else 0.35))
                   for j, a in enumerate([q * math.pi / 4 for q in range(8)])]
            d.polygon(pts, fill=(255, 230, 120))
    elif kind == "gloom":
        for i in range(6):
            xx = x - 150 + i * 60
            d.line([(xx, y - 120), (xx, y - 120 + 90 * k)], fill=(140, 140, 200), width=8)
    elif kind == "anger":
        d.text((x + 170, y - 60), "ムカッ", font=font(int(80 * k + 1)), fill=(235, 70, 80),
               anchor="mm", stroke_width=6, stroke_fill="white")


# ------------------------------------------------------------------ なめらかな描画
BASE_SCALE = CHAR_PX / sprites.SPR_PX
PAD = 24


def ease_io(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def ease_back(t, c=1.6):
    t = max(0.0, min(1.0, t))
    return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


@lru_cache(maxsize=1024)
def _padded(name, expr, mouth, blink, arms):
    img = sprites.get(name, expr, mouth, blink, arms)
    out = Image.new("RGBA", (img.width + PAD * 2, img.height + PAD * 2), (0, 0, 0, 0))
    out.paste(img, (PAD, PAD))
    return out


@lru_cache(maxsize=1)
def _tail_src():
    return _padded("ふてにゃん/しっぽ", "", "n", False, "down")


def compose(name, expr, mouth, blink_k, arms, t, prev=None, fade=1.0):
    """キャラ1人分の絵（しっぽの回転・まばたき・表情の切りかえをなめらかに）。"""
    def one(ex, ar):
        body = _padded(name, ex, mouth, False, ar)
        if blink_k > 0:
            closed = _padded(name, ex, mouth, True, ar)
            body = closed if blink_k >= 1 else Image.blend(body, closed, blink_k)
        if name == "ふてにゃん":
            k = sprites.SPR_PX / 1000
            piv = (chars.TAIL_PIVOT[0] * k + PAD, chars.TAIL_PIVOT[1] * k + PAD)
            tail = _tail_src().rotate(math.sin(t * 2.4) * 11 + math.sin(t * 5.1) * 3, Image.BICUBIC, center=piv)
            tail.alpha_composite(body)
            body = tail
        return body
    img = one(expr, arms)
    if prev and fade < 1:
        img = Image.blend(one(*prev), img, ease_io(fade))
    return img


class Camera:
    def __init__(self, z=1.0, cx=W / 2, cy=H / 2):
        self.z, self.cx, self.cy = z, cx, cy

    def pt(self, x, y):
        return (x - self.cx) * self.z + W / 2, (y - self.cy) * self.z + H / 2


def place(dst: Image.Image, src: Image.Image, cam: Camera, foot_x, foot_y, scale, sx=1.0, sy=1.0, pad=PAD):
    """src（下に pad の余白あり）の足元中央を、ワールド座標 (foot_x, foot_y) にサブピクセル精度で置く。"""
    s_x, s_y = scale * sx * cam.z, scale * sy * cam.z
    inner_w, inner_h = src.width - pad * 2, src.height - pad * 2
    fx, fy = cam.pt(foot_x, foot_y)
    x0, y0 = fx - inner_w * s_x / 2, fy - inner_h * s_y
    ix, iy = math.floor(x0), math.floor(y0)
    ox, oy = x0 - ix, y0 - iy
    bw, bh = int(math.ceil(inner_w * s_x + ox)) + 1, int(math.ceil(inner_h * s_y + oy)) + 1
    if ix >= W or iy >= H or ix + bw <= 0 or iy + bh <= 0:
        return
    box = (pad - ox / s_x, pad - oy / s_y, pad + (bw - ox) / s_x, pad + (bh - oy) / s_y)
    patch = src.resize((bw, bh), Image.LANCZOS, box=box)
    cx0, cy0 = max(0, -ix), max(0, -iy)
    cx1, cy1 = min(bw, W - ix), min(bh, H - iy)
    dst.alpha_composite(patch, (ix + cx0, iy + cy0), (cx0, cy0, cx1, cy1))


@lru_cache(maxsize=4)
def _shadow_src():
    img = Image.new("RGBA", (400 + PAD * 2, 120 + PAD * 2), (0, 0, 0, 0))
    m = Image.new("L", img.size, 0)
    ImageDraw.Draw(m).ellipse([PAD + 20, PAD + 30, PAD + 380, PAD + 90], fill=150)
    from PIL import ImageFilter
    m = m.filter(ImageFilter.GaussianBlur(14))
    img = Image.new("RGBA", img.size, (110, 60, 70, 0))
    img.putalpha(m)
    return img


@lru_cache(maxsize=8)
def _bg_padded(name):
    return stage.background(name)


def bg_view(name: str, cam: Camera) -> Image.Image:
    bg = _bg_padded(name)
    if abs(cam.z - 1) < 1e-4 and abs(cam.cx - W / 2) < 1e-3 and abs(cam.cy - H / 2) < 1e-3:
        return bg.copy()
    w, h = W / cam.z, H / cam.z
    x0, y0 = cam.cx - w / 2, cam.cy - h / 2
    return bg.resize((W, H), Image.BICUBIC, box=(x0, y0, x0 + w, y0 + h))


@lru_cache(maxsize=1)
def overlay() -> Image.Image:
    """ふちを少し暗く（ビネット）＋窓側からやわらかい光。境目が出ないよう、なめらかに減衰させる。"""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((x - W / 2) / (W * 0.62)) ** 2 + ((y - H / 2) / (H * 0.62)) ** 2)
    dark = np.clip((d - 0.6) / 0.7, 0, 1) ** 2 * 60
    g = np.sqrt(((x - W * 0.8) / (W * 0.6)) ** 2 + ((y - H * 0.1) / (H * 0.9)) ** 2)
    light = np.exp(-(g ** 2) * 2.2) * 38
    vig = np.zeros((H, W, 4), np.uint8)
    vig[..., :3] = (90, 50, 70)
    vig[..., 3] = dark.astype(np.uint8)
    glow = np.zeros((H, W, 4), np.uint8)
    glow[..., :3] = (255, 246, 225)
    glow[..., 3] = light.astype(np.uint8)
    out = Image.fromarray(glow, "RGBA")
    out.alpha_composite(Image.fromarray(vig, "RGBA"))
    return out


@lru_cache(maxsize=8)
def _dot(r: int) -> Image.Image:
    from PIL import ImageFilter
    s = r * 4
    m = Image.new("L", (s, s), 0)
    ImageDraw.Draw(m).ellipse([r, r, 3 * r, 3 * r], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(r * 0.6))
    img = Image.new("RGBA", (s, s), (255, 250, 235, 0))
    img.putalpha(m.point(lambda v: int(v * 0.45)))
    return img


def particles(img: Image.Image, t: float):
    rng = np.random.default_rng(7)
    for i in range(16):
        r = int(rng.integers(5, 14))
        speed = rng.uniform(12, 30)
        x = (rng.uniform(0, W) + math.sin(t * rng.uniform(0.3, 0.7) + i) * 40) % W
        y = (rng.uniform(0, H) - t * speed) % (H + 80) - 40
        d = _dot(r)
        img.alpha_composite(d, (int(x - d.width / 2), int(y - d.height / 2)))


def fade_img(img: Image.Image, k: float) -> Image.Image:
    if k >= 1:
        return img
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lambda v: int(v * k)))
    return out


def card(script: dict, kind: str, lt: float, t: float) -> Image.Image:
    img = stage.background("card").copy()
    particles(img, t)
    d = ImageDraw.Draw(img)
    k = ease_back(lt / 0.7)
    cam = Camera()
    blink = 1.0 if (t % 3.7) < 0.08 else 0.0
    if kind == "title":
        size = max(2, int(130 * k))
        d.text((W / 2, 300), script["title"], font=font(size), fill=(235, 95, 120),
               anchor="mm", stroke_width=max(1, int(14 * k)), stroke_fill="white")
        k2 = ease_back((lt - 0.6) / 0.5)
        if k2 > 0.02:
            d.text((W / 2, 470), f"第{script['episode']}話「{script['subtitle']}」", font=font(max(2, int(70 * k2))),
                   fill=(110, 80, 90), anchor="mm", stroke_width=8, stroke_fill="white")
        bob = (0.5 - 0.5 * math.cos(t * 4)) * 22
        place(img, compose("もちぽよ", "happy", "n", blink, "up", t), cam, 720, 1080 - bob, BASE_SCALE)
        place(img, compose("ふてにゃん", "smug", "n", blink, "cross", t), cam, 1200, 1080 - (22 - bob), BASE_SCALE)
    else:
        poll = script.get("poll", {})
        d.rounded_rectangle([480, 90, 1440, 760], radius=50, fill=(255, 255, 255), outline=(200, 140, 150), width=8)
        d.text((W / 2, 190), poll.get("question", "つぎ どうする？"), font=font(max(2, int(84 * k))),
               fill=(235, 95, 120), anchor="mm")
        for i, opt in enumerate(poll.get("options", [])):
            kk = ease_back((lt - 0.3 - i * 0.2) / 0.45)
            if kk <= 0.02:
                continue
            y = 310 + i * 130
            d.rounded_rectangle([960 - 400 * kk, y - 50 * kk, 960 + 400 * kk, y + 50 * kk], radius=40,
                                fill=(255, 240, 240), outline=(200, 140, 150), width=5)
            d.text((W / 2, y), f"{'ABCD'[i]}  {opt}", font=font(max(2, int(56 * kk))), fill=(90, 60, 70), anchor="mm")
        d.text((W / 2, 700), poll.get("note", "Xの投票で つづきが きまるよ"), font=font(52), fill=(110, 80, 90), anchor="mm")
        d.text((W / 2, 1010), "チャンネル登録 と フォロー で つづきを みてね", font=font(56), fill=(235, 95, 120),
               anchor="mm", stroke_width=8, stroke_fill="white")
        place(img, compose("もちぽよ", "sad", "n", blink, "down", t), cam, 190, 1060, BASE_SCALE,
              1 - 0.01 * math.sin(t * 2.2), 1 + 0.015 * math.sin(t * 2.2))
        place(img, compose("ふてにゃん", "grin", "n", blink, "wave", t), cam, 1720, 1060, BASE_SCALE,
              1 - 0.01 * math.sin(t * 2.2 + 1.7), 1 + 0.015 * math.sin(t * 2.2 + 1.7))
    return img


def camera_for(seg: Seg, lt: float, t: float, heads: dict) -> Camera:
    def target(who):
        if not who:
            return 1.0, W / 2, H / 2
        x = heads.get(who, (W / 2, 0))[0]
        return 1.32, x, 560
    z0, x0, y0 = target(seg.prev_zoom)
    z1, x1, y1 = target(seg.zoom)
    k = ease_io(lt / 0.7)
    z = z0 + (z1 - z0) * k
    cx = x0 + (x1 - x0) * k
    cy = y0 + (y1 - y0) * k
    # ゆっくり ゆれる（手持ちカメラのような生っぽさ）
    z *= 1.0 + 0.012 * (0.5 + 0.5 * math.sin(t * 0.21))
    cx += 10 * math.sin(t * 0.17)
    cy += 5 * math.sin(t * 0.23 + 1)
    hw, hh = W / (2 * z), H / (2 * z)
    return Camera(z, min(max(cx, hw), W - hw), min(max(cy, hh), H - hh))


def scene(script: dict, seg: Seg, t: float) -> Image.Image:
    lt = t - seg.start
    if seg.item.get("card"):
        return card(script, seg.item["card"], lt, t)
    acts = " ".join(seg.item.get("act", []))
    move = ease_io(lt / 0.6)

    # まず位置だけ計算（カメラの注目点に使う）
    actors = []
    heads = {}
    for name, a in seg.after.items():
        b = seg.before[name]
        if not (a.visible or b.visible):
            continue
        entering = f"{name} enter" in acts
        exiting = f"{name} exit" in acts
        k = ease_back(lt / 0.75, 1.2) if entering else (ease_io(lt / 0.6) ** 1.6 if exiting else move)
        x = b.x + (a.x - b.x) * k
        actors.append((name, a, b, x, entering or exiting or abs(a.x - b.x) > 1))
        heads[name] = (x, GROUND - CHAR_PX * 0.75)
    cam = camera_for(seg, lt, t, heads)

    img = bg_view(seg.bg, cam)
    if seg.prop:
        p = _pad(seg.prop)
        place(img, p, cam, W / 2, 470 + 620, 620 / (p.width - PAD * 2))

    head_screen = {}
    for name, a, b, x, moving in actors:
        talking = name == seg.speaker and seg.voice_len and 0.15 <= lt <= 0.15 + seg.voice_len
        lift = 0.0
        sx = sy = 1.0
        br = math.sin(t * 2.2 + (0 if name == "もちぽよ" else 1.7))
        sy += 0.014 * br
        sx -= 0.009 * br
        if talking:
            p = 0.5 - 0.5 * math.cos((lt - 0.15) * 2 * math.pi * 2.3)
            lift += 7 * p
            sy += 0.015 * p
            sx -= 0.01 * p
        if moving and lt < 0.75:
            hop = abs(math.sin(lt * math.pi * 4.5)) * (1 - lt / 0.75)
            lift += 22 * hop
        if f"{name} jump" in acts:
            if lt < 0.12:      # ため
                q = math.sin(lt / 0.12 * math.pi / 2)
                sy -= 0.12 * q
                sx += 0.1 * q
            elif lt < 0.66:    # とぶ
                q = (lt - 0.12) / 0.54
                lift += 170 * 4 * q * (1 - q)
                sy += 0.08 * (1 - abs(2 * q - 1))
                sx -= 0.05 * (1 - abs(2 * q - 1))
            elif lt < 0.9:     # 着地
                q = math.sin((lt - 0.66) / 0.24 * math.pi)
                sy -= 0.1 * q
                sx += 0.08 * q
        if f"{name} shake" in acts and lt < 0.9:
            x += math.sin(lt * 62) * 16 * (1 - lt / 0.9)
        # 地面の影（とぶと小さく薄く）
        sh = 1 - min(lift / 260, 0.6)
        contact = GROUND + 40 - CHAR_PX * (0.15 if name == "もちぽよ" else 0.06)
        place(img, fade_img(_shadow_src(), sh), cam, x, contact + 40, 0.85 if name == "もちぽよ" else 0.95, sh, 1.0)
        # まばたき（0.11秒でとじてひらく）
        ph = (t + (0.9 if name == "ふてにゃん" else 0)) % 3.7
        blink = max(0.0, 1 - abs(ph - 0.055) / 0.055) if ph < 0.11 else 0.0
        mouth = mouth_at(seg, lt) if talking else "n"
        fade = lt / 0.14
        prev = (b.expr, b.arms) if (b.expr, b.arms) != (a.expr, a.arms) else None
        spr = compose(name, a.expr, mouth, blink, a.arms, t, prev, fade)
        foot = GROUND + 40 - lift
        place(img, spr, cam, x, foot, BASE_SCALE, sx, sy)
        head_screen[name] = cam.pt(x, foot - CHAR_PX * 0.72)

    img.alpha_composite(overlay())
    particles(img, t)
    if seg.item.get("fx") and seg.speaker in head_screen:
        draw_fx(img, seg.item["fx"], *head_screen[seg.speaker], lt)
    return img


@lru_cache(maxsize=16)
def _pad(name: str) -> Image.Image:
    p = stage.prop(name)
    out = Image.new("RGBA", (p.width + PAD * 2, p.height + PAD * 2), (0, 0, 0, 0))
    out.paste(p, (PAD, PAD))
    return out


def is_card(seg: Seg) -> bool:
    return bool(seg.item.get("card"))


def frame(script: dict, segs: list[Seg], si: int, t: float) -> Image.Image:
    seg = segs[si]
    lt = t - seg.start
    img = scene(script, seg, t)
    # 場面がかわるとき（カード⇔本編・背景の変更）はクロスフェード
    if si > 0 and lt < 0.45:
        prev = segs[si - 1]
        if is_card(prev) != is_card(seg) or (not is_card(seg) and prev.bg != seg.bg):
            img = Image.blend(scene(script, prev, t), img, ease_io(lt / 0.45))
    if seg.text:
        k = ease_io(lt / 0.16)
        sub = fade_img(subtitle(seg.speaker, seg.text), k)
        dy = int((1 - k) * 14)
        img.alpha_composite(sub, (0, dy) if seg.speaker == "ナレ" else (0, H - 230 + dy))
    return img


def needed_sprites(script: dict, segs: list[Seg]) -> set[tuple]:
    combos = {("ふてにゃん/しっぽ", "", "n", False, "down")}
    for name, ex, ar in (("もちぽよ", "happy", "up"), ("ふてにゃん", "smug", "cross"),
                         ("もちぽよ", "sad", "down"), ("ふてにゃん", "grin", "wave")):
        for bl in (False, True):
            combos.add((name, ex, "n", bl, ar))
    for seg in segs:
        mouths = {"n"} | {v for _, _, v in seg.mouth} | {"u", "e"}
        for name in seg.after:
            for st in (seg.before[name], seg.after[name]):
                for bl in (False, True):
                    combos.add((name, st.expr, "n", bl, st.arms))
                    if name == seg.speaker:
                        for m in mouths:
                            combos.add((name, st.expr, m, bl, st.arms))
    return combos


def render(script: dict, out: Path, voice=None, preview: tuple[float, float] | None = None,
           workers: int = 4) -> Path:
    import multiprocessing as mp
    voice = voice or BlipVoice({"もちぽよ": 620, "ふてにゃん": 380, "ナレ": 500})
    segs, audio, _ = build(script, voice)
    total = segs[-1].start + segs[-1].dur
    t0, t1 = preview or (0, total)
    n_new = sprites.prewarm(needed_sprites(script, segs), workers)
    print(f"  キャラの絵: {n_new}枚を新しく描きました", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = int((t1 - t0) * FPS)
    starts = [segs[i].start for i in range(len(segs))]

    def work(k: int, lo: int, hi: int, path: str):
        import bisect
        ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-tune", "animation",
             "-crf", "16", "-pix_fmt", "yuv420p", "-r", str(FPS), path], stdin=subprocess.PIPE)
        for i in range(lo, hi):
            t = t0 + i / FPS
            si = max(0, bisect.bisect_right(starts, t) - 1)
            ff.stdin.write(frame(script, segs, si, t).convert("RGB").tobytes())
            if k == 0 and (i - lo) % 300 == 0:
                print(f"  {100 * (i - lo) / max(1, hi - lo):5.1f}%", flush=True)
        ff.stdin.close()
        ff.wait()

    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        pcm = (audio[int(t0 * SR):int(t1 * SR)] * 32767).astype(np.int16)
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        bounds = [n * k // workers for k in range(workers + 1)]
        parts = [str(Path(tmp) / f"part{k}.mp4") for k in range(workers)]
        ctx = mp.get_context("fork")
        procs = [ctx.Process(target=work, args=(k, bounds[k], bounds[k + 1], parts[k])) for k in range(workers)]
        for p in procs:
            p.start()
        for p in procs:
            p.join()
            if p.exitcode != 0:
                raise SystemExit("書き出しに失敗しました")
        lst = Path(tmp) / "list.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in parts))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-i", str(wav), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                        "-shortest", "-movflags", "+faststart", str(out)], check=True)
    return out


def make_voice(script: dict, engine: str):
    """engine: 'blip'（仮の声）/ 'voicevox'（本番）/ 'auto'（VOICEVOXがあれば使う）"""
    if engine in ("voicevox", "auto"):
        v = VoicevoxVoice(script.get("voicevox", {}), script.get("voicevox_url", "http://127.0.0.1:50021"))
        if v.available():
            return v, "voicevox"
        if engine == "voicevox":
            raise SystemExit("VOICEVOXエンジンにつながりません（VOICEVOXアプリを起動してください）")
    return BlipVoice({"もちぽよ": 620, "ふてにゃん": 380, "ナレ": 500}), "blip"
