"""config.toml の読み込み。"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo


@dataclass
class Character:
    name: str
    catchphrase: str
    pose: str
    emoji: str = ""
    wrong_spellings: list[str] = field(default_factory=list)

    @property
    def signature(self) -> str:
        """投稿の末尾に付ける「ひと目で分かる」決まり文句。"""
        return f"{self.emoji}{self.name}「{self.catchphrase}」{self.pose}".strip()


@dataclass
class Config:
    raw: dict
    root: Path

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.raw.get("timezone", "Asia/Tokyo"))

    @property
    def story(self) -> dict:
        return self.raw.get("story", {})

    @property
    def hashtag(self) -> str:
        return self.story.get("hashtag", "")

    @property
    def poll(self) -> dict:
        return self.raw.get("poll", {})

    @property
    def characters(self) -> list[Character]:
        return [Character(**c) for c in self.raw.get("characters", [])]

    def character(self, name: str) -> Character | None:
        return next((c for c in self.characters if c.name == name), None)

    @property
    def links(self) -> dict:
        return self.raw.get("links", {})

    @property
    def seasonal(self) -> list[dict]:
        return self.raw.get("seasonal", [])

    @property
    def accounts(self) -> dict:
        return self.raw.get("accounts", {})

    @property
    def campaigns(self) -> list[dict]:
        return self.raw.get("campaigns", [])

    def path(self, key: str, default: str) -> Path:
        return self.root / self.raw.get("paths", {}).get(key, default)

    @property
    def data_dir(self) -> Path:
        return self.path("data", "data")

    @property
    def out_dir(self) -> Path:
        return self.path("out", "out")

    @property
    def state_dir(self) -> Path:
        return self.path("state", "state")

    @property
    def outbox_dir(self) -> Path:
        return self.path("outbox", "outbox")


def load_config(path: str | Path = "config.toml") -> Config:
    p = Path(path).resolve()
    with p.open("rb") as f:
        raw = tomllib.load(f)
    return Config(raw=raw, root=p.parent)
