"""参加型の企画（名前の公募・着せたい服の募集など）を月1回提案する。"""
from __future__ import annotations

from datetime import date

from .config import Config

DEFAULT_POOL = [
    {"name": "新キャラの名前を募集", "how": "返信で名前の案を募集→上位4つで決選投票",
     "post": "新しいなかまが登場します！この子の名前をつけてください👇返信で案を募集→◯日に決選投票"},
    {"name": "キャラに着せたい服を募集", "how": "返信で服のアイデア（絵でもOK）を募集→次の回で実際に着せる",
     "post": "{char}に着せたい服を募集します！返信で教えてね。えらばれた服で次の回に登場します"},
    {"name": "おでかけ先を募集", "how": "行ってほしい場所を募集→4つにしぼって投票",
     "post": "{char}たちが次におでかけする場所を募集します！返信で行ってほしい場所を教えてね"},
    {"name": "ファンアート週間", "how": "ハッシュタグでファンアートを募集→毎日1作品を紹介（作者の許可を取ってから）",
     "post": "今週は{tag}ファンアート週間！描いてくれた絵を紹介させてください🎨"},
    {"name": "キャラへの質問箱", "how": "キャラへの質問を募集→キャラの口調で答える回を作る",
     "post": "{char}に聞いてみたいことを募集します！次の回で{char}が答えます"},
    {"name": "セリフ大喜利", "how": "1コマの絵にセリフを募集→おもしろかったものを次の回で採用",
     "post": "このとき{char}はなんて言ったでしょう？返信でセリフを考えてね。採用されたセリフは本編に登場！"},
]


def pick_campaign(cfg: Config, today: date, used: list[dict], avoid_months: int = 6) -> dict:
    pool = cfg.campaigns or DEFAULT_POOL
    recent = {u["name"] for u in used[-avoid_months:]}
    fresh = [c for c in pool if c["name"] not in recent] or pool
    # その月に向いている企画（months 指定あり）を優先
    seasonal = [c for c in fresh if today.month in c.get("months", [])]
    return (seasonal or fresh)[0]


def campaign_proposal(cfg: Config, today: date, used: list[dict]) -> tuple[str, dict]:
    c = pick_campaign(cfg, today, used)
    main = cfg.characters[0].name if cfg.characters else "主人公"
    post = c["post"].format(char=main, tag=cfg.hashtag or "#")
    text = "\n".join([
        f"# 今月の参加型企画の提案 {today:%Y年%m月}", "",
        f"## {c['name']}", "",
        f"- 進め方: {c['how']}",
        "- 実施するかどうか・日程は手で決めてください（自動では投稿しません）",
        "- 実施する場合は、募集ポストを固定ポストの次に目立つ位置へ", "",
        "### 募集ポストの下書き", "", "```", f"{post}\n{cfg.hashtag}".strip(), "```",
    ])
    return text, {"month": f"{today:%Y-%m}", "name": c["name"]}
