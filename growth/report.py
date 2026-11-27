"""毎週の振り返り: フォロワーが増えた投稿・減った投稿の上位3つと、その理由の分析。

投稿ごとのフォロワー増減は、次のどちらかで求める。
  1. posts.csv に follows（とあれば unfollows）列がある → その値（Xのアナリティクス書き出し）
  2. 無ければ follower_snapshots.csv（定期的に記録したフォロワー数）から、
     その投稿から次の投稿まで（最大24時間）の増減を、その投稿の分とみなす
どちらも「その投稿のおかげ」と断定はできない。理由はあくまで傾向の手がかり。
"""
from __future__ import annotations

from bisect import bisect_right
from datetime import datetime, timedelta
from statistics import median

from .store import to_int
from .timing import engagement_rate

KIND_LABEL = {"poll": "投票", "result": "結果発表", "upset": "まさかの展開", "recap": "あらすじ",
              "seasonal": "季節回", "campaign": "参加型企画", "video": "動画", "other": "その他"}
WEEKDAYS = "月火水木金土日"


def attribute_follower_delta(posts: list[dict], snapshots: list[tuple[datetime, int]],
                             window: timedelta = timedelta(hours=24)) -> None:
    """各投稿に _delta（フォロワー増減）を付ける。"""
    snaps = sorted(snapshots)
    times = [t for t, _ in snaps]

    def count_at(t: datetime) -> int | None:
        i = bisect_right(times, t) - 1
        return snaps[i][1] if i >= 0 else None

    ordered = sorted(posts, key=lambda p: p["_at"])
    for i, p in enumerate(ordered):
        if p.get("follows") not in (None, ""):
            p["_delta"] = to_int(p["follows"]) - to_int(p.get("unfollows"))
            continue
        end = p["_at"] + window
        if i + 1 < len(ordered):
            end = min(end, ordered[i + 1]["_at"])
        before, after = count_at(p["_at"]), count_at(end)
        p["_delta"] = (after - before) if before is not None and after is not None else None


def _reasons(p: dict, base: dict, best_hours: set[int], gained: bool) -> list[str]:
    r = []
    imp = to_int(p.get("impressions"))
    if base["imp"] and imp:
        ratio = imp / base["imp"]
        if ratio >= 1.5:
            r.append(f"表示回数が週の中央値の{ratio:.1f}倍（{imp:,}回）。多くの人の目に触れた")
        elif ratio <= 0.6:
            r.append(f"表示回数が週の中央値の{ratio:.1f}倍（{imp:,}回）と少なめ")
    rate = engagement_rate(p)
    if base["rate"]:
        if rate >= base["rate"] * 1.3:
            r.append(f"反応率{rate:.1%}（中央値{base['rate']:.1%}）。見た人が参加したくなった")
        elif rate <= base["rate"] * 0.7:
            r.append(f"反応率{rate:.1%}（中央値{base['rate']:.1%}）。見た人の反応が薄かった")
    kind = p.get("kind") or "other"
    label = KIND_LABEL.get(kind, kind)
    if kind == "upset":
        r.append("「まさかの展開」回。意外性は拡散されやすい" if gained else "「まさかの展開」回。期待と違ってがっかりした人がいたかも")
    elif kind in ("seasonal", "campaign", "recap"):
        r.append(f"{label}の投稿。" + ("はじめての人が入りやすい内容" if gained else "いつもの話の流れと違い、合わない人がいたかも"))
    elif kind == "video":
        r.append("動画つき。" + ("目に留まりやすい" if gained else "長さや最初の数秒を見直す余地あり"))
    hour = p["_at"].hour
    if hour in best_hours:
        r.append(f"{hour:02d}時台（今週反応の良い時間帯）に投稿")
    elif not gained:
        r.append(f"{hour:02d}時台（今週反応の良い時間帯ではない）に投稿")
    if p.get("character"):
        r.append(f"主役は{p['character']}")
    return r or ["数字の上ではほかの投稿と大きな違いなし（外部からの流入や偶然の可能性）"]


def weekly_report(posts: list[dict], now: datetime, best_hours: set[int], top_n: int = 3) -> str:
    week = [p for p in posts if now - timedelta(days=7) <= p["_at"] < now and p.get("_delta") is not None]
    lines = [f"# 今週の振り返り（{(now - timedelta(days=7)):%m/%d}〜{(now - timedelta(days=1)):%m/%d}）", ""]
    if not week:
        return "\n".join(lines + ["今週は集計できる投稿がありませんでした（posts.csv / follower_snapshots.csv を確認）。"])

    total = sum(p["_delta"] for p in week)
    base = {"imp": median(to_int(p.get("impressions")) for p in week),
            "rate": median(engagement_rate(p) for p in week)}
    lines += [f"- 投稿数: {len(week)}件　フォロワー増減の合計: **{total:+,}人**",
              f"- 表示回数の中央値: {base['imp']:,.0f}回　反応率の中央値: {base['rate']:.1%}", ""]

    def section(title: str, rows: list[dict], gained: bool):
        out = [f"## {title}", ""]
        if not rows:
            return out + ["該当なし", ""]
        for rank, p in enumerate(rows, 1):
            text = (p.get("text") or "").replace("\n", " ")[:60]
            when = f"{p['_at']:%m/%d}({WEEKDAYS[p['_at'].weekday()]}) {p['_at']:%H:%M}"
            url = f" {p['url']}" if p.get("url") else ""
            out += [f"### {rank}. {p['_delta']:+,}人　{when}　{KIND_LABEL.get(p.get('kind') or 'other', p.get('kind'))}{url}",
                    f"> {text}", ""]
            out += [f"- {why}" for why in _reasons(p, base, best_hours, gained)]
            out.append("")
        return out

    ranked = sorted(week, key=lambda p: p["_delta"], reverse=True)
    lines += section("フォロワーが増えた投稿 上位3", [p for p in ranked if p["_delta"] > 0][:top_n], True)
    lines += section("フォロワーが減った投稿 上位3", [p for p in reversed(ranked) if p["_delta"] < 0][:top_n], False)

    # 投稿の種類ごとの平均
    by_kind: dict[str, list[int]] = {}
    for p in week:
        by_kind.setdefault(p.get("kind") or "other", []).append(p["_delta"])
    lines += ["## 投稿の種類ごとのフォロワー増減（1投稿あたり平均）", "", "| 種類 | 件数 | 平均 |", "|---|---|---|"]
    for k, ds in sorted(by_kind.items(), key=lambda kv: -sum(kv[1]) / len(kv[1])):
        lines.append(f"| {KIND_LABEL.get(k, k)} | {len(ds)} | {sum(ds) / len(ds):+.1f}人 |")
    lines += ["", "> 増減は「その投稿の後の時間帯」に起きたもので、投稿が原因と断定はできません。"
              "数週間続けて同じ傾向が出るかで判断してください。"]
    return "\n".join(lines)
