# アニメ自動制作（もちぽよとふてにゃん）

台本（YAML）を書くと、声・口パク・字幕・BGM・効果音つきの横長動画（1920×1080）ができます。

```bash
python anime/make.py anime/episodes/ep01.yaml                  # VOICEVOXが起動していれば本番の声、無ければ仮の声
python anime/make.py anime/episodes/ep01.yaml --voice voicevox  # 本番の声（VOICEVOX必須）
python anime/make.py anime/episodes/ep01.yaml --preview 60 80   # 60〜80秒だけ書き出して確認
```

## しくみ
| ファイル | 役割 |
|---|---|
| `episodes/ep01.yaml` | 台本。セリフ・表情・手・動き・効果音・背景・BGMを1行ずつ書く |
| `studio/chars.py` | キャラの絵（表情・口の形・まばたき・手のポーズ）。グラデーション塗り・影・ハイライトつき |
| `studio/stage.py` | 背景（へや・こうえん）と小道具（テーブル・ケーキ） |
| `studio/voice.py` | 声。VOICEVOX（本番）／ぴこぴこ音（仮）。母音に合わせて口パク |
| `studio/render.py` | 台本 → 動画。字幕・ズーム・ジャンプ・ゆれ・BGM・効果音 |

## 声（VOICEVOX）
- 無料で、クレジットを書けば商用利用できます（YouTubeの収益化もOK）。声ごとの規約は公式サイトで確認してください。
- 使った声は、説明欄に `VOICEVOX:雨晴はう` のように書きます。
- 声は `ep01.yaml` の `voicevox:` でキャラごとに変えられます（番号はVOICEVOXのスタイルID）。

## 出力
`anime/output/` に mp4 が出ます。VOICEVOX を使わなかったときは、ファイル名の末尾が `-仮の声` になります。
