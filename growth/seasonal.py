"""季節の行事に合わせた回を、前もって予約投稿に入れる。"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

from .config import Config


def upcoming_events(cfg: Config, today: date) -> list[dict]:
    """今日が「準備期間（lead_days）」に入っている行事を、行事の日付つきで返す。"""
    found = []
    for ev in cfg.seasonal:
        for year in (today.year, today.year + 1):
            try:
                d = date(year, ev["month"], ev["day"])
            except ValueError:
                continue
            lead = ev.get("lead_days", 14)
            if d - timedelta(days=lead) <= today <= d:
                found.append({**ev, "date": d})
                break
    return sorted(found, key=lambda e: e["date"])


def build_seasonal_post(cfg: Config, ev: dict, post_hour: int) -> tuple[str, datetime, str]:
    """季節回の告知ポスト（本文・投稿予定日時・id）。"""
    chars = cfg.characters
    char = next((c for c in chars if c.name == ev.get("character")), chars[0] if chars else None)
    lines = [f"🎉{ev['name']}スペシャル回🎉", ev.get("theme", "")]
    if char:
        lines.append(char.signature)
    if cfg.hashtag:
        lines.append(cfg.hashtag)
    lines.append(f"#{ev['name']}")
    at = datetime.combine(ev["date"], time(hour=post_hour), tzinfo=cfg.tz)
    item_id = f"seasonal-{ev['date'].isoformat()}-{ev['name']}"
    return "\n".join(l for l in lines if l), at, item_id
