"""Make native VocalRender prompts directly from a lyric-bearing MIDI."""

from bisect import bisect_right
from functools import lru_cache
import math
import re
import unicodedata

from .midi_score import inspect_midi, embedded_midi_lyrics
from .conditioning import NOTE_UNITS, compiled_duration, conditioning_bpm

TARGET = 10.5
MAXIMUM = 15.6
TIES = {"-", "ー", "+", "－"}
REST = {"SP", "AP", "BR", "<SP>", "<AP>"}


@lru_cache(maxsize=2048)
def reading(text):
    text = unicodedata.normalize("NFKC", text).strip()
    # Keep explicit kana verbatim, including particles and sung loanword readings.
    if re.search("[一-龯々〆]", text):
        import pyopenjtalk

        text = "".join(
            pyopenjtalk.g2p(part, kana=True) if re.search("[一-龯々〆]", part) else part
            for part in re.split(r"([A-Za-z]+(?:['’][A-Za-z]+)*)", text)
        )
    return "".join(chr(ord(c) - 96) if "ァ" <= c <= "ヶ" else c for c in text)


def melody(info):
    pairs = []
    for track in info["tracks"]:
        if track["polyphonic"]:
            continue
        for source in info["lyric_tracks"]:
            try:
                result = embedded_midi_lyrics(info, track["index"], source["index"])
            except ValueError:
                continue
            pairs.append((source["index"] == track["index"], track, result))
    own = [item for item in pairs if item[0]]
    choices = own or pairs
    if len(choices) != 1:
        if not choices and len(info["tracks"]) == 1 and len(info["lyric_tracks"]) == 1:
            embedded_midi_lyrics(info, info["tracks"][0]["index"], info["lyric_tracks"][0]["index"])
        raise ValueError("请上传含有一个可确定的单声部歌词旋律的 MIDI，歌词事件需对应音符起点。")
    return choices[0][1:]


def units(info):
    track, lyrics = melody(info)
    boundaries = {p["note_start"] for p in lyrics["phrases"] or []}
    changes = info["tempo_changes"]
    times = [change["seconds"] for change in changes]
    result = []
    after_rest = False
    for i, (note, raw) in enumerate(zip(track["notes"], lyrics["labels"], strict=True)):
        label = unicodedata.normalize("NFKC", raw.strip())
        if label.upper() in REST:
            after_rest = True
            continue
        if label in TIES:
            if not result or after_rest:
                raise ValueError(f"第 {i + 1} 个音符是延音，前面缺少可延续的歌词")
            result[-1]["notes"].append(note)
        else:
            word = reading(label)
            if not word:
                raise ValueError(f"第 {i + 1} 个音符缺少读音")
            result.append(
                dict(
                    word=word,
                    notes=[note],
                    boundary=i in boundaries or after_rest,
                    bpm=conditioning_bpm(changes[bisect_right(times, note["start"]) - 1]["bpm"]),
                )
            )
        after_rest = False
    return result


def sustained_units(words):
    """Carry the final vowel into another prompt only for an overlong melisma."""
    out = []
    for unit in words:
        notes = unit["notes"]
        if notes[-1]["end"] - notes[0]["start"] <= MAXIMUM:
            out.append(unit)
            continue
        import pyopenjtalk

        vowel = next(
            (
                p.lower()
                for p in reversed(pyopenjtalk.g2p(unit["word"]).split())
                if p.lower() in ("a", "i", "u", "e", "o", "n")
            ),
            None,
        )
        if not vowel:
            raise ValueError(
                f"无法确定超长延音「{unit['word']}」的延续元音，请在 MIDI 内写明唱出的元音"
            )
        held = dict(a="あ", i="い", u="う", e="え", o="お", n="ん")[vowel]
        group = dict(unit, notes=[])
        for note in notes:
            length = note["end"] - note["start"]
            count = math.ceil(length / MAXIMUM)
            for i in range(count):
                a = note["start"] + i * length / count
                b = note["start"] + (i + 1) * length / count
                if group["notes"] and b - group["notes"][0]["start"] > MAXIMUM:
                    out.append(group)
                    group = dict(unit, word=held, notes=[], boundary=True, language_break=False)
                group["notes"].append(dict(note, start=a, end=b))
        out.append(group)
    return out


