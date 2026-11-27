"""「これまでのあらすじ」固定ポストの作成（週1回更新）。

X API v2 には固定（ピン留め）の公開エンドポイントが無いため、
新しいあらすじポストは自動で投稿し、固定の付け替えだけは手で行う。
"""
from __future__ import annotations

from .config import Config
from .textutil import fits_x, truncate_x


def build_recap(cfg: Config, episodes: list[dict]) -> str:
    """Xの1ポストに収まる長さで、1話目から読める案内を作る。

    1話目の導入＋最新話までの流れ。長ければ古い話から省略していく。
    """
    eps = sorted(episodes, key=lambda e: e["episode"])
    if not eps:
        return ""
    first, last = eps[0], eps[-1]
    title = cfg.story.get("title", "")
    head = f"📖これまでのあらすじ（第1話〜第{last['episode']}話）{title}"
    tail = [f"👇1話目はこちら {first['url']}" if first.get("url") else "",
            f"毎日{cfg.poll.get('deadline', '21:00')}締め切りの投票で続きが決まります",
            cfg.hashtag]
    tail = [t for t in tail if t]

    lines = [f"第{e['episode']}話 {e['summary']}" for e in eps]
    # 1話目と最新話は必ず残し、古い話（2話目）から順に「（中略）」にまとめる
    for skip in range(0, max(len(lines) - 1, 1)):
        middle = lines if skip == 0 else [lines[0], "（中略）", *lines[1 + skip:]]
        text = "\n".join([head, *middle, *tail])
        if fits_x(text):
            return text
    # それでも長いときは、締め切りの案内→1話目の要約の順に削る
    shortest = [lines[0], "（中略）", lines[-1]] if len(lines) > 1 else lines
    for t in (tail[:1] + tail[2:], [t for t in tail if t.startswith("👇")] + [cfg.hashtag]):
        text = "\n".join([head, *shortest, *[x for x in t if x]])
        if fits_x(text):
            return text
    return truncate_x("\n".join([head, *shortest, *tail]))


def build_recap_long(cfg: Config, episodes: list[dict]) -> str:
    """YouTube概要欄・ブログ向けの全話あらすじ（文字数制限なし）。"""
    eps = sorted(episodes, key=lambda e: e["episode"])
    lines = [f"# {cfg.story.get('title', '')} これまでのあらすじ", ""]
    for e in eps:
        lines.append(f"- 第{e['episode']}話「{e.get('title', '')}」{e['summary']}"
                     + (f" {e['url']}" if e.get("url") else ""))
    return "\n".join(lines)
