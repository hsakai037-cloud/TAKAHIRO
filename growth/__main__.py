"""コマンド:
  python -m growth hourly    毎時: 投票結果の取得 → 結果発表・次の投票・季節回の予約 → 予定時刻の投稿を送信
  python -m growth plan      予約だけ作る（送信しない）
  python -m growth daily     毎日: 交流メモ（参加者一覧と返信の下書き）
  python -m growth weekly    毎週: あらすじ更新、時間帯の比較、アカウント候補、振り返り
  python -m growth monthly   毎月: 参加型企画の提案
  python -m growth publish   予定時刻を過ぎた予約投稿をXへ送る（--send を付けたときだけ実際に送信）
  python -m growth lint      キャラ表記のチェック（予約中の投稿すべて）
  python -m growth crosslink プロフィール・概要欄の案内文
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta

from . import xsync, accounts, campaigns, characters, crosslink, engagement, posts, recap, report, seasonal, timing
from .config import Config, load_config
from .outbox import Outbox, OutboxItem, XClient, publish_due
from .store import parse_dt, read_csv, read_json, to_int, write_json, write_text


def _state(cfg: Config, name: str, default):
    return read_json(cfg.state_dir / f"{name}.json", default)


def _save_state(cfg: Config, name: str, data) -> None:
    write_json(cfg.state_dir / f"{name}.json", data)


def _post_hour(cfg: Config) -> int:
    return _state(cfg, "schedule", {}).get("post_hour", cfg.poll.get("post_hour", 19))


def _load_posts(cfg: Config) -> list[dict]:
    rows = read_csv(cfg.data_dir / "posts.csv")
    for r in rows:
        r["_at"] = parse_dt(r["posted_at"], cfg.tz)
    return rows


def _lint_or_warn(cfg: Config, text: str, label: str, strict: bool = True) -> None:
    for problem in characters.lint_text(cfg, text, strict):
        print(f"⚠️ {label}: {problem}", file=sys.stderr)


def _next_slot(now: datetime, hour: int) -> datetime:
    """次の「いつもの投稿時刻」。その時間台の中にいれば今すぐ。"""
    slot = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if slot <= now < slot + timedelta(hours=1):
        return now
    return slot if slot > now else slot + timedelta(days=1)


def cmd_plan(cfg: Config, now: datetime) -> list[str]:
    """投票・結果発表・季節回を予約に入れる。何度実行しても同じものは二重に入らない。"""
    outbox = Outbox(cfg.outbox_dir)
    done: list[str] = []
    polls = read_json(cfg.data_dir / "polls.json", [])
    hour = _post_hour(cfg)

    prev_has_result = True
    for poll in sorted(polls, key=lambda p: p["episode"]):
        ep = poll["episode"]
        # 1) 結果が入った投票 → 結果発表（締め切り時刻ちょうど、過ぎていれば今すぐ）
        if poll.get("results") and not outbox.has(f"result-{ep}"):
            text, r = posts.build_result_post(cfg, poll)
            _lint_or_warn(cfg, text, f"第{ep}話の結果発表", strict=False)
            deadline = next((i.meta.get("deadline_at") for i in outbox.items if i.id == f"poll-{ep}"), None)
            at = max(now, datetime.fromisoformat(deadline)) if deadline else now
            outbox.add(OutboxItem(f"result-{ep}", "result", text, at.isoformat(),
                                  meta={"upset": r.upset, "percents": r.percents}))
            done.append(f"第{ep}話の結果発表を予約" + ("（まさかの展開）" if r.upset else ""))
        # 2) 前の回の結果が出ていて、まだ出していない投票 → 次のいつもの時刻に予約
        if not poll.get("results") and prev_has_result and not outbox.has(f"poll-{ep}"):
            post_at = _next_slot(now, hour)
            text, options, minutes, deadline_at = posts.build_poll_post(cfg, poll, post_at)
            _lint_or_warn(cfg, text, f"第{ep}話の投票")
            outbox.add(OutboxItem(f"poll-{ep}", "poll", text, post_at.isoformat(), options, minutes,
                                  meta={"episode": ep, "deadline_at": deadline_at.isoformat()}))
            done.append(f"第{ep}話の投票を {post_at:%m/%d %H:%M} に予約（締め切り {deadline_at:%m/%d %H:%M}）")
        prev_has_result = bool(poll.get("results"))

    # 3) 季節回
    for ev in seasonal.upcoming_events(cfg, now.date()):
        text, at, item_id = seasonal.build_seasonal_post(cfg, ev, hour)
        if at > now and outbox.add(OutboxItem(item_id, "seasonal", text, at.isoformat())):
            _lint_or_warn(cfg, text, f"{ev['name']}の回")
            done.append(f"{ev['name']}の回を {at:%m/%d %H:%M} に予約")

    outbox.save()
    return done


def cmd_sync(cfg: Config, now: datetime, client: XClient) -> list[str]:
    """投稿済みの投票の途中経過（半分の時間）と最終結果をXから取ってきて polls.json に書く。"""
    outbox = Outbox(cfg.outbox_dir)
    path = cfg.data_dir / "polls.json"
    polls = read_json(path, [])
    by_ep = {p["episode"]: p for p in polls}
    done = []
    for item in outbox.items:
        if item.kind != "poll" or item.status != "posted" or not item.posted_id:
            continue
        poll = by_ep.get(item.meta.get("episode"))
        if not poll or poll.get("results"):
            continue
        start, end = datetime.fromisoformat(item.scheduled_at), datetime.fromisoformat(item.meta["deadline_at"])
        need_interim = not poll.get("interim") and now >= start + (end - start) / 2
        if not (need_interim or now >= end):
            continue
        got = client.get_poll(item.posted_id)
        if not got:
            continue
        if got["closed"]:
            poll["results"] = got["votes"]
            done.append(f"第{poll['episode']}話の投票結果を取得")
        elif need_interim:
            poll["interim"] = got["votes"]
            done.append(f"第{poll['episode']}話の途中経過を記録")
    if done:
        write_json(path, polls)
    return done


def cmd_daily(cfg: Config, now: datetime) -> list[str]:
    """交流メモ（下書きのみ。送信しない）。"""
    polls = read_json(cfg.data_dir / "polls.json", [])
    interactions = read_json(cfg.data_dir / "interactions.json", [])
    # episode の無いコメントは、いちばん新しい「結果の出た回」の選択肢で判定する
    ordered = sorted(polls, key=lambda p: (bool(p.get("results")), p["episode"]), reverse=True)
    options = {p["episode"]: p.get("options", []) for p in ordered}
    md, seen = engagement.daily_engagement_report(cfg, interactions, _state(cfg, "seen_users", {}), now, options)
    path = write_text(cfg.out_dir / "daily" / f"{now:%Y-%m-%d}-交流メモ.md", md)
    _save_state(cfg, "seen_users", seen)
    return [f"交流メモ: {path.relative_to(cfg.root)}"]


def cmd_weekly(cfg: Config, now: datetime) -> list[str]:
    done = []
    outbox = Outbox(cfg.outbox_dir)
    week_id = f"{now:%G-W%V}"

    eps = read_json(cfg.data_dir / "episodes.json", [])
    if eps:
        text = recap.build_recap(cfg, eps)
        if outbox.add(OutboxItem(f"recap-{week_id}", "recap", text, now.isoformat(),
                                 note="投稿後、手で固定ポストに付け替える（X APIに固定の機能が無いため）")):
            done.append("あらすじを予約（投稿後に手で固定してください）")
        write_text(cfg.out_dir / "weekly" / f"{week_id}-あらすじ全話.md", recap.build_recap_long(cfg, eps))
    outbox.save()

    all_posts = _load_posts(cfg)
    cur = _post_hour(cfg)
    allowed = timing.allowed_post_hours(int(cfg.poll.get("deadline", "21:00")[:2]), cfg.poll.get("min_hours", 12))
    poll_posts = [p for p in all_posts if p.get("kind") == "poll"] or all_posts
    t_md, new_hour = timing.weekly_timing_report(poll_posts, now, cur, cfg.poll.get("min_posts_per_hour", 2),
                                                 cfg.poll.get("max_shift_hours", 1), allowed)
    if cfg.poll.get("auto_shift", True):
        _save_state(cfg, "schedule", {"post_hour": new_hour, "updated": now.isoformat()})
    if new_hour != cur:
        done.append(f"投稿時刻を {cur:02d}時 → {new_hour:02d}時 に変更")

    snaps = [(parse_dt(r["at"], cfg.tz), to_int(r["followers"])) for r in read_csv(cfg.data_dir / "follower_snapshots.csv")]
    report.attribute_follower_delta(all_posts, snaps)
    stats = timing.hourly_stats(all_posts, now - timedelta(days=7), now)
    good = sorted(stats.values(), key=lambda s: s.median_rate, reverse=True)[:3]
    r_md = report.weekly_report(all_posts, now, {s.hour for s in good})
    path = write_text(cfg.out_dir / "weekly" / f"{week_id}-振り返り.md", r_md + "\n\n" + t_md + "\n")
    done.append(f"振り返り: {path.relative_to(cfg.root)}")

    cands = read_csv(cfg.data_dir / "account_candidates.csv")
    a_md, hist = accounts.weekly_account_list(cfg, cands, _state(cfg, "listed_accounts", {}), now)
    path = write_text(cfg.out_dir / "weekly" / f"{week_id}-アカウント候補.md", a_md)
    _save_state(cfg, "listed_accounts", hist)
    done.append(f"アカウント候補: {path.relative_to(cfg.root)}")
    return done


def cmd_monthly(cfg: Config, now: datetime) -> list[str]:
    used = _state(cfg, "campaigns", [])
    if any(u["month"] == f"{now:%Y-%m}" for u in used):
        return ["今月の企画はもう提案済み"]
    md, record = campaigns.campaign_proposal(cfg, now.date(), used)
    path = write_text(cfg.out_dir / "monthly" / f"{now:%Y-%m}-企画の提案.md", md)
    _save_state(cfg, "campaigns", used + [record])
    return [f"企画の提案: {path.relative_to(cfg.root)}"]


def cmd_publish(cfg: Config, now: datetime, send: bool) -> list[str]:
    outbox = Outbox(cfg.outbox_dir)
    client = XClient.from_env() if send else None
    if send and client is None:
        return ["X APIの鍵（X_API_KEY など4つ）が設定されていないため送信しません"]
    return publish_due(outbox, now, client, dry_run=not send) or ["送る予定の投稿はありません"]


def cmd_lint(cfg: Config) -> list[str]:
    out = []
    for item in Outbox(cfg.outbox_dir).items:
        if item.status == "queued":
            strict = item.kind in ("poll", "seasonal")
            out += [f"{item.id}: {p}" for p in characters.lint_text(cfg, item.text, strict)]
    return out or ["問題なし"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="growth", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["hourly", "plan", "daily", "weekly", "monthly", "publish", "lint", "crosslink"])
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--now", help="基準日時（テスト用。例: 2026-11-27T21:00）")
    ap.add_argument("--send", action="store_true", help="X APIを使う（hourly/publish: 送信と結果取得、daily: 返信の取得、weekly: 数字の取得）。無ければ手元のデータだけで動く")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    now = parse_dt(args.now, cfg.tz) if args.now else datetime.now(cfg.tz)

    if args.command == "hourly":
        client = XClient.from_env() if args.send else None
        result = [xsync.record_followers(cfg, client, now), *cmd_sync(cfg, now, client)] if client else []
        result += cmd_plan(cfg, now)
        result += cmd_publish(cfg, now, args.send)
    elif args.command == "plan":
        result = cmd_plan(cfg, now)
    elif args.command == "daily":
        client = XClient.from_env() if args.send else None
        result = [xsync.fetch_interactions(cfg, client, now)] if client else []
        result += cmd_daily(cfg, now)
    elif args.command == "weekly":
        client = XClient.from_env() if args.send else None
        result = [xsync.update_post_metrics(cfg, client)] if client else []
        result += cmd_weekly(cfg, now)
    elif args.command == "monthly":
        result = cmd_monthly(cfg, now)
    elif args.command == "publish":
        result = cmd_publish(cfg, now, args.send)
    elif args.command == "lint":
        result = cmd_lint(cfg)
    else:
        path = write_text(cfg.out_dir / "プロフィール案内文.md", crosslink.crosslink_report(cfg))
        result = [f"案内文: {path.relative_to(cfg.root)}"]
    print("\n".join(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
