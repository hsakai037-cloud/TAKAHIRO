from datetime import datetime, time
from zoneinfo import ZoneInfo

from growth import posts
from growth.textutil import percentages, x_length

JST = ZoneInfo("Asia/Tokyo")


def test_x_length_counts_japanese_double_and_urls_23():
    assert x_length("abc") == 3
    assert x_length("あいう") == 6
    assert x_length("見て https://example.com/very/long/path") == 4 + 1 + 23


def test_percentages_sum_to_100():
    p = percentages({"a": 1, "b": 1, "c": 1})
    assert sum(p.values()) == 100
    assert percentages({"a": 0, "b": 0}) == {"a": 0, "b": 0}


def test_deadline_is_always_the_same_clock_time():
    dl = time(21, 0)
    for post_at in [datetime(2026, 11, 27, 21, 5, tzinfo=JST), datetime(2026, 11, 28, 7, 0, tzinfo=JST)]:
        d = posts.next_deadline(post_at, dl, min_hours=12)
        assert (d.hour, d.minute) == (21, 0)
        assert (d - post_at).total_seconds() >= 12 * 3600
    # 朝7時に出した投票は、その日の21時（14時間後）に締め切る
    assert posts.next_deadline(datetime(2026, 11, 28, 7, 0, tzinfo=JST), dl).day == 28


def test_poll_post_has_deadline_and_character(cfg):
    poll = {"episode": 3, "title": "t", "question": "どうする？", "options": ["A", "B"], "character": "ぽこ"}
    text, options, minutes, deadline = posts.build_poll_post(cfg, poll, datetime(2026, 11, 27, 21, 5, tzinfo=JST))
    assert "21:00" in text and "ぽこっとまかせて！" in text
    assert minutes == 23 * 60 + 55
    assert x_length(text) <= 280


def test_upset_when_minority_option_adopted():
    r = posts.analyze_result({"results": {"A": 70, "B": 30}, "adopted": "B"})
    assert r.upset and "少数派" in r.upset_reason


def test_upset_when_interim_leader_lost():
    r = posts.analyze_result({"results": {"A": 60, "B": 40}, "interim": {"A": 10, "B": 20}})
    assert r.upset and r.adopted == "A"


def test_normal_result_shows_percentage(cfg):
    text, r = posts.build_result_post(cfg, {"episode": 1, "results": {"A": 60, "B": 40}})
    assert not r.upset
    assert "60%の人が選んだ展開「A」" in text
    assert "まさかの展開" not in text


def test_upset_result_is_highlighted(cfg):
    text, _ = posts.build_result_post(cfg, {"episode": 1, "results": {"A": 60, "B": 40}, "adopted": "B"})
    assert text.startswith("🚨【まさかの展開】")
