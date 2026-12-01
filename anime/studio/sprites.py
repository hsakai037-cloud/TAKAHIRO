"""キャラの絵をディスクにキャッシュする（一度描いた表情は次から一瞬で使える）。

描くのは 1200px、保存は SPR_PX（ズームしても粗くならない大きさ）。
"""
from __future__ import annotations

import hashlib
import multiprocessing as mp
from functools import lru_cache
from pathlib import Path

from PIL import Image

from . import chars

SPR_PX = 840
CACHE = Path(__file__).resolve().parent.parent / ".cache" / "sprites"
VERSION = "v2"


def _key(name, expr, mouth, blink, arms) -> Path:
    h = hashlib.md5(f"{VERSION}|{name}|{expr}|{mouth}|{blink}|{arms}".encode()).hexdigest()[:16]
    return CACHE / f"{h}.png"


def _draw(name, expr, mouth, blink, arms) -> Image.Image:
    if name == "もちぽよ":
        arms = arms if arms in ("down", "up", "mouth", "point") else "down"
        img = chars.mochipoyo(expr, mouth, blink, arms, shadow=False)
    elif name == "ふてにゃん":
        arms = arms if arms in ("down", "reach", "cross", "wave") else "down"
        img = chars.futenyan(expr, mouth, blink, arms, tail=None, shadow=False)
    else:  # "ふてにゃん/しっぽ"
        img = chars.futenyan_tail()
    return img.resize((SPR_PX, SPR_PX), Image.LANCZOS)


@lru_cache(maxsize=1024)
def get(name: str, expr: str = "", mouth: str = "n", blink: bool = False, arms: str = "down") -> Image.Image:
    path = _key(name, expr, mouth, blink, arms)
    if path.exists():
        return Image.open(path).convert("RGBA")
    img = _draw(name, expr, mouth, blink, arms)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return img


def _warm(args):
    get(*args)
    return 1


def prewarm(combos: set[tuple], workers: int = 4) -> int:
    """必要な絵を、まだ無いものだけ並列で描いておく。"""
    todo = [c for c in combos if not _key(*c).exists()]
    if todo:
        with mp.get_context("fork").Pool(workers) as pool:
            pool.map(_warm, todo, chunksize=2)
    return len(todo)
