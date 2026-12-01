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

from . import chars, stage
from .voice import SR, BlipVoice, VoicevoxVoice

W, H, FPS = 1920, 1080, 30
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
@lru_cache(maxsize=512)
def sprite(name: str, expr: str, mouth: str, blink: bool, arms: str, tail: int) -> Image.Image:
    if name == "もちぽよ":
        img = chars.mochipoyo(expr, mouth, blink, arms if arms in ("down", "up", "mouth", "point") else "down")
    else:
        img = chars.futenyan(expr, mouth, blink, arms if arms in ("down", "reach", "cross", "wave") else "down", tail)
    return img.resize((CHAR_PX, CHAR_PX), Image.LANCZOS)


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


def card(script: dict, kind: str, lt: float) -> Image.Image:
    img = stage.background("card").copy()
    d = ImageDraw.Draw(img)
    k = ease(lt / 0.6)
    if kind == "title":
        d.text((W / 2, 300), script["title"], font=font(int(130 * (0.6 + 0.4 * k))), fill=(235, 95, 120),
               anchor="mm", stroke_width=14, stroke_fill="white")
        if lt > 0.6:
            d.text((W / 2, 470), f"第{script['episode']}話「{script['subtitle']}」", font=font(70),
                   fill=(110, 80, 90), anchor="mm", stroke_width=8, stroke_fill="white")
        bob = math.sin(lt * 4) * 12
        img.alpha_composite(sprite("もちぽよ", "happy", "n", False, "up", 0), (420, 470 + int(bob)))
        img.alpha_composite(sprite("ふてにゃん", "smug", "n", False, "cross", 1), (900, 470 - int(bob)))
    else:
        poll = script.get("poll", {})
        d.rounded_rectangle([480, 90, 1440, 760], radius=50, fill=(255, 255, 255), outline=(200, 140, 150), width=8)
        d.text((W / 2, 190), poll.get("question", "つぎ どうする？"), font=font(84), fill=(235, 95, 120), anchor="mm")
        for i, opt in enumerate(poll.get("options", [])):
            kk = ease((lt - 0.3 - i * 0.2) / 0.4)
            if kk <= 0:
                continue
            y = 310 + i * 130
            d.rounded_rectangle([560, y - 50, 1360, y + 50], radius=40, fill=(255, 240, 240), outline=(200, 140, 150), width=5)
            d.text((W / 2, y), f"{'ABCD'[i]}  {opt}", font=font(int(56 * kk) + 1), fill=(90, 60, 70), anchor="mm")
        d.text((W / 2, 700), poll.get("note", "Xの投票で つづきが きまるよ"), font=font(52), fill=(110, 80, 90), anchor="mm")
        d.text((W / 2, 1010), "チャンネル登録 と フォロー で つづきを みてね", font=font(56), fill=(235, 95, 120),
               anchor="mm", stroke_width=8, stroke_fill="white")
        img.alpha_composite(sprite("もちぽよ", "sad", "n", int(lt * 10) % 31 == 0, "down", 0), (-110, 440))
        img.alpha_composite(sprite("ふてにゃん", "grin", "n", False, "wave", int(round(math.sin(lt * 3) * 2))), (1420, 440))
    return img


