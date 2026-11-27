"""投票ポストと結果発表ポスト。

- 投票の締め切りを毎日同じ時刻（config の poll.deadline）にそろえる
- 結果発表は「◯%の人が選んだ展開」と数字を出す
- 少数派の選択肢が勝った回は「まさかの展開」として目立たせる
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from .config import Config
from .textutil import percentages, truncate_x

MIN_POLL_MINUTES = 5
MAX_POLL_MINUTES = 7 * 24 * 60


def next_deadline(post_at: datetime, deadline: time, min_hours: float = 12) -> datetime:
    """post_at から見て、少なくとも min_hours 以上あとの「いつもの締め切り時刻」。"""
    candidate = post_at.replace(hour=deadline.hour, minute=deadline.minute, second=0, microsecond=0)
    while candidate - post_at < timedelta(hours=min_hours):
        candidate += timedelta(days=1)
    return candidate


def poll_duration_minutes(post_at: datetime, deadline_at: datetime) -> int:
    minutes = int((deadline_at - post_at).total_seconds() // 60)
    return max(MIN_POLL_MINUTES, min(MAX_POLL_MINUTES, minutes))


def _deadline_time(cfg: Config) -> time:
    return time.fromisoformat(cfg.poll.get("deadline", "21:00"))


def build_poll_post(cfg: Config, poll: dict, post_at: datetime) -> tuple[str, list[str], int, datetime]:
    """投票ポストの本文・選択肢・投票時間（分）・締め切り日時を返す。"""
    deadline_at = next_deadline(post_at, _deadline_time(cfg), cfg.poll.get("min_hours", 12))
    minutes = poll_duration_minutes(post_at, deadline_at)
    options = [o[:25] for o in poll["options"]][:4]  # Xの投票は4択・各25文字まで
    char = cfg.character(poll.get("character", ""))
    lines = [
        f"【第{poll['episode']}話】{poll.get('title', '')}".rstrip(),
        poll.get("teaser", ""),
        f"Q. {poll['question']}",
        f"⏰ 締め切りは{deadline_at.month}/{deadline_at.day} {deadline_at:%H:%M}。結果は締め切り直後に発表！",
    ]
    if char:
        lines.append(char.signature)
    if cfg.hashtag:
        lines.append(cfg.hashtag)
    text = "\n".join(l for l in lines if l)
    return truncate_x(text), options, minutes, deadline_at


@dataclass
class PollResult:
    votes: dict[str, int]
    adopted: str
    percents: dict[str, int]
    upset: bool
    upset_reason: str

    @property
    def total(self) -> int:
        return sum(self.votes.values())


def analyze_result(poll: dict) -> PollResult:
    """投票結果を集計し「まさかの展開」かどうかを判定する。

    まさかの展開とみなすのは次のどれか:
      1. 採用した展開（adopted）が得票1位ではない（＝少数派の選択肢が勝った）
      2. 途中経過（interim）で負けていた選択肢が逆転して1位になった
      3. （任意）採用した展開の得票率が upset_threshold（%）未満だった。
         既定は 0 ＝使わない。4択だと1位でも30%台はよくあるため
    """
    votes = {k: int(v) for k, v in poll["results"].items()}
    pct = percentages(votes)
    top = max(votes, key=votes.get)
    adopted = poll.get("adopted") or top
    threshold = int(poll.get("upset_threshold", 0))

    interim = poll.get("interim") or {}
    interim_top = max(interim, key=interim.get) if interim else None

    if adopted != top:
        reason = f"得票1位は「{top}」（{pct[top]}%）。でも物語は少数派の「{adopted}」へ"
    elif interim_top and interim_top != adopted:
        reason = f"途中経過では「{interim_top}」がリード。最後に「{adopted}」が大逆転"
    elif pct[adopted] < threshold:
        reason = f"「{adopted}」を選んだのは{pct[adopted]}%。{100 - pct[adopted]}%の人は別の展開を予想"
    else:
        reason = ""
    return PollResult(votes, adopted, pct, bool(reason), reason)


def build_result_post(cfg: Config, poll: dict) -> tuple[str, PollResult]:
    r = analyze_result(poll)
    ranking = sorted(r.votes, key=r.votes.get, reverse=True)
    bars = [f"{'👉' if o == r.adopted else '・'}{o} {r.percents[o]}%" for o in ranking]
    if r.upset:
        head = f"🚨【まさかの展開】第{poll['episode']}話の結果発表🚨"
        body = [r.upset_reason]
    else:
        head = f"📣第{poll['episode']}話の結果発表"
        body = [f"{r.percents[r.adopted]}%の人が選んだ展開「{r.adopted}」に決定！"]
    lines = [head, *body, *bars, f"投票してくれた{r.total:,}人、ありがとう！続きは次回",
             cfg.hashtag]
    return truncate_x("\n".join(l for l in lines if l)), r
