import unittest

from song2voice.conditioning import compiled_duration, conditioning_bpm


class ConditioningSafety(unittest.TestCase):
    def test_compiled_preflight_blocks_unsupported_bpm_and_duration(self):
        for bpm in [120,255,278,512,.5]:
            self.assertTrue(1<=conditioning_bpm(bpm)<=255)
        with self.assertRaisesRegex(ValueError,'BPM'):
            compiled_duration(dict(bpm=278,note=['<NOTE_4>']))
        with self.assertRaisesRegex(ValueError,'短句上限'):
            compiled_duration(dict(bpm=120,note=['<NOTE_1>']*12))
