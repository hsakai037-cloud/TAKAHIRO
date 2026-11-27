"""自動フォロー・フォロー解除・いいね・リポスト・DMを作らない、という決まりを守れているかの確認。"""
import re
from pathlib import Path

import pytest

from growth.outbox import XClient

SRC = Path(__file__).resolve().parent.parent / "growth"

# これらのX APIを呼ぶコードがあったら失敗させる
FORBIDDEN = [
    r"/following",          # フォロー・フォロー解除
    r"/likes",              # いいね
    r"/retweets",           # リポスト
    r"/dm_",                # DM（dm_conversations, dm_events）
    r"/blocking", r"/muting",
    r"in_reply_to_tweet_id",  # 返信の送信
    r"quote_tweet_id",        # 引用の送信
]


def test_no_forbidden_api_calls_in_source():
    for path in SRC.rglob("*.py"):
        code = path.read_text(encoding="utf-8")
        for pat in FORBIDDEN:
            assert not re.search(pat, code), f"{path.name} に {pat} が含まれています"


def test_client_has_no_follow_like_repost_dm_methods():
    names = {n.lower() for n in dir(XClient)}
    for word in ("follow", "like", "retweet", "repost", "dm", "message"):
        assert not any(word in n for n in names), word


@pytest.mark.parametrize("method,url,body", [
    ("POST", "https://api.x.com/2/users/1/following", {"target_user_id": "2"}),
    ("POST", "https://api.x.com/2/users/1/likes", {"tweet_id": "2"}),
    ("POST", "https://api.x.com/2/users/1/retweets", {"tweet_id": "2"}),
    ("DELETE", "https://api.x.com/2/tweets", {}),
    ("POST", "https://api.x.com/2/tweets", {"text": "a", "reply": {"in_reply_to_tweet_id": "2"}}),
    ("POST", "https://api.x.com/2/tweets", {"text": "a", "quote_tweet_id": "2"}),
])
def test_write_guard_blocks(method, url, body):
    with pytest.raises(PermissionError):
        XClient._check_write(method, url, body)


def test_write_guard_allows_own_post_and_poll():
    XClient._check_write("POST", "https://api.x.com/2/tweets", {"text": "a", "poll": {}})
