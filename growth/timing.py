"""投稿する時間帯ごとの反応を毎週比べ、反応の良い時間帯に寄せていく。"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from .store import to_int


def engagement(row: dict) -> int:
    return sum(to_int(row.get(k)) for k in ("likes", "reposts", "replies", "quotes", "poll_votes"))


def engagement_rate(row: dict) -> float:
    imp = to_int(row.get("impressions"))
    return engagement(row) / imp if imp else 0.0


@dataclass
class HourStat:
    hour: int
    posts: int
    median_rate: float
    median_impressions: float


def hourly_stats(posts: list[dict], start: datetime, end: datetime) -> dict[int, HourStat]:
    buckets: dict[int, list[dict]] = defaultdict(list)
    for p in posts:
        if start <= p["_at"] < end:
            buckets[p["_at"].hour].append(p)
    return {
        h: HourStat(h, len(rows), median(engagement_rate(r) for r in rows),
                    median(to_int(r.get("impressions")) for r in rows))
        for h, rows in buckets.items()
    }


def allowed_post_hours(deadline_hour: int, min_hours: int) -> set[int]:
    """投票ポストを出してよい時刻。前の回の結果発表（締め切り）のあとに出し、
    次の締め切りまで min_hours 以上あけられる時刻だけ。例: 21時締め切り・12時間なら 21〜9時。"""
    return {(deadline_hour + k) % 24 for k in range(0, 24 - min_hours + 1)}


def best_hour(stats: dict[int, HourStat], min_posts: int = 2, allowed: set[int] | None = None) -> int | None:
    ok = [s for s in stats.values() if s.posts >= min_posts and (allowed is None or s.hour in allowed)]
    return max(ok, key=lambda s: s.median_rate).hour if ok else None


def shift_toward(current: int, target: int, max_step: int = 1, allowed: set[int] | None = None) -> int:
    """いきなり大きく変えず、1週間に max_step 時間ずつ寄せる。

    allowed（連続した時間帯）が与えられたら、その範囲の中だけを動く。
    """
    if not allowed or len(allowed) >= 24:
        diff = (target - current + 12) % 24 - 12
        return (current + max(-max_step, min(max_step, diff))) % 24
    first = next(h for h in allowed if (h - 1) % 24 not in allowed)
    arc = [(first + k) % 24 for k in range(len(allowed))]
    if current not in allowed:  # 範囲外にいたら、まず一番近い端へ
        return min(arc, key=lambda h: min((h - current) % 24, (current - h) % 24))
    i, j = arc.index(current), arc.index(target)
    return arc[i + max(-max_step, min(max_step, j - i))]


def weekly_timing_report(posts: list[dict], now: datetime, current_hour: int,
                         min_posts: int = 2, max_step: int = 1,
                         allowed: set[int] | None = None) -> tuple[str, int]:
    this_week = hourly_stats(posts, now - timedelta(days=7), now)
    last_week = hourly_stats(posts, now - timedelta(days=14), now - timedelta(days=7))
    target = best_hour(this_week, min_posts, allowed)
    new_hour = shift_toward(current_hour, target, max_step, allowed) if target is not None else current_hour

    lines = ["## 時間帯ごとの反応（反応率＝いいね・リポスト・返信・引用・投票 ÷ 表示回数）", "",
             "| 時間帯 | 今週の投稿数 | 今週の反応率 | 先週の反応率 | 変化 |", "|---|---|---|---|---|"]
    for h in sorted(set(this_week) | set(last_week)):
        tw, lw = this_week.get(h), last_week.get(h)
        tw_s = f"{tw.median_rate:.1%}" if tw else "-"
        lw_s = f"{lw.median_rate:.1%}" if lw else "-"
        delta = f"{(tw.median_rate - lw.median_rate) * 100:+.1f}pt" if tw and lw else "-"
        lines.append(f"| {h:02d}時台 | {tw.posts if tw else 0} | {tw_s} | {lw_s} | {delta} |")
    lines.append("")
    if allowed is not None and len(allowed) < 24:
        first = next(h for h in allowed if (h - 1) % 24 not in allowed)
        last = (first + len(allowed) - 1) % 24
        lines.append(f"※投票ポストは前回の結果発表のあとに出すため、{first:02d}〜{last:02d}時台の中から選んでいます。")
    if target is None:
        lines.append(f"今週は比べられるだけの投稿（1時間帯あたり{min_posts}件以上）がありませんでした。投稿時刻は{current_hour:02d}時のまま。")
    elif new_hour == current_hour:
        lines.append(f"今週いちばん反応が良かったのは{target:02d}時台。いまの投稿時刻{current_hour:02d}時のままでOK。")
    else:
        lines.append(f"今週いちばん反応が良かったのは{target:02d}時台。投稿時刻を{current_hour:02d}時 → **{new_hour:02d}時** に寄せます"
                     f"（急に変えないよう週{max_step}時間ずつ）。")
    return "\n".join(lines), new_hour
