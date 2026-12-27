"""sounds: the BWAV blocks of the sound archives, on audio built here (no game files)."""

import struct
import subprocess
import sys
import unittest
from pathlib import Path

import numpy as np

from ootrr import sounds
from ootrr.formats import bwav


def tone(samples: int, channels: int = 1) -> bytes:
    t = np.arange(samples) / 48000
    wave = (0.5 * np.sin(2 * np.pi * 440 * t) * 32767).astype(np.int16)
    return bwav.build(np.stack([wave] * channels, 1))


class SoundBlockTest(unittest.TestCase):
    def test_short_sound_is_whole_in_the_block(self):
        source = tone(9000)
        block, stream = sounds.make_block(source, 1, 5504, streamed=False)
        self.assertEqual((len(block), stream), (5504, None))
        self.assertEqual(struct.unpack_from("<H", block, 0xC)[0], 0)  # no prefetch flag
        rate, pcm = bwav.decode(block)
        self.assertEqual(len(pcm), 9000)

    def test_long_sound_keeps_a_prefetch_and_a_stream(self):
        source = tone(60000)
        block, stream = sounds.make_block(source, 1, 8320, streamed=True)
        self.assertEqual(stream, source)
        self.assertEqual(len(block), 8320)
        self.assertEqual(struct.unpack_from("<H", block, 0xC)[0], 1)
        total, kept = struct.unpack_from("<II", block, bwav.HEADER + 8)
        self.assertEqual((total, kept), (60000, sounds.PREFETCH))
        start = struct.unpack_from("<I", block, bwav.HEADER + 0x30)[0]
        self.assertEqual(block[start:start + 8192], source[start:start + 8192])

    def test_stereo_prefetch_holds_both_channels(self):
        source = tone(60000, 2)
        block, stream = sounds.make_block(source, 2, 16576, streamed=True)
        count, total, start, offsets = sounds._layout(source)
        self.assertEqual(block[start + 8192:start + 16384], source[offsets[1]:offsets[1] + 8192])
        self.assertEqual(len(block), 16576)

    def test_channels_are_adapted_and_long_sounds_cut_to_short_blocks(self):
        block, stream = sounds.make_block(tone(60000, 2), 1, 5504, streamed=False)
        self.assertEqual((len(block), stream), (5504, None))
        rate, pcm = bwav.decode(block)
        self.assertEqual(pcm.shape[1], 1)
        self.assertLess(len(pcm), 10000)  # what the 5504-byte block can hold
        self.assertLess(int(abs(pcm[-5:]).max()), 500)  # faded out at the cut (the peak is 16000)

    def test_a_short_sound_in_a_long_slot_needs_no_stream(self):
        block, stream = sounds.make_block(tone(5000), 1, 8320, streamed=True)
        self.assertIsNone(stream)
        self.assertEqual(len(block), 8320)

    def test_choices(self):
        self.assertEqual(sounds.parse_choices(["cucco=horse", "menu_cursor=custom:A.wav"]),
                         {"cucco": "horse", "menu_cursor": "custom:A.wav"})
        for bad in (["nothing=horse"], ["cucco=nothing"], ["cucco="]):
            with self.assertRaises(ValueError):
                sounds.parse_choices(bad)
        self.assertEqual(sounds.valid_saved({"cucco": "cucco", "horse": "random", "x": "horse"}), {"horse": "random"})

    def test_disabled_sound_is_silent_even_in_a_long_slot(self):
        self.assertEqual(sounds.parse_choices(["cucco=disabled"]), {"cucco": "disabled"})
        self.assertEqual(sounds.valid_saved({"cucco": "disabled"}), {"cucco": "disabled"})
        self.assertEqual(sounds.draw("s", {"cucco": "disabled"}), {"cucco": "disabled"})
        silence = bwav.build(np.zeros((sounds.SILENCE_SAMPLES, 1), np.int16))
        block, stream = sounds.make_block(silence, 2, 5504, streamed=True)
        self.assertEqual((len(block), stream), (5504, None))
        rate, pcm = bwav.decode(block)
        self.assertEqual((pcm.shape[1], int(abs(pcm).max())), (2, 0))

    def test_random_takes_another_sound_of_the_category_and_follows_the_seed(self):
        a = sounds.draw("s", {"cucco": "random", "horse": "random"})
        self.assertEqual(a, sounds.draw("s", {"cucco": "random", "horse": "random"}))
        self.assertEqual(sounds.sounds()[a["cucco"]]["category"], "voices")
        self.assertNotEqual(a["cucco"], "cucco")
        self.assertEqual(sounds.draw("s", {"cucco": "vanilla"}), {})

    def test_catalog_entries_are_well_formed(self):
        for key, s in sounds.sounds().items():
            self.assertIn(s["category"], sounds.categories(), key)
            self.assertTrue(s["entries"], key)
            for archive, entry in s["entries"]:
                self.assertTrue(archive and entry.startswith(("SE_", "NV_")), (key, entry))


class NoWaveModuleTest(unittest.TestCase):
    def test_import_without_wave(self):
        """Archipelago's frozen Python has no `wave`: the client still imports the sounds to build the mod."""
        code = "import sys; sys.modules['wave'] = None; from ootrr import music, sounds"
        subprocess.run([sys.executable, "-c", code], check=True, cwd=Path(__file__).resolve().parent.parent)


if __name__ == "__main__":
    unittest.main()
