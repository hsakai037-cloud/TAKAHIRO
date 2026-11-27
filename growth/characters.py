"""キャラの名前・口ぐせ・決めポーズの統一チェック。"""
from __future__ import annotations

from .config import Config


def lint_text(cfg: Config, text: str, strict: bool = True) -> list[str]:
    """表記ゆれ・口ぐせ抜けを指摘する。問題がなければ空リスト。

    strict=False のときは表記ゆれだけを見る（結果発表・あらすじなど、
    キャラ名が文中に出てくるだけの投稿向け）。
    """
    problems = []
    for c in cfg.characters:
        for wrong in c.wrong_spellings:
            if wrong in text:
                problems.append(f"表記ゆれ: 「{wrong}」→「{c.name}」に統一")
        if strict and c.name in text and c.catchphrase not in text and (not c.emoji or c.emoji not in text):
            problems.append(f"{c.name}が登場するのに口ぐせ「{c.catchphrase}」もマーク{c.emoji}も無い")
    return problems


def character_sheet(cfg: Config) -> str:
    rows = ["| キャラ | マーク | 口ぐせ | 決めポーズ | 使わない表記 |", "|---|---|---|---|---|"]
    for c in cfg.characters:
        rows.append(f"| {c.name} | {c.emoji} | {c.catchphrase} | {c.pose} | {'、'.join(c.wrong_spellings) or '-'} |")
    return "\n".join(rows)
