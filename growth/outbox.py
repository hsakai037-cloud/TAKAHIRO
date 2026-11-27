"""予約投稿の置き場（outbox/queue.json）と、Xへの送信。

自動で送ってよいのは「自分の作品の投稿」（投票・結果発表・あらすじ・季節回）だけ。
他の人への返信やフォローは、ここには入れない（下書きを out/ に出すだけ）。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .store import read_json, write_json
from .textutil import x_length, X_LIMIT

AUTO_KINDS = {"poll", "result", "recap", "seasonal", "campaign"}

# 作らないと決めているもの（Xの規約違反になるため）:
#   自動フォロー・自動フォロー解除・自動いいね・自動リポスト・自動DM
# XClient が書き込み（POST等）してよいのは「自分の新しい投稿」を作る /2/tweets だけ。
# 返信・引用・DM・フォロー・いいね・リポストのAPIは呼ばない（tests/test_policy.py で確認）。
ALLOWED_WRITE_URLS = frozenset({"https://api.x.com/2/tweets"})
ALLOWED_POST_FIELDS = frozenset({"text", "poll"})


@dataclass
class OutboxItem:
    id: str
    kind: str
    text: str
    scheduled_at: str
    poll_options: list[str] | None = None
    poll_duration_minutes: int | None = None
    status: str = "queued"  # queued / posted / failed
    posted_id: str | None = None
    note: str = ""
    meta: dict = field(default_factory=dict)


class Outbox:
    def __init__(self, directory: Path):
        self.path = directory / "queue.json"
        self.items = [OutboxItem(**d) for d in read_json(self.path, [])]

    def has(self, item_id: str) -> bool:
        return any(i.id == item_id for i in self.items)

    def add(self, item: OutboxItem) -> bool:
        """同じidがあれば追加しない（何度実行しても二重投稿にならない）。"""
        if item.kind not in AUTO_KINDS:
            raise ValueError(f"自動投稿してよい種類ではありません: {item.kind}")
        if x_length(item.text) > X_LIMIT:
            raise ValueError(f"文字数オーバー（{x_length(item.text)}/{X_LIMIT}）: {item.id}")
        if self.has(item.id):
            return False
        self.items.append(item)
        return True

    def due(self, now: datetime) -> list[OutboxItem]:
        return [i for i in self.items
                if i.status == "queued" and datetime.fromisoformat(i.scheduled_at) <= now]

    def save(self) -> None:
        write_json(self.path, [asdict(i) for i in self.items])


# --- X API v2 (OAuth 1.0a ユーザーコンテキスト) -----------------------------

def _pct(s: str) -> str:
    return urllib.parse.quote(s, safe="~-._")


class XClient:
    """POST /2/tweets だけを使う最小のクライアント（標準ライブラリのみ）。

    必要な環境変数: X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET
    """

    URL = "https://api.x.com/2/tweets"

    def __init__(self, key: str, secret: str, token: str, token_secret: str):
        self.key, self.secret, self.token, self.token_secret = key, secret, token, token_secret

    @classmethod
    def from_env(cls) -> "XClient | None":
        names = ["X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET"]
        vals = [os.environ.get(n) for n in names]
        return cls(*vals) if all(vals) else None

    def _auth_header(self, method: str, url: str, query: dict | None = None,
                     nonce: str | None = None, timestamp: str | None = None) -> str:
        oauth = {
            "oauth_consumer_key": self.key,
            "oauth_nonce": nonce or secrets.token_hex(16),
            "oauth_signature_method": "HMAC-SHA1",
            "oauth_timestamp": timestamp or str(int(time.time())),
            "oauth_token": self.token,
            "oauth_version": "1.0",
        }
        signed = {**oauth, **(query or {})}
        params = "&".join(f"{_pct(k)}={_pct(v)}" for k, v in sorted(signed.items()))
        base = "&".join([method.upper(), _pct(url), _pct(params)])
        signing_key = f"{_pct(self.secret)}&{_pct(self.token_secret)}"
        sig = base64.b64encode(hmac.new(signing_key.encode(), base.encode(), hashlib.sha1).digest()).decode()
        oauth["oauth_signature"] = sig
        return "OAuth " + ", ".join(f'{_pct(k)}="{_pct(v)}"' for k, v in sorted(oauth.items()))

    def post(self, item: OutboxItem) -> str:
        body: dict = {"text": item.text}
        if item.poll_options:
            body["poll"] = {"options": item.poll_options,
                            "duration_minutes": item.poll_duration_minutes or 1440}
        self._check_write("POST", self.URL, body)
        req = urllib.request.Request(
            self.URL, data=json.dumps(body).encode(), method="POST",
            headers={"Authorization": self._auth_header("POST", self.URL),
                     "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read())["data"]["id"]

    @staticmethod
    def _check_write(method: str, url: str, body: dict) -> None:
        """自分の新しい投稿以外の書き込みを止める安全装置。"""
        if method != "POST" or url not in ALLOWED_WRITE_URLS:
            raise PermissionError(f"この書き込みは作らない決まりです: {method} {url}")
        extra = set(body) - ALLOWED_POST_FIELDS
        if extra:
            raise PermissionError(f"返信・引用などは自動で送らない決まりです: {sorted(extra)}")

    def _get(self, path: str, query: dict) -> dict:
        url = f"https://api.x.com/2/{path}"
        req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(query)}" if query else url,
                                     headers={"Authorization": self._auth_header("GET", url, query)})
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read())

    def me(self) -> dict:
        """自分のid・フォロワー数。"""
        d = self._get("users/me", {"user.fields": "public_metrics"})["data"]
        return {"id": d["id"], "followers": d["public_metrics"]["followers_count"]}

    def mentions(self, user_id: str, start_iso: str) -> list[dict]:
        """start_iso 以降の返信・引用・メンション（交流メモ用）。"""
        q = {"start_time": start_iso, "max_results": "100", "expansions": "author_id",
             "tweet.fields": "created_at,referenced_tweets", "user.fields": "name,username"}
        d = self._get(f"users/{user_id}/mentions", q)
        users = {u["id"]: u for u in d.get("includes", {}).get("users", [])}
        out = []
        for t in d.get("data", []):
            u = users.get(t["author_id"], {})
            refs = {r["type"] for r in t.get("referenced_tweets", [])}
            out.append({"id": t["id"], "user": u.get("username", t["author_id"]), "name": u.get("name", ""),
                        "kind": "quote" if "quoted" in refs else "reply" if "replied_to" in refs else "mention",
                        "created_at": t["created_at"], "text": t["text"],
                        "url": f"https://x.com/{u.get('username', 'i')}/status/{t['id']}"})
        return out

    def metrics(self, tweet_ids: list[str]) -> dict[str, dict]:
        """自分の投稿の数字（表示回数・いいね・リポスト・返信・引用）。"""
        out = {}
        for i in range(0, len(tweet_ids), 100):
            d = self._get("tweets", {"ids": ",".join(tweet_ids[i:i + 100]), "tweet.fields": "public_metrics"})
            for t in d.get("data", []):
                m = t["public_metrics"]
                out[t["id"]] = {"impressions": m.get("impression_count", 0), "likes": m.get("like_count", 0),
                                "reposts": m.get("retweet_count", 0), "replies": m.get("reply_count", 0),
                                "quotes": m.get("quote_count", 0)}
        return out

    def get_poll(self, tweet_id: str) -> dict | None:
        """投票の途中経過・結果。{"closed": bool, "votes": {選択肢: 票数}} を返す。"""
        data = self._get(f"tweets/{tweet_id}", {"expansions": "attachments.poll_ids",
                                                 "poll.fields": "options,voting_status"})
        polls = data.get("includes", {}).get("polls", [])
        if not polls:
            return None
        poll = polls[0]
        return {"closed": poll.get("voting_status") == "closed",
                "votes": {o["label"]: int(o.get("votes", 0)) for o in poll.get("options", [])}}


def publish_due(outbox: Outbox, now: datetime, client: XClient | None, dry_run: bool) -> list[str]:
    """予定時刻を過ぎた投稿を送る。dry_run なら送らずに内容だけ返す。"""
    log = []
    for item in outbox.due(now):
        if dry_run or client is None:
            log.append(f"[dry-run] {item.id} ({item.kind}) {x_length(item.text)}/{X_LIMIT}\n{item.text}")
            continue
        try:
            item.posted_id = client.post(item)
            item.status = "posted"
            log.append(f"[posted] {item.id} -> {item.posted_id}")
        except Exception as e:  # noqa: BLE001 - 失敗は記録して次へ
            item.status = "failed"
            item.note = str(e)
            log.append(f"[failed] {item.id}: {e}")
    if not dry_run and client is not None:
        outbox.save()
    return log
