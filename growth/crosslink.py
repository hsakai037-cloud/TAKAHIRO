"""X・YouTube・TikTokを互いに行き来できる案内文（プロフィール・概要欄）。"""
from __future__ import annotations

from .config import Config

# 各サービスのプロフィール文字数の上限（目安）
LIMITS = {"x_bio": 160, "tiktok_bio": 80, "youtube_about": 1000}

LABELS = {"x": "X（毎日の投票で続きが決まる）", "youtube": "YouTube（アニメ版）", "tiktok": "TikTok（ショート版）"}


def video_description_footer(cfg: Config, platform: str) -> str:
    """動画の概要欄の末尾に入れる案内。今いるサービス以外へのリンクを並べる。"""
    deadline = cfg.poll.get("deadline", "21:00")
    lines = ["", "――――――――――", f"🗳 続きはみんなの投票で決まります（毎日{deadline}締め切り）"]
    for key in ("x", "youtube", "tiktok"):
        if key != platform and cfg.links.get(key):
            lines.append(f"▶ {LABELS[key]} {cfg.links[key]}")
    if cfg.links.get("recap"):
        lines.append(f"📖 1話目から読む {cfg.links['recap']}")
    if cfg.hashtag:
        lines.append(cfg.hashtag)
    return "\n".join(lines)


def profiles(cfg: Config) -> dict[str, str]:
    title = cfg.story.get("title", "")
    deadline = cfg.poll.get("deadline", "21:00")
    names = "・".join(c.emoji + c.name for c in cfg.characters[:3])
    x_bio = f"{title}｜{names}のおはなし。毎日{deadline}締め切りの投票で続きが決まる📖 アニメ版はYouTube、ショートはTikTokで"
    tiktok_bio = f"{title}のショート版🎬 続きはXの投票で決まる！"
    yt_about = "\n".join([f"{title}", f"{names}が登場する、みんなで作るおはなしです。",
                          video_description_footer(cfg, "youtube")])
    return {"x_bio": x_bio, "tiktok_bio": tiktok_bio, "youtube_about": yt_about}


def crosslink_report(cfg: Config) -> str:
    out = ["# プロフィール・概要欄の案内文", "",
           "コピーして各サービスに貼り付けてください。リンク欄（ウェブサイト欄）には、"
           "Xには YouTube、YouTube には X、TikTok には X を入れるのがおすすめです。", ""]
    for key, text in profiles(cfg).items():
        n = len(text)
        limit = LIMITS[key]
        mark = "✅" if n <= limit else f"⚠️ {limit}字を超えています。短くしてください"
        out += [f"## {key}（約{n}字 / 上限{limit}字）{mark}", "", "```", text, "```", ""]
    for platform in ("youtube", "tiktok"):
        out += [f"## 動画の概要欄の末尾（{platform}用）", "", "```", video_description_footer(cfg, platform).strip(), "```", ""]
    return "\n".join(out)
