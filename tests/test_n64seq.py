"""n64seq / n64synth / n64_to_bwav: Nintendo 64 sequences, on a sequence written byte by byte."""

import unittest

import numpy as np

from ootrr import n64seq, n64synth
from ootrr.formats import bwav
from ootrr.tools import n64_to_bwav

# sequence: channel 0 at 0x0D, tempo 120, waits 0x60 ticks, loops from 0x04
#   channel 0: instrument 3, volume 100, pan 40, layer 0 at 0x1A, waits 0x60, ends
#   layer 0: transpose 0, a loop of two notes (pitch 24, 48 ticks, velocity 100, gate 0xC0) + a rest + a short note
SEQ = bytes([
    0xD3, 0x20, 0xD5, 0x32,                      # 00
    0xD7, 0x00, 0x01,                            # 04 (loop target)
    0xDD, 0x78,                                  # 07 tempo
    0x90, 0x00, 0x0F,                            # 09 load channel 0 at 0x0F
    0xFD, 0x60, 0xFB, 0x00, 0x04,                # 0C delay 96, jump 0x04 -> the song loops   (0x0C..0x10)
])
# the channel script must start at 0x0F: rebuild with the right offsets below
CHANNEL = bytes([0xC1, 0x03, 0xDF, 0x64, 0xDD, 0x28, 0x88, 0x00, 0x00, 0xFD, 0x60, 0xFF])
LAYER = bytes([0xC2, 0x00, 0xF8, 0x02, 0x18, 0x30, 0x64, 0xC0, 0xF7, 0xC0, 0x30, 0x98, 0x64, 0xC0, 0xFF])


def build() -> bytes:
    head = bytearray(SEQ)
    channel_at = len(head)
    head[10:12] = channel_at.to_bytes(2, "big")
    channel = bytearray(CHANNEL)
    layer_at = channel_at + len(channel)
    channel[7:9] = layer_at.to_bytes(2, "big")
    return bytes(head + channel + LAYER)


