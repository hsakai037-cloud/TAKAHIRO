"""雰囲気が近いアカウント（絵本・ゆるキャラ・子育て・家族向け）の候補リスト。

フォローするかどうかは手で判断する。ここではリストを作るだけ。
候補の元データ（data/account_candidates.csv）は、Xの検索結果やおすすめから
書き出したもの、または手で集めたものを使う。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .config import Config
from .store import parse_dt, to_int

DEFAULT_CATEGORIES = {
    "絵本": ["絵本", "えほん", "読み聞かせ", "児童書", "イラストレーター"],
    "ゆるキャラ": ["ゆるキャラ", "ゆるい", "キャラクター", "マスコット", "ぬいぐるみ"],
    "子育て": ["子育て", "育児", "ママ", "パパ", "保育", "幼稚園"],
    "家族向け": ["家族", "親子", "ファミリー", "こども", "子ども", "キッズ"],
}
DEFAULT_EXCLUDE = ["副業", "稼", "FX", "投資", "相互フォロー", "フォロバ100", "出会い", "儲"]


def score_account(cfg: Config, acc: dict, now: datetime) -> tuple[float, list[str]]:
    conf = cfg.accounts
    cats = conf.get("categories", DEFAULT_CATEGORIES)
    exclude = conf.get("exclude_keywords", DEFAULT_EXCLUDE)
    text = f"{acc.get('name', '')} {acc.get('bio', '')}"
    if any(w in text for w in exclude):
        return 0.0, ["除外キーワードあり"]

    reasons, score = [], 0.0
    hit = [c for c, words in cats.items() if any(w in text for w in words)]
    if not hit:
        return 0.0, ["ジャンルが合わない"]
    score += 2 * len(hit)
    reasons.append("ジャンル: " + "・".join(hit))

    followers = to_int(acc.get("followers"))
    lo, hi = conf.get("min_followers", 100), conf.get("max_followers", 50000)
    if lo <= followers <= hi:
        score += 2
        reasons.append(f"フォロワー{followers:,}人（交流しやすい規模）")
    else:
        score -= 1
        reasons.append(f"フォロワー{followers:,}人（規模が範囲外）")

    if acc.get("last_post_at"):
        days = (now - parse_dt(acc["last_post_at"], cfg.tz)).days
        if days <= conf.get("active_days", 14):
            score += 1
            reasons.append(f"{days}日前に投稿（活動中）")
        else:
            score -= 2
            reasons.append(f"{days}日間投稿なし")
    return score, reasons


def weekly_account_list(cfg: Config, candidates: list[dict], history: dict, now: datetime) -> tuple[str, dict]:
    """historyは過去に一覧に出した日付（同じ人を毎週出さないため）。"""
    cool = timedelta(days=cfg.accounts.get("relist_after_days", 56))
    limit = cfg.accounts.get("weekly_limit", 20)
    scored = []
    for acc in candidates:
        handle = acc["handle"].lstrip("@")
        if acc.get("already_following", "").lower() in ("1", "true", "yes"):
            continue
        last = history.get(handle)
        if last and now - parse_dt(last, cfg.tz) < cool:
            continue
        s, why = score_account(cfg, acc, now)
        if s > 0:
            scored.append((s, handle, acc, why))
    scored.sort(key=lambda x: x[0], reverse=True)
    picked = scored[:limit]

    lines = [f"# 雰囲気が近いアカウント候補 {now:%Y-%m-%d}", "",
             "> フォローするかどうかは、プロフィールと最近の投稿を見て手で判断してください。", "",
             "| 判断 | アカウント | 点数 | 理由 | プロフィール |", "|---|---|---|---|---|"]
    new_hist = dict(history)
    for s, handle, acc, why in picked:
        bio = acc.get("bio", "").replace("|", "／").replace("\n", " ")
        lines.append(f"| [ ] | [@{handle}](https://x.com/{handle}) {acc.get('name', '')} | {s:.0f} | {'、'.join(why)} | {bio} |")
        new_hist[handle] = now.isoformat()
    if not picked:
        lines.append("| - | 今週の新しい候補はありません | - | - | - |")
    return "\n".join(lines), new_hist
