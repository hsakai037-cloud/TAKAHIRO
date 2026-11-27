"""交流の補助: 参加してくれた人の一覧と返信の下書き。

ここでは何も送信しない。下書きを確認して、送るのは手で行う。
※ Xの仕様で「投票した人」が誰かはAPIでも分からない。
  一覧に出るのは、返信・引用・メンションで参加してくれた人と、
  コメントの中で「◯にした！」と投票先を書いてくれた人。
"""
from __future__ import annotations

import re
from collections import OrderedDict
from datetime import datetime, timedelta

from .config import Config

_QUESTION = re.compile(r"[?？]|ですか|ますか|かな|でしょうか|教えて")
_PRAISE = ("かわいい", "可愛い", "好き", "癒", "最高", "楽しみ", "面白", "おもしろ", "すてき", "素敵", "好きです")


def collect_participants(interactions: list[dict], start: datetime, end: datetime, tz) -> "OrderedDict[str, dict]":
    from .store import parse_dt

    people: "OrderedDict[str, dict]" = OrderedDict()
    for it in sorted(interactions, key=lambda x: x["created_at"]):
        at = parse_dt(it["created_at"], tz)
        if not (start <= at < end):
            continue
        p = people.setdefault(it["user"], {"user": it["user"], "name": it.get("name", ""), "items": []})
        p["items"].append({**it, "_at": at})
    return people


def detect_vote(text: str, options: list[str]) -> str | None:
    for o in options:
        if o and o in text:
            return o
    m = re.search(r"([A-DＡ-Ｄ])(?:に|を|で)?(?:した|しま|投票|入れ|一票|選)", text)
    if m:
        idx = "ABCDＡＢＣＤ".index(m.group(1)) % 4
        return options[idx] if idx < len(options) else None
    return None


def draft_reply(cfg: Config, person: dict, item: dict, first_time: bool, options: list[str]) -> tuple[str, str]:
    """返信の下書きと、その下書きを作った理由（分類）を返す。"""
    text = item.get("text", "")
    name = person.get("name") or person["user"]
    main = cfg.characters[0] if cfg.characters else None
    sign = f"{main.emoji}{main.catchphrase}" if main else ""
    deadline = cfg.poll.get("deadline", "21:00")
    vote = detect_vote(text, options)

    greet = "はじめまして！" if first_time else ""
    if _QUESTION.search(text):
        kind = "質問"
        msg = "質問ありがとうございます！【ここに答えを書く】"
    elif vote:
        kind = "投票先の報告"
        msg = f"「{vote}」を選んでくれたんですね！結果は{deadline}に発表します、お楽しみに"
    elif any(w in text for w in _PRAISE):
        kind = "感想"
        msg = "うれしいお言葉ありがとうございます！これからも見守ってください"
    else:
        kind = "その他"
        msg = "コメントありがとうございます！"
    if first_time:
        kind += "・はじめての参加"
    body = f"{name}さん、{greet}{msg}"
    return f"{body}　{sign}".rstrip("　"), kind


def daily_engagement_report(cfg: Config, interactions: list[dict], seen: dict, now: datetime,
                            options_by_episode: dict[int, list[str]]) -> tuple[str, dict]:
    """前日分（24時間）の参加者一覧と返信下書きのMarkdown。seen（常連記録）も更新して返す。"""
    start = now - timedelta(days=1)
    people = collect_participants(interactions, start, now, cfg.tz)
    lines = [f"# 交流メモ {now:%Y-%m-%d}", "",
             f"対象: {start:%m/%d %H:%M} 〜 {now:%m/%d %H:%M}　参加してくれた人: **{len(people)}人**", "",
             "> 送信はしていません。内容を確認・手直ししてから、手で返信してください。",
             "> Xの仕様上、投票しただけの人は誰か分かりません（コメントで投票先を書いてくれた人は分かります）。", ""]
    if not people:
        lines.append("この期間の返信・引用・メンションはありませんでした。")

    new_seen = dict(seen)
    for user, p in people.items():
        first_time = user not in seen
        record = new_seen.get(user, {"days": 0, "first": f"{now:%Y-%m-%d}"})
        record = {**record, "days": record["days"] + 1, "last": f"{now:%Y-%m-%d}"}
        new_seen[user] = record
        badge = "🆕はじめて" if first_time else f"常連（{record['days']}日目）"
        lines += [f"## @{user} {p['name']}　{badge}", ""]
        for i, it in enumerate(p["items"]):
            ep = it.get("episode")
            options = options_by_episode.get(int(ep), []) if ep is not None else \
                next(iter(options_by_episode.values()), [])
            draft, kind = draft_reply(cfg, p, it, first_time and i == 0, options)
            link = f" {it['url']}" if it.get("url") else ""
            lines += [f"- [ ] {it.get('kind', 'reply')} {it['_at']:%H:%M}{link}",
                      f"  - もらった言葉: {it.get('text', '')}",
                      f"  - 分類: {kind}",
                      f"  - 返信の下書き: {draft}", ""]
    return "\n".join(lines), new_seen
