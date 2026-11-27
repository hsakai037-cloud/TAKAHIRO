from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from growth import accounts, characters, crosslink, engagement, recap, report, seasonal, timing
from growth.outbox import Outbox, OutboxItem, XClient
from growth.store import read_json
from growth.textutil import x_length

JST = ZoneInfo("Asia/Tokyo")


def test_recap_fits_one_post_and_keeps_first_and_latest(cfg):
    eps = read_json(cfg.data_dir / "episodes.json")
    text = recap.build_recap(cfg, eps)
    assert x_length(text) <= 280
    assert "第1話" in text and f"第{eps[-1]['episode']}話" in text
    assert not text.endswith("…")


def test_seasonal_event_found_within_lead_days(cfg):
    names = [e["name"] for e in seasonal.upcoming_events(cfg, date(2026, 11, 27))]
    assert "クリスマス" in names and "お正月" not in names
    names = [e["name"] for e in seasonal.upcoming_events(cfg, date(2026, 12, 20))]
    assert "お正月" in names  # 年をまたぐ行事


def test_allowed_hours_and_shift_stays_inside_window():
    allowed = timing.allowed_post_hours(21, 12)
    assert allowed == {21, 22, 23, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9}
    assert timing.shift_toward(21, 7, 1, allowed) == 22
    assert timing.shift_toward(9, 21, 1, allowed) == 8  # 範囲の外（10〜20時）を通らない
    assert timing.shift_toward(19, 7, 1, allowed) == 21  # 範囲外からは近い端へ
    assert timing.shift_toward(7, 7, 1, allowed) == 7


def test_character_lint(cfg):
    assert characters.lint_text(cfg, "ポコが走った") == ["表記ゆれ: 「ポコ」→「ぽこ」に統一"]
    assert characters.lint_text(cfg, "ぽこが走った")  # 口ぐせもマークも無い
    assert characters.lint_text(cfg, "ぽこが走った", strict=False) == []
    assert characters.lint_text(cfg, "🦝ぽこ「ぽこっとまかせて！」") == []


def test_outbox_refuses_replies_and_long_posts(tmp_path):
    ob = Outbox(tmp_path)
    with pytest.raises(ValueError):
        ob.add(OutboxItem("r1", "reply", "こんにちは", "2026-01-01T00:00:00+09:00"))
    with pytest.raises(ValueError):
        ob.add(OutboxItem("p1", "poll", "あ" * 141, "2026-01-01T00:00:00+09:00"))
    assert ob.add(OutboxItem("p1", "poll", "あ", "2026-01-01T00:00:00+09:00"))
    assert not ob.add(OutboxItem("p1", "poll", "あ", "2026-01-01T00:00:00+09:00"))  # 二重に入らない


def test_detect_vote():
    opts = ["おうち", "相談", "冒険", "元へ"]
    assert engagement.detect_vote("Bにしました！", opts) == "相談"
    assert engagement.detect_vote("冒険がいい", opts) == "冒険"
    assert engagement.detect_vote("こんにちは", opts) is None


def test_engagement_report_marks_first_timers_and_never_sends(cfg):
    now = datetime(2026, 11, 27, 21, 5, tzinfo=JST)
    md, seen = engagement.daily_engagement_report(cfg, read_json(cfg.data_dir / "interactions.json"), {}, now,
                                                  {12: ["おうちを探してあげる", "ふわりに相談する"]})
    assert "参加してくれた人: **3人**" in md and "🆕はじめて" in md and "送信はしていません" in md
    md2, _ = engagement.daily_engagement_report(cfg, read_json(cfg.data_dir / "interactions.json"), seen,
                                                now + timedelta(hours=1), {})
    assert "常連（2日目）" in md2


def test_account_list_excludes_spam_and_already_following(cfg):
    from growth.store import read_csv
    now = datetime(2026, 11, 27, 21, 0, tzinfo=JST)
    md, hist = accounts.weekly_account_list(cfg, read_csv(cfg.data_dir / "account_candidates.csv"), {}, now)
    assert "fx_mama" not in md and "hoikushi_ai" not in md
    assert "neko_illust" in md
    md2, _ = accounts.weekly_account_list(cfg, read_csv(cfg.data_dir / "account_candidates.csv"), hist, now)
    assert "neko_illust" not in md2  # 先週出した人は出さない


def test_follower_delta_attribution():
    t0 = datetime(2026, 11, 1, 12, tzinfo=JST)
    ps = [{"_at": t0, "post_id": "a"}, {"_at": t0 + timedelta(hours=3), "post_id": "b"},
          {"_at": t0 + timedelta(hours=5), "post_id": "c", "follows": "7", "unfollows": "2"}]
    snaps = [(t0 - timedelta(minutes=5), 100), (t0 + timedelta(hours=2, minutes=55), 110),
             (t0 + timedelta(hours=4, minutes=55), 108)]
    report.attribute_follower_delta(ps, snaps)
    assert [p["_delta"] for p in ps] == [10, -2, 5]


def test_crosslink_texts_fit(cfg):
    p = crosslink.profiles(cfg)
    assert len(p["tiktok_bio"]) <= 80
    assert cfg.links["youtube"] in crosslink.video_description_footer(cfg, "tiktok")
    assert cfg.links["tiktok"] not in crosslink.video_description_footer(cfg, "tiktok")


def test_oauth_signature_matches_x_documentation_example():
    # https://developer.x.com/en/docs/authentication/oauth-1-0a/creating-a-signature の例
    c = XClient("xvz1evFS4wEEPTGEFPHBog", "kAcSOqF21Fu85e7zjz7ZN2U4ZRhfV3WpwPAoE3Z7kBw",
                "370773112-GmHxMAgYyLbNEtIKZeRNFsMKPR9EyMZeS9weJAEb", "LswwdoUaIvS8ltyTt5jkRh4J50vUPVVHtR2YPi5kE")
    h = c._auth_header("POST", "https://api.twitter.com/1.1/statuses/update.json",
                       {"include_entities": "true", "status": "Hello Ladies + Gentlemen, a signed OAuth request!"},
                       nonce="kYjzVBB8Y0ZFabxSWbWovY3uYSQ2pTgmZeNu2VS4cg", timestamp="1318622958")
    assert 'oauth_signature="hCtSmYh%2BiHYCEqBWrE7C7hYmtUk%3D"' in h
    assert "include_entities" not in h  # クエリはヘッダーに入れない