def frame(script: dict, seg: Seg, t: float) -> Image.Image:
    lt = t - seg.start
    if seg.item.get("card"):
        return card(script, seg.item["card"], lt)
    img = stage.background(seg.bg).copy()
    if seg.prop:
        p = stage.prop(seg.prop).resize((620, 620), Image.LANCZOS)
        img.alpha_composite(p, (W // 2 - 310, 470))
    m = ease(lt / 0.55)
    acts = " ".join(seg.item.get("act", []))
    head_pos = {}
    for name, a in seg.after.items():
        b = seg.before[name]
        if not (a.visible or b.visible):
            continue
        x = b.x + (a.x - b.x) * m
        talking = name == seg.speaker and seg.voice_len and 0.15 <= lt <= 0.15 + seg.voice_len
        y = GROUND - CHAR_PX + 40
        sx = sy = 1.0
        # 待機: ゆっくり呼吸
        br = math.sin(t * 2.2 + (0 if name == "もちぽよ" else 1.7))
        sy += 0.012 * br
        sx -= 0.008 * br
        if talking:
            y -= abs(math.sin(lt * 9)) * 10
        if f"{name} jump" in acts and lt < 0.6:
            y -= math.sin(math.pi * lt / 0.6) * 150
            sy += 0.08 * math.sin(math.pi * lt / 0.6)
        if f"{name} shake" in acts and lt < 0.8:
            x += math.sin(lt * 70) * 14
        if (f"{name} enter" in acts or f"{name} exit" in acts) and lt < 0.55:
            y -= abs(math.sin(lt * 18)) * 18
        blink = (t + (0.9 if name == "ふてにゃん" else 0)) % 3.7 < 0.13
        mouth = mouth_at(seg, lt) if talking else "n"
        tail = int(round(math.sin(t * 2.5) * 2)) if name == "ふてにゃん" else 0
        spr = sprite(name, a.expr if lt > 0.12 or name == seg.speaker else b.expr, mouth, blink, a.arms, tail)
        if abs(sx - 1) > 0.002 or abs(sy - 1) > 0.002:
            spr = spr.resize((int(CHAR_PX * sx), int(CHAR_PX * sy)), Image.BILINEAR)
        px = int(x - spr.width / 2)
        py = int(y + CHAR_PX - spr.height)
        img.alpha_composite(spr, (max(-spr.width + 1, min(W - 1, px)), py)) if -spr.width < px < W else None
        head_pos[name] = (x, py + 150)
    if seg.item.get("fx") and seg.speaker in head_pos:
        draw_fx(img, seg.item["fx"], *head_pos[seg.speaker], lt)
    # カメラ（ズーム）
    target = seg.zoom
    if target or seg.prev_zoom:
        k = ease(lt / 0.5)
        z_from = 1.3 if seg.prev_zoom else 1.0
        z_to = 1.3 if target else 1.0
        z = z_from + (z_to - z_from) * k
        who = target or seg.prev_zoom
        cx, cy = head_pos.get(who, (W / 2, H / 2))[0], 560
        if z > 1.001:
            w, h = W / z, H / z
            x0 = min(max(cx - w / 2, 0), W - w)
            y0 = min(max(cy - h / 2, 0), H - h)
            img = img.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + w, y0 + h))
    if seg.text:
        sub = subtitle(seg.speaker, seg.text)
        img.alpha_composite(sub, (0, 0) if seg.speaker == "ナレ" else (0, H - 230))
    return img


def render(script: dict, out: Path, voice=None, preview: tuple[float, float] | None = None) -> Path:
    voice = voice or BlipVoice({"もちぽよ": 620, "ふてにゃん": 380, "ナレ": 500})
    segs, audio, _ = build(script, voice)
    total = segs[-1].start + segs[-1].dur
    t0, t1 = preview or (0, total)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "a.wav"
        pcm = (audio[int(t0 * SR):int(t1 * SR)] * 32767).astype(np.int16)
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        ff = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
             "-r", str(FPS), "-i", "-", "-i", str(wav), "-c:v", "libx264", "-preset", "medium", "-crf", "19",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest",
             "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
        i, si = 0, 0
        n = int((t1 - t0) * FPS)
        for i in range(n):
            t = t0 + i / FPS
            while si + 1 < len(segs) and segs[si + 1].start <= t:
                si += 1
            ff.stdin.write(frame(script, segs[si], t).convert("RGB").tobytes())
            if i % 600 == 0:
                print(f"  {t:6.1f}s / {t1:.1f}s", flush=True)
        ff.stdin.close()
        ff.wait()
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
