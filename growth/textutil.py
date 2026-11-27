"""X（旧Twitter）の文字数カウントなど、テキストまわりの小道具。"""
from __future__ import annotations

import re

X_LIMIT = 280  # 半角換算。日本語は1文字=2なので全角140文字
URL_WEIGHT = 23
_URL_RE = re.compile(r"https?://\S+")
_LIGHT_RANGES = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))


def _char_weight(ch: str) -> int:
    cp = ord(ch)
    return 1 if any(lo <= cp <= hi for lo, hi in _LIGHT_RANGES) else 2


def x_length(text: str) -> int:
    """Xの重み付き文字数（URLは一律23、日本語は2）を返す。"""
    total = 0
    pos = 0
    for m in _URL_RE.finditer(text):
        total += sum(_char_weight(c) for c in text[pos:m.start()])
        total += URL_WEIGHT
        pos = m.end()
    total += sum(_char_weight(c) for c in text[pos:])
    return total


def fits_x(text: str, limit: int = X_LIMIT) -> bool:
    return x_length(text) <= limit


def truncate_x(text: str, limit: int = X_LIMIT, suffix: str = "…") -> str:
    """Xの文字数制限に収まるよう末尾を切る（URLを含まない文章向け）。"""
    if x_length(text) <= limit:
        return text
    budget = limit - x_length(suffix)
    out, used = [], 0
    for ch in text:
        w = _char_weight(ch)
        if used + w > budget:
            break
        out.append(ch)
        used += w
    return "".join(out).rstrip() + suffix


def percentages(votes: dict[str, int]) -> dict[str, int]:
    """合計がちょうど100になる整数パーセント（最大剰余法）。"""
    total = sum(votes.values())
    if total == 0:
        return {k: 0 for k in votes}
    raw = {k: v * 100 / total for k, v in votes.items()}
    floored = {k: int(r) for k, r in raw.items()}
    rest = 100 - sum(floored.values())
    order = sorted(votes, key=lambda k: (raw[k] - floored[k], votes[k]), reverse=True)
    for k in order[:rest]:
        floored[k] += 1
    return floored
