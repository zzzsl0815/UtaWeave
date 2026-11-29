"""Native-rate joins, retaining actual sung samples and MIDI phrase pauses."""

import numpy as np
import soundfile as sf

from ..selection import atomic_json


def edges(x, sr):
    frame = sr // 100
    signal = x.astype("float64") / 2**31
    blocks = np.pad(signal, (0, (-len(signal)) % frame)).reshape(-1, frame)
    active = np.flatnonzero(np.mean(blocks**2, axis=1) > 1e-6)
    if not len(active):
        raise ValueError("生成的唱句为空")
    return int(active[0] * frame), min(len(x), int(active[-1] + 1) * frame)


def assemble(job):
    from ..web.workflow import read

    rows, choices = read(job / "phrases.json"), read(job / "selection.json")
    rate = 48000
    previous_release = None
    previous_tail = 0
    joins = []
    temp = job / "vocal.tmp.wav"
    with sf.SoundFile(temp, "w", samplerate=rate, channels=1, subtype="PCM_24") as target:
        for row, choice in zip(rows, choices, strict=True):
            pcm, sr = sf.read(job / "takes" / choice["file"], dtype="int32")
            if sr != rate or pcm.ndim != 1:
                raise ValueError("唱句的音频格式不一致")
            attack, release = edges(pcm, sr)
            lo = max(0, attack - round(sr * 0.12))
            hi = min(len(pcm), release + round(sr * 0.18))
            gap = (
                0
                if previous_release is None
                else max(
                    0, round(sr * (row["onset"] - previous_release)) - previous_tail - (attack - lo)
                )
            )
            remaining = gap
            while remaining:
                count = min(remaining, sr)
                target.write(np.zeros(count, dtype="int32"))
                remaining -= count
            joins.append(dict(start=target.tell(), first=lo, last=hi, gap=gap, take=choice["file"]))
            target.write(pcm[lo:hi])
            previous_tail, previous_release = hi - release, row["release"]
        seconds = target.tell() / rate
    temp.replace(job / "vocal.wav")
    atomic_json(job / "joins.json", joins)
    return seconds
