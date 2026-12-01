"""セリフの音声と口パクのタイミング。

2つの方式を切りかえられる:
  VoicevoxVoice … VOICEVOX（無料・クレジット表記で商用OK）のエンジンにHTTPで頼む。本番用。
                   VOICEVOXアプリを起動しておけば http://127.0.0.1:50021 で使える。
  BlipVoice     … 声の代わりに「ぴこぴこ音」を鳴らす。VOICEVOXが無いときの確認用。

どちらも (音声の波形, 口の形のタイムライン[(開始秒, 終了秒, 母音)]) を返す。
"""
from __future__ import annotations

import io
import json
import urllib.parse
import urllib.request
import wave

import numpy as np

SR = 24000

# かな → 母音
_ROWS = {
    "a": "あかさたなはまやらわがざだばぱぁゃアカサタナハマヤラワガザダバパァャ",
    "i": "いきしちにひみりぎじぢびぴぃイキシチニヒミリギジヂビピィ",
    "u": "うくすつぬふむゆるぐずづぶぷぅゅゥクスツヌフムユルグズヅブプゥュウヴ",
    "e": "えけせてねへめれげぜでべぺぇエケセテネヘメレゲゼデベペェ",
    "o": "おこそとのほもよろをごぞどぼぽぉょオコソトノホモヨロヲゴゾドボポォョ",
}
VOWEL = {ch: v for v, chars in _ROWS.items() for ch in chars}
SMALL = set("ゃゅょぁぃぅぇぉャュョァィゥェォ")


def kana_morae(text: str) -> list[str]:
    """ざっくり母音の列にする（かな以外は「あ」として数える）。"""
    out = []
    for ch in text:
        if ch in SMALL and out:
            out[-1] = VOWEL[ch]
        elif ch in VOWEL:
            out.append(VOWEL[ch])
        elif ch in "んンっッー":
            out.append("n" if ch in "んンっッ" else (out[-1] if out else "a"))
        elif "一" <= ch <= "鿿":
            out += ["a", "i"]
        elif ch.isalnum():
            out.append("a")
    return out


class BlipVoice:
    """ぴこぴこ音の仮の声。キャラごとに高さを変える。"""

    def __init__(self, pitches: dict[str, float]):
        self.pitches = pitches

    def say(self, text: str, speaker: str) -> tuple[np.ndarray, list[tuple[float, float, str]]]:
        base = self.pitches.get(speaker, 440)
        morae = kana_morae(text)
        step = 0.13  # VOICEVOXのふつうの速さに近づける
        n = int(SR * (len(morae) * step + 0.05))
        out = np.zeros(n)
        timeline = []
        rng = np.random.default_rng(abs(hash(text)) % 2**32)
        vf = {"a": 1.0, "i": 1.25, "u": 0.9, "e": 1.12, "o": 0.95, "n": 0.8}
        for i, v in enumerate(morae):
            t0 = i * step
            timeline.append((t0, t0 + step * 0.85, v))
            if v == "n":
                continue
            f = base * vf[v] * (1 + rng.uniform(-0.04, 0.04))
            m = int(SR * step * 0.8)
            tt = np.arange(m) / SR
            env = np.minimum(1, tt / 0.008) * np.exp(-tt * 18)
            tone = np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt)
            s = int(SR * t0)
            out[s:s + m] += tone * env * 0.25
        return out, timeline


class VoicevoxVoice:
    """VOICEVOX エンジン（HTTP）。speakers はキャラ名 → スタイルID。"""

    def __init__(self, speakers: dict[str, int], url: str = "http://127.0.0.1:50021",
                 speed: float = 1.05):
        self.speakers, self.url, self.speed = speakers, url.rstrip("/"), speed

    def _post(self, path: str, params: dict, body: bytes | None = None, json_body=None):
        q = urllib.parse.urlencode(params)
        data = json.dumps(json_body).encode() if json_body is not None else body or b""
        req = urllib.request.Request(f"{self.url}{path}?{q}", data=data, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read()

    def available(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.url}/version", timeout=3):
                return True
        except Exception:  # noqa: BLE001
            return False

    def say(self, text: str, speaker: str):
        sid = self.speakers[speaker]
        query = json.loads(self._post("/audio_query", {"text": text, "speaker": sid}))
        query["speedScale"] = self.speed
        query["outputSamplingRate"] = SR
        query["prePhonemeLength"] = 0.05
        query["postPhonemeLength"] = 0.05
        wav = self._post("/synthesis", {"speaker": sid}, json_body=query)
        with wave.open(io.BytesIO(wav)) as w:
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(float) / 32768
            if w.getnchannels() == 2:
                pcm = pcm.reshape(-1, 2).mean(axis=1)
        # 口パク: モーラごとの母音と長さ
        t = query["prePhonemeLength"] / query["speedScale"]
        timeline = []
        for phrase in query["accent_phrases"]:
            for mora in phrase["moras"]:
                d = ((mora.get("consonant_length") or 0) + mora["vowel_length"]) / query["speedScale"]
                v = mora["vowel"].lower()
                timeline.append((t, t + d, v if v in "aiueo" else "n"))
                t += d
            if phrase.get("pause_mora"):
                t += phrase["pause_mora"]["vowel_length"] / query["speedScale"]
        return pcm, timeline