class N64SeqTest(unittest.TestCase):
    def test_notes_tempo_and_loop(self):
        song = n64seq.parse(build())
        self.assertTrue(song.loops)
        self.assertEqual((song.loop_start, song.length), (0, 0x60))
        self.assertIn((0, 120), song.tempo)
        starts = [(n.start, n.length, n.pitch, n.velocity) for n in song.notes]
        # pitch 24 + 21, 48 ticks with gate 0xC0: released when a quarter of the delay is left, so it sounds 12 ticks;
        # the loop runs twice; then a rest of 48 and a note
        self.assertEqual(starts[:2], [(0, 12, 45, 100), (48, 12, 45, 100)])
        self.assertEqual(song.instrument, {0: 3})
        self.assertEqual((song.volume[0], song.pan[0]), (100, 40))

    def test_variable_length_delay_and_unknown_opcode(self):
        script = n64seq._Script(bytes([0x81, 0x2C, 0x05]), 0)
        self.assertEqual(script.delay(), 0x12C)
        self.assertEqual(script.delay(), 5)
        with self.assertRaises(n64seq.SeqError):
            n64seq.parse(bytes([0xD3, 0x20, 0xD5, 0x32, 0xD7, 0, 1, 0xCE, 0xFF, 0, 0, 0]))
        with self.assertRaises(n64seq.SeqError):
            n64seq.parse(b"\xD3")

    def test_console_commands_that_other_tools_write(self):
        """Packs from other tools use sequence-level commands (0x87 read port, 0xF1 note list, 0xCC load, 0xC6 stop...)
        and channel commands (0xD1, 0xC3, 0xCC, 0xB0) that must be skipped with the right argument sizes."""
        # sequence: 0xF1 4 (allocate notes), 0x87 (read port), 0xCC 5 (load 5), 0xC8 5 (subtract: 0), channel 0 at 0x14,
        # beqz -> skipped jump target, a 96-tick wait, 0xC6 (stop)
        head = bytes([0xD3, 0x20, 0xD5, 0x32, 0xD7, 0xFF, 0xFF, 0xF1, 0x04, 0x87, 0xCC, 0x05, 0xC8, 0x05,
                      0x90, 0x00, 0x1B, 0xFD, 0x60, 0xC6, 0xFF, 0, 0, 0, 0, 0, 0])
        self.assertEqual(len(head), 0x1B)
        channel = bytes([0xD1, 0x02, 0xC3, 0xCC, 0x01, 0xB0, 0x00, 0x00, 0x88, 0x00, 0x00, 0xFD, 0x60, 0xFF])
        channel = channel[:9] + (0x1B + len(channel)).to_bytes(2, "big") + channel[11:]
        layer = bytes([0xC2, 0x00, 0x18, 0x30, 0x64, 0xC0, 0xFF])
        song = n64seq.parse(head + channel + layer)
        self.assertEqual((len(song.notes), song.skipped, song.length), (1, 0, 0x60))

    def test_fanfares_are_not_songs(self):
        import tempfile
        import zipfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)

            def pack(name, kind):
                with zipfile.ZipFile(folder / name, "w") as z:
                    z.writestr("a.meta", f"Name\n-\n{kind}\nHyruleField\n")
                    z.writestr("a.seq", build())
                return folder / name
            self.assertTrue(n64_to_bwav.is_jingle(pack("f.ootrs", "fanfare")))
            self.assertTrue(n64_to_bwav.is_jingle(pack("o.ootrs", "ocarinasong")))
            self.assertFalse(n64_to_bwav.is_jingle(pack("b.ootrs", "BGM")))
            for name, expected in (("x_3_8-9-10.zseq", True), ("x_3_9-10.zseq", True), ("x_3_0-1-3.zseq", False),
                                   ("x_3_8-3.zseq", False)):
                (folder / name).write_bytes(build())
                self.assertEqual(n64_to_bwav.is_jingle(folder / name), expected, name)
            with zipfile.ZipFile(folder / "m.mmrs", "w") as z:
                z.writestr("categories.txt", "8,10")
                z.writestr("28.zseq", build())
            self.assertTrue(n64_to_bwav.is_jingle(folder / "m.mmrs"))
            # no label: a sequence that loops is a song
            (folder / "plain.zseq").write_bytes(build())
            self.assertFalse(n64_to_bwav.is_jingle(folder / "plain.zseq"))

    def test_render_follows_the_song(self):
        song = n64seq.parse(build())
        audio, loop_start, loop_end = n64synth.render(song)
        seconds = 0x60 / (48 * 120 / 60)  # 96 ticks at 120 bpm
        self.assertEqual(audio.shape, (int(seconds * n64synth.RATE), 2))
        self.assertEqual((loop_start, loop_end), (0, len(audio)))
        self.assertGreater(float(np.abs(audio).max()), 0.05)
        self.assertLessEqual(float(np.abs(audio).max()), 1.0)
        left, right = np.abs(audio[:, 0]).sum(), np.abs(audio[:, 1]).sum()
        self.assertGreater(left, right)  # pan 40 of 127: to the left

    def test_conversion_gives_a_loopable_bwav(self):
        data = n64_to_bwav.to_bwav(build())
        info = bwav.parse(data)
        self.assertEqual((len(info.channels), info.rate), (2, 48000))
        self.assertEqual((info.loop_start, info.loop_end), (0, bwav.WHOLE))

    def test_drums_and_tempo_change(self):
        seq = bytearray(build())
        seq[8] = 60  # tempo 60: twice as long
        song = n64seq.parse(bytes(seq))
        audio, _, _ = n64synth.render(song)
        self.assertAlmostEqual(len(audio) / n64synth.RATE, 0x60 / (48 * 60 / 60), places=2)
        for note in song.notes:
            note.instrument = n64seq.DRUMS
        self.assertEqual(n64synth._kinds(song)[0], "drums")


