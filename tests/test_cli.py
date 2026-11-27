from growth.__main__ import main
from growth.outbox import Outbox
from growth.store import read_json, write_json


def run(cfg, *args):
    return main([*args, "--config", str(cfg.root / "config.toml"), "--now", "2026-11-27T21:05"])


def test_plan_is_idempotent_and_waits_for_previous_result(cfg):
    run(cfg, "plan")
    ids = [i.id for i in Outbox(cfg.outbox_dir).items]
    assert {"result-12", "poll-13"} <= set(ids)
    run(cfg, "plan")
    assert [i.id for i in Outbox(cfg.outbox_dir).items] == ids  # 2回目は何も増えない

    # 第13話の結果がまだなので、第14話の投票は予約されない
    polls = read_json(cfg.data_dir / "polls.json")
    polls.append({"episode": 14, "question": "?", "options": ["A", "B"]})
    write_json(cfg.data_dir / "polls.json", polls)
    run(cfg, "plan")
    assert not Outbox(cfg.outbox_dir).has("poll-14")


def test_publish_without_send_does_not_change_outbox(cfg, capsys):
    run(cfg, "plan")
    before = (cfg.outbox_dir / "queue.json").read_text()
    run(cfg, "publish")
    assert "[dry-run] result-12" in capsys.readouterr().out
    assert (cfg.outbox_dir / "queue.json").read_text() == before


def test_weekly_and_monthly_write_reports(cfg):
    run(cfg, "weekly")
    run(cfg, "monthly")
    run(cfg, "daily")
    names = {p.name for p in cfg.out_dir.rglob("*.md")}
    assert {"2026-W48-振り返り.md", "2026-W48-アカウント候補.md", "2026-W48-あらすじ全話.md",
            "2026-11-企画の提案.md", "2026-11-27-交流メモ.md"} <= names
    run(cfg, "monthly")
    assert len(read_json(cfg.state_dir / "campaigns.json")) == 1  # 同じ月に2回提案しない
