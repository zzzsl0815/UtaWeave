"""Compare candidate performances to the supplied score, without a source singer."""

from difflib import SequenceMatcher
from functools import lru_cache
import math
from pathlib import Path
import re
import sys
import unicodedata

import numpy as np
import soundfile as sf
import soxr
from ..conditioning import NOTE_UNITS
from ..selection import atomic_json

LATIN = re.compile(r"[a-z]+(?:'[a-z]+)*", re.I)


@lru_cache(maxsize=2048)
def morae(text):
    import pyopenjtalk

    tokens = []
    for part in re.split(
        "(" + LATIN.pattern + ")", unicodedata.normalize("NFKC", text).lower(), flags=re.I
    ):
        if LATIN.fullmatch(part):
            tokens.append(part)
            continue
        # Katakana tells the frontend these are already authored readings.
        part = "".join(chr(ord(c) + 96) if "ぁ" <= c <= "ゖ" else c for c in part)
        if part.strip():
            onset = ""
            for phone in pyopenjtalk.g2p(part).split():
                if phone in ("N", "cl"):
                    tokens.append(phone)
                    onset = ""
                elif phone.lower() in ("a", "i", "u", "e", "o"):
                    tokens.append(onset + phone.lower())
                    onset = ""
                elif phone not in ("pau", "sil"):
                    onset += phone
    return tuple(tokens)


def difference(expected, observed):
    prev = list(range(len(observed) + 1))
    for i, a in enumerate(expected, 1):
        row = [i]
        for j, b in enumerate(observed, 1):
            row.append(min(row[-1] + 1, prev[j] + 1, prev[j - 1] + (a != b)))
        prev = row
    return prev[-1] / max(1, len(expected))


def pitch_error(x, score):
    import pyworld

    wave = np.ascontiguousarray(x, dtype="float64")
    hz, t = pyworld.dio(wave, 16000, f0_floor=55, f0_ceil=1200, frame_period=10.0)
    hz = pyworld.stonemask(wave, hz, t, 16000)
    voiced = np.flatnonzero(hz > 0)
    if len(voiced) < 3:
        return 12.0
    units = np.cumsum([NOTE_UNITS[n] for n in score["note"]])
    # Compare the melodic contour over each take's voiced span. This grid is
    # solely for ranking; no generated PCM is resampled to match these times.
    u = (t[voiced] - t[voiced[0]]) / max(0.01, t[voiced[-1]] - t[voiced[0]]) * units[-1]
    target = np.asarray(score["pitch"])[np.minimum(np.searchsorted(units, u), len(units) - 1)]
    mask = target > 0
    measured = 69 + 12 * np.log2(hz[voiced] / 440)
    return float(np.median(abs(measured[mask] - target[mask]))) if np.any(mask) else 12.0


def acoustic(cfg):
    import json
    import onnxruntime as ort

    vocab = {v: k for k, v in json.loads(Path(cfg["ctc_vocab"]).read_text()).items()}
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    options.inter_op_num_threads = 1
    net = ort.InferenceSession(cfg["ctc_model"], options, providers=["CPUExecutionProvider"])

    def recognize(x):
        ids = net.run(["pred_ids"], {"input_values": x[None]})[0][0]
        compact = ids[np.r_[True, ids[1:] != ids[:-1]]]
        return [
            vocab[int(i)]
            for i in compact
            if vocab[int(i)] not in ("<blank>", "<unk>", "SOS", "EOS")
        ]

    return recognize


def evaluate(cfg, job):
    import torch
    from qwen_asr import Qwen3ASRModel
    from ..web.workflow import read

    rows = read(job / "phrases.json")
    stats_path = job / "candidates.json"
    stats = read(stats_path) if stats_path.exists() else {}
    pending = [p for p in sorted((job / "takes").glob("*.flac")) if p.name not in stats]
    rec = acoustic(cfg)
    model = Qwen3ASRModel.from_pretrained(
        cfg["asr_model"],
        dtype=torch.bfloat16,
        device_map="cuda:0",
        attn_implementation="sdpa",
        max_inference_batch_size=8,
        max_new_tokens=128,
    )
    for start in range(0, len(pending), 8):
        group = pending[start : start + 8]
        samples, expected, languages, japanese = [], [], [], []
        for p in group:
            x, sr = sf.read(p, dtype="float32")
            wave = soxr.resample(x, sr, 16000)
            row = rows[int(p.stem.split("-")[0])]
            words = [w for w in row["score"]["word"] if w not in ("SP", "AP")]
            pure_en = all(LATIN.fullmatch(w.strip()) for w in " ".join(words).split())
            expected.append(tuple(t for w in words for t in morae(w)))
            japanese.append(not any(LATIN.search(w) for w in words))
            samples.append((wave, 16000))
            languages.append("English" if pure_en else "Japanese")
        texts = model.transcribe(audio=samples, language=languages, context="")
        for p, (wave, _), gold, is_ja, res in zip(
            group, samples, expected, japanese, texts, strict=True
        ):
            row = rows[int(p.stem.split("-")[0])]
            asr = difference(gold, morae(res.text))
            observable = rec(wave) if is_ja else []
            ph = difference(gold, observable) if is_ja else 0.0
            blocks = SequenceMatcher(None, gold, observable, autojunk=False).get_matching_blocks()[
                :-1
            ]
            missed = (
                (blocks[0].a + len(gold) - blocks[-1].a - blocks[-1].size if blocks else len(gold))
                if is_ja
                else 0
            )
            pitch = pitch_error(wave, row["score"])
            ratio = len(wave) / 16000 / row["duration"]
            rank = (
                asr
                + 1.45 * ph
                + 0.045 * min(pitch, 8)
                + 0.22 * abs(math.log(ratio))
                + 0.09 * min(3, missed)
            )
            stats[p.name] = dict(
                file=p.name,
                transcript=res.text,
                readback_error=asr,
                mora_error=ph if is_ja else None,
                missing_edges=missed,
                pitch_error=pitch,
                duration_ratio=ratio,
                rank=rank,
            )
        atomic_json(stats_path, stats)
    choices, retakes = [], []
    for i in range(len(rows)):
        candidates = [v for k, v in stats.items() if k.startswith(f"{i:04}-")]
        if len(candidates) < 2:
            raise ValueError(f"第 {i + 1} 句缺少候选")
        best = min(candidates, key=lambda c: (not 0.67 < c["duration_ratio"] < 1.5, c["rank"]))
        choices.append(best)
        if len(candidates) == 2 and (
            min(c["missing_edges"] for c in candidates) >= 2
            or all(
                c["readback_error"] > 0.4 and (c["mora_error"] is None or c["mora_error"] > 0.35)
                for c in candidates
            )
            or not 0.75 <= best["duration_ratio"] <= 1.45
        ):
            retakes.append(i)
    atomic_json(job / "selection.json", choices)
    atomic_json(job / "retakes.json", retakes)


if __name__ == "__main__":
    from ..web.workflow import config
    import os

    cfg = config(sys.argv[1])
    python = cfg.get("audit_python", sys.executable)
    if python != sys.executable:
        os.execv(python, [python, "-u", "-m", "song2voice.rendering.take_score", *sys.argv[1:]])
    evaluate(cfg, Path(sys.argv[2]))