class N64BankTest(unittest.TestCase):
    """The ROM side, without a ROM: byte orders, the sample voice and its envelope."""

    def test_byte_orders(self):
        from ootrr import n64rom
        z64 = bytes([0x80, 0x37, 0x12, 0x40, 1, 2, 3, 4])
        self.assertEqual(n64rom._big_endian(z64), z64)
        self.assertEqual(n64rom._big_endian(bytes([0x37, 0x80, 0x40, 0x12, 2, 1, 4, 3])), z64)
        self.assertEqual(n64rom._big_endian(bytes([0x40, 0x12, 0x37, 0x80, 4, 3, 2, 1])), z64)
        with self.assertRaises(n64rom.RomError):
            n64rom._big_endian(b"abcdefgh")

    def test_sample_voice_pitch_and_loop(self):
        from ootrr import n64rom
        # a looped 100-sample sine period at tuning 1.0: key 39 plays it at 32 kHz, so one octave up plays it twice as fast
        pcm = (np.sin(2 * np.pi * np.arange(320) / 32) * 20000).astype(np.int16)  # 10 periods of 32 samples
        tuned = n64rom.Tuned(n64rom.Sample(pcm, 0, 320, 0xFFFFFFFF), 1.0)
        env = n64rom.Envelope([(1, 32767), (-1, 0)])
        low = n64synth._sample_voice(tuned, 39, 0.5, env, 255)
        high = n64synth._sample_voice(tuned, 51, 0.5, env, 255)

        def freq(voice):
            body = voice[2000:20000]
            return ((body[:-1] < 0) & (body[1:] >= 0)).sum() / (len(body) / n64synth.RATE)

        self.assertAlmostEqual(freq(low), 32000 / 32, delta=60)  # 1000 Hz
        self.assertAlmostEqual(freq(high) / freq(low), 2.0, delta=0.05)
        self.assertGreater(len(low), int(0.5 * n64synth.RATE))  # held for the loop, no end
        once = n64rom.Tuned(n64rom.Sample(pcm, 0, 0, 0), 1.0)
        self.assertLess(len(n64synth._sample_voice(once, 39, 2.0, env, 255)), int(0.5 * n64synth.RATE))  # ends with the data

    def test_envelope_hold_release_and_stop(self):
        from ootrr import n64rom
        t = np.arange(int(2 * n64synth.RATE)) / n64synth.RATE
        env = n64synth._envelope(n64rom.Envelope([(6, 32767), (-1, 0)]), t, 1.0, 0.2)
        self.assertAlmostEqual(float(env[int(0.5 * n64synth.RATE)]), 1.0, places=2)  # held after the attack
        self.assertAlmostEqual(float(env[int(1.0 * n64synth.RATE) - 10]), 1.0, places=2)
        self.assertAlmostEqual(float(env[-1]), 0.0, places=3)  # released
        stop = n64synth._envelope(n64rom.Envelope([(6, 32767), (6, 0), (0, 0)]), t, 1.5, 0.2)
        self.assertEqual(float(stop[int(0.5 * n64synth.RATE)]), 0.0)  # the envelope ends the note


    def test_custom_bank_of_a_pack(self):
        """A soundfont a pack brings: one instrument whose sample is a .zsound the bank points at by placeholder."""
        import struct
        from ootrr import n64rom
        raw = bytearray(0x90)
        struct.pack_into(">II", raw, 0, 0, 0)  # no drums, no effects
        struct.pack_into(">I", raw, 8, 0x10)  # instrument 0
        struct.pack_into(">BBBBI", raw, 0x10, 0, 0, 127, 200, 0x30)
        struct.pack_into(">If", raw, 0x10 + 8 + 8, 0x40, 1.0)  # normal sample
        struct.pack_into(">hhhh", raw, 0x30, 6, 32767, -1, 0)
        struct.pack_into(">IIII", raw, 0x40, 18, 0x300000, 0x50, 0x60)  # 2 frames of VADPCM
        struct.pack_into(">IIII", raw, 0x50, 0, 32, 0, 0)  # loop: start, end, count 0
        struct.pack_into(">ii", raw, 0x60, 2, 1)  # book: order 2, one predictor
        rom = n64rom.Rom.__new__(n64rom.Rom)
        rom._samples, rom.banks, rom.table = {}, [], b""
        meta = bytes([2, 2, 0x01, 0xFF, 1, 0, 0, 0])  # sample bank 1, 1 instrument
        zsound = bytes([0x00] + [0x11] * 8 + [0x00] + [0x00] * 8)
        font = rom.custom_font(bytes(raw), meta, {0x300000: zsound})
        self.assertEqual(len(font.instruments), 1)
        tuned = font.instruments[0].pick(30)
        self.assertEqual((len(tuned.sample.pcm), tuned.tuning), (32, 1.0))
        self.assertEqual(font.instruments[0].release, 200)
        self.assertTrue(any(tuned.sample.pcm))  # the .zsound data was decoded
        # without the .zsound the sample cannot be found (its offset is outside the sample banks): left out
        self.assertIsNone(rom.custom_font(bytes(raw), meta, {}).instruments[0].normal)

    def test_font_numbers(self):
        from pathlib import Path
        self.assertEqual(n64_to_bwav.font_number(Path("ALTTP-Cave_3_2-3.zseq")), ("oot", 3))
        self.assertEqual(n64_to_bwav.font_number(Path("ALTTP-ShopTheme_0C_3.zseq")), ("oot", 12))
        self.assertIsNone(n64_to_bwav.font_number(Path("botw-kass.mmrs")))  # not a file: nothing to read
        self.assertIsNone(n64_to_bwav.font_number(Path("nobank.zseq")))


if __name__ == "__main__":
    unittest.main()
