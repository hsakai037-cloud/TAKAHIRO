"""Xから数字を取ってきて data/ に書きたす（X APIの鍵があるときだけ動く）。

- フォロワー数 → data/follower_snapshots.csv に1行たす（毎時）
- 返信・引用・メンション → data/interactions.json にたす（毎日）
- 自分の投稿の数字 → data/posts.csv を更新（毎週）
"""
from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone

from .config import Config
from .outbox import Outbox, XClient
from .store import read_csv, read_json, write_json

POST_FIELDS = ["post_id", "posted_at", "kind", "character", "text", "impressions", "likes", "reposts",
               "replies", "quotes", "poll_votes", "follows", "unfollows", "url"]


def record_followers(cfg: Config, client: XClient, now: datetime) -> str:
    path = cfg.data_dir / "follower_snapshots.csv"
    new = not path.exists()
    followers = client.me()["followers"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["at", "followers"])
        w.writerow([now.isoformat(timespec="minutes"), followers])
    return f"フォロワー数を記録: {followers:,}人"


def fetch_interactions(cfg: Config, client: XClient, now: datetime) -> str:
    path = cfg.data_dir / "interactions.json"
    have = read_json(path, [])
    known = {i.get("id") for i in have}
    start = (now - timedelta(days=1, hours=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    got = [i for i in client.mentions(client.me()["id"], start) if i["id"] not in known]
    write_json(path, have + got)
    return f"返信・引用・メンションを{len(got)}件取得"


def update_post_metrics(cfg: Config, client: XClient) -> str:
    """outbox から投稿したもの（投稿の種類つき）の数字を posts.csv に反映する。"""
    path = cfg.data_dir / "posts.csv"
    rows = {r["post_id"]: r for r in read_csv(path)}
    posted = [i for i in Outbox(cfg.outbox_dir).items if i.status == "posted" and i.posted_id]
    metrics = client.metrics([i.posted_id for i in posted])
    for item in posted:
        m = metrics.get(item.posted_id)
        if not m:
            continue
        kind = "upset" if item.kind == "result" and item.meta.get("upset") else item.kind
        row = rows.setdefault(item.posted_id, {"post_id": item.posted_id, "posted_at": item.scheduled_at,
                                               "kind": kind, "text": item.text.split("\n")[0],
                                               "url": f"https://x.com/i/status/{item.posted_id}"})
        row.update({k: str(v) for k, v in m.items()})
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=POST_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows.values())
    return f"投稿の数字を更新: {len(metrics)}件"
