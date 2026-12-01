"""台本から動画を作る。

  python anime/make.py anime/episodes/ep01.yaml                 # 声: VOICEVOXがあれば使う、無ければ仮の声
  python anime/make.py anime/episodes/ep01.yaml --voice voicevox # VOICEVOX必須（本番）
  python anime/make.py anime/episodes/ep01.yaml --preview 30 45  # 30〜45秒だけ書き出して確認
"""
import argparse
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))
from studio.render import build, make_voice, render  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("script")
ap.add_argument("--voice", default="auto", choices=["auto", "voicevox", "blip"])
ap.add_argument("--preview", nargs=2, type=float)
ap.add_argument("-o", "--out")
a = ap.parse_args()

script = yaml.safe_load(Path(a.script).read_text(encoding="utf-8"))
voice, kind = make_voice(script, a.voice)
name = Path(a.script).stem + ("-preview" if a.preview else "") + ("" if kind == "voicevox" else "-仮の声")
out = Path(a.out) if a.out else Path(__file__).parent / "output" / f"{name}.mp4"
segs, _, _ = build(script, voice)
total = segs[-1].start + segs[-1].dur
print(f"声: {kind} / 長さ: {int(total // 60)}分{int(total % 60)}秒 / {len(segs)}カット")
t = time.time()
render(script, out, voice, tuple(a.preview) if a.preview else None)
print(f"書き出し: {out}（{time.time() - t:.0f}秒）")