def partition(words):
    """Prefer authored lines and true rests. A legato passage can split between words."""
    best = [0.0] + [math.inf] * len(words)
    previous = [0] * (len(words) + 1)
    for right in range(1, len(words) + 1):
        for left in range(right - 1, -1, -1):
            duration = words[right - 1]["notes"][-1]["end"] - words[left]["notes"][0]["start"]
            if duration > MAXIMUM and left != right - 1:
                break
            if left + 1 < right:
                following = words[left + 1]
                gap = following["notes"][0]["start"] - words[left]["notes"][-1]["end"]
                if (
                    gap > 2.5
                    or following["bpm"] != words[left]["bpm"]
                    or following.get("language_break")
                ):
                    break
            gap = (
                words[left]["notes"][0]["start"] - words[left - 1]["notes"][-1]["end"]
                if left
                else 1.0
            )
            cut = 0 if not left or words[left]["boundary"] else 3 + 15 * max(0, 1 - gap / 0.4)
            cost = best[left] + (duration - TARGET) ** 2 + cut
            if cost < best[right]:
                best[right], previous[right] = cost, left
    spans = []
    right = len(words)
    while right:
        left = previous[right]
        spans.append(words[left:right])
        right = left
    return spans[::-1]


def tokens(events, bpm):
    # Optimize cumulative boundaries as well as individual note lengths.
    atom = 60 / bpm / 16
    choices = [(round(units * 16), name) for name, units in NOTE_UNITS.items()]
    states = {0: (0.0, [])}
    for start, end, _ in events:
        target, width = end / atom, (end - start) / atom
        new = {}
        for ticks, (cost, path) in states.items():
            for step, name in choices:
                stop = ticks + step
                error = cost + (stop - target) ** 2 + 0.4 * (step - width) ** 2
                if stop not in new or error < new[stop][0]:
                    new[stop] = (error, path + [name])
        states = dict(sorted(new.items(), key=lambda item: item[1][0])[:24])
    return min(states.values())[1]


def compile_phrase(group, number):
    start = group[0]["notes"][0]["start"]
    bpm = group[0]["bpm"]
    words, owners, events = [], [], []
    cursor = start

    def event(a, b, pitch, owner):
        parts = max(1, math.ceil((b - a) * bpm / 60 / 4))
        for i in range(parts):
            events.append(
                (a - start + (b - a) * i / parts, a - start + (b - a) * (i + 1) / parts, pitch)
            )
            owners.append(owner)

    for unit in group:
        owner = None
        for n in unit["notes"]:
            onset, end = n["start"], n["end"]
            if onset - cursor > 0.035:
                if owner is None:
                    words.append("SP")
                    rest_owner = len(words) - 1
                else:
                    # A rest within a melisma is timed under the same lyric owner.
                    rest_owner = owner
                event(cursor, onset, 0, rest_owner)
                cursor = onset
            if owner is None:
                words.append(unit["word"])
                owner = len(words) - 1
            event(cursor, end, n["pitch"], owner)
            cursor = end
    score = dict(
        item_name=f"phrase-{number:04}",
        bpm=bpm,
        word=words,
        pitch=[e[2] for e in events],
        note=tokens(events, bpm),
        pitch2word=owners,
    )
    return dict(score=score, onset=start, release=cursor, duration=compiled_duration(score))


def plan(path):
    words = units(inspect_midi(path))
    if not words:
        raise ValueError("MIDI 中没有可演唱的歌词")
    # Break between separately authored English and Japanese lines, keeping
    # English words embedded in a Japanese lyric line in their original positions.
    starts = [0] + [i for i in range(1, len(words)) if words[i]["boundary"]] + [len(words)]
    last = None
    for a, b in zip(starts, starts[1:]):
        english = all(re.fullmatch(r"[A-Za-z'’ .!?-]+", u["word"]) for u in words[a:b])
        words[a]["language_break"] = last is not None and english != last
        last = english
    return [
        compile_phrase(group, n) for n, group in enumerate(partition(sustained_units(words)), 1)
    ]
