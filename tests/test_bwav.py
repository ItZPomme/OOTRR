"""bwav / dspadpcm: the encoder of the custom songs."""

import unittest

import numpy as np

from ootrr.formats import bwav, dspadpcm


def tone(seconds: float = 1.0) -> np.ndarray:
    t = np.arange(int(48000 * seconds)) / 48000
    left = 0.5 * np.sin(2 * np.pi * 440 * t) + 0.2 * np.sin(2 * np.pi * 1320 * t)
    right = 0.4 * np.sin(2 * np.pi * 330 * t)
    return (np.stack([left, right], 1) * 32767).astype(np.int16)


def snr(a, b) -> float:
    err = a.astype(float) - b
    return 10 * np.log10((a.astype(float) ** 2).mean() / (err ** 2).mean())


class BwavTest(unittest.TestCase):
    def test_round_trip_is_close(self):
        pcm = tone()
        rate, back = bwav.decode(bwav.build(pcm))
        self.assertEqual((rate, back.shape), (48000, pcm.shape))
        self.assertGreater(snr(pcm, back), 40)

    def test_layout_follows_the_game_files(self):
        data = bwav.build(tone(0.5))
        info = bwav.parse(data)
        self.assertEqual(data[:4], b"BWAV")
        self.assertEqual(len(info.channels), 2)
        self.assertEqual(info.header_size, 168)
        self.assertEqual(info.channels[0].offset, 192)  # the frames start on a multiple of 64
        self.assertEqual(info.channels[1].offset % 64, 0)
        self.assertEqual((info.loop_start, info.loop_end), (0, bwav.WHOLE))
        self.assertEqual(len(data), info.channels[1].offset + -(-info.samples // 14) * 8)

    def test_loop_points_keep_the_decoder_state(self):
        pcm = tone()
        data = bwav.build(pcm, 48000, 14 * 1000 + 5, 40000)  # start rounded down to a frame
        info = bwav.parse(data)
        self.assertEqual((info.loop_start, info.loop_end), (14000, 40000))
        _, back = bwav.decode(data)
        # a decoder restarting the loop from the saved state gets the same samples as the stream had there
        channel = info.channels[0]
        head, h1, h2 = channel.loop_state
        self.assertEqual((h1, h2), (int(back[13999, 0]), int(back[13998, 0])))
        self.assertEqual(head, data[channel.offset + 8 * 1000])

    def test_bad_input(self):
        with self.assertRaises(bwav.BwavError):
            bwav.parse(b"RIFF")
        with self.assertRaises(bwav.BwavError):
            bwav.build(tone(0.1), 48000, 100, 10)
        silent = np.zeros((1000, 2), dtype=np.int16)
        _, back = bwav.decode(bwav.build(silent))
        self.assertFalse(back.any())

    def test_loud_noise_does_not_clip_the_scale(self):
        noise = (np.random.default_rng(1).uniform(-1, 1, (4800, 2)) * 32000).astype(np.int16)
        _, back = bwav.decode(bwav.build(noise))
        self.assertGreater(snr(noise, back), 15)


if __name__ == "__main__":
    unittest.main()


class AudioReadTest(unittest.TestCase):
    def test_mp3_is_read_as_48k_stereo(self):
        try:
            import av
        except ImportError:
            self.skipTest("PyAV is not installed")
        import tempfile
        from pathlib import Path
        from ootrr import audio
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "tone.mp3"
            out = av.open(str(path), "w")
            stream = out.add_stream("mp3", rate=44100)
            x = (np.sin(np.arange(44100) * 2 * np.pi * 440 / 44100) * 8000).astype("<i2")
            frame = av.AudioFrame.from_ndarray(np.stack([x, x]).T.reshape(1, -1), format="s16", layout="stereo")
            frame.sample_rate = 44100
            for packet in stream.encode(frame) + stream.encode(None):
                out.mux(packet)
            out.close()
            data = audio.load(path)
        self.assertEqual(data.shape[1], 2)
        self.assertAlmostEqual(len(data) / 48000, 1.0, delta=0.1)
        self.assertGreater(int(abs(data).max()), 4000)
