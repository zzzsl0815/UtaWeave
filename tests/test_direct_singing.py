import json
from pathlib import Path
import tempfile
import unittest

import mido
import numpy as np
import soundfile as sf

from song2voice.direct_score import plan, sustained_units
from song2voice.rendering.direct_join import assemble


class DirectSingingTests(unittest.TestCase):
    def test_tempo_map_explicit_kana_continuation_and_long_pause(self):
        midi = mido.MidiFile(charset="utf-8", ticks_per_beat=480)
        t = midi.add_track()
        for label, pitch, delay in [
            ("ふぉ", 60, 0),
            ("-", 62, 0),
            ("ろ", 65, 0),
            ("ゆ", 65, 0),
            ("あ", 67, 2400),
        ]:
            if label == "ろ":
                t.append(mido.MetaMessage("set_tempo", tempo=625000))
            t.append(mido.MetaMessage("lyrics", text=label, time=delay))
            t.append(mido.Message("note_on", note=pitch, velocity=80))
            t.append(mido.Message("note_off", note=pitch, time=480))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "score.mid"
            midi.save(p)
            rows = plan(p)
        self.assertEqual([r["score"]["bpm"] for r in rows], [120, 96, 96])
        self.assertEqual([r["score"]["word"] for r in rows], [["ふぉ"], ["ろ", "ゆ"], ["あ"]])
        self.assertEqual(rows[0]["score"]["pitch2word"], [0, 0])
        self.assertEqual(rows[0]["score"]["pitch"], [60, 62])
        self.assertAlmostEqual(rows[2]["onset"] - rows[1]["release"], 3.125)

    def test_sample_exact_native_join(self):
        rng = np.random.default_rng(17)
        sr = 48000
        with tempfile.TemporaryDirectory() as d:
            job = Path(d)
            (job / "takes").mkdir()
            rows = [dict(onset=4, release=5), dict(onset=9, release=10)]
            (job / "phrases.json").write_text(json.dumps(rows))
            choices = []
            for i in range(2):
                name = str(i) + ".flac"
                pcm = np.zeros(sr * 2, "int32")
                pcm[sr // 2 : -sr // 2] = rng.integers(-30000, 30000, sr, dtype="int32") * 65536
                sf.write(job / "takes" / name, pcm, sr, subtype="PCM_24")
                choices.append(dict(file=name))
            (job / "selection.json").write_text(json.dumps(choices))
            assemble(job)
            wave, rate = sf.read(job / "vocal.wav", dtype="int32")
            self.assertEqual(rate, sr)
            joins = json.loads((job / "joins.json").read_text())
            for j in joins:
                source, _ = sf.read(
                    job / "takes" / j["take"], start=j["first"], stop=j["last"], dtype="int32"
                )
                np.testing.assert_array_equal(source, wave[j["start"] : j["start"] + len(source)])
            pause = wave[joins[0]["last"] - joins[0]["first"] : joins[1]["start"]]
            self.assertEqual(len(pause), sr * 4 - round(0.30 * sr))
            self.assertFalse(np.any(pause))

    def test_authored_karaoke_text_and_unrelated_accompaniment(self):
        midi = mido.MidiFile(charset="utf-8")
        t = midi.add_track()
        for label in ["/ふぉ", "ろ", "ゆ"]:
            t.append(mido.MetaMessage("text", text=label))
            t.append(mido.Message("note_on", note=60))
            t.append(mido.Message("note_off", note=60, time=480))
        other = midi.add_track()
        for k in [40, 40, 44]:
            other.append(mido.Message("note_on", note=k, velocity=80))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "score.mid"
            midi.save(p)
            self.assertEqual(plan(p)[0]["score"]["word"], ["ふぉ", "ろ", "ゆ"])

    def test_long_hold_keeps_pitch_and_extends_only_the_vowel(self):
        unit = dict(word="よ", bpm=120, notes=[dict(start=0, end=38, pitch=64)])
        groups = sustained_units([unit])
        self.assertEqual([g["word"] for g in groups], ["よ", "お", "お"])
        self.assertEqual([g["notes"][0]["pitch"] for g in groups], [64] * 3)
        self.assertEqual(groups[-1]["notes"][-1]["end"], 38)
