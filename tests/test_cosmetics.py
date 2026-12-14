"""Cosmetic colours (ootrr.cosmetics): command line values and block recolouring."""

import struct
import unittest

from ootrr import cosmetics
from ootrr.formats import bntx

try:
    import numpy as np
except ModuleNotFoundError:  # only needed when a colour is set
    np = None


@unittest.skipIf(np is None, "numpy not installed")
class RegionTest(unittest.TestCase):
    def test_where_limits_the_recolour(self):
        rgb = np.full((2, 2, 3), (40.0, 160.0, 40.0), np.float32)  # green: the Kokiri Tunic's hue
        where = np.array([[True, False], [False, False]])
        part = cosmetics.PARTS["kokiri_cloth"]
        out, changed = cosmetics.recolour(rgb, [(part, (255, 0, 0), 120.0, where)])
        self.assertEqual(changed.tolist(), where.tolist())
        self.assertGreater(out[0, 0, 0], out[0, 0, 1])
        self.assertEqual(out[1, 1].tolist(), [40.0, 160.0, 40.0])

    def test_fit_resamples(self):
        where = np.zeros((4, 4), bool)
        where[:2, :2] = True
        self.assertEqual(cosmetics.fit(where, 2, 2).tolist(), [[True, False], [False, False]])
        self.assertIsNone(cosmetics.fit(None, 2, 2))


class ParseTest(unittest.TestCase):
    def test_values(self):
        self.assertEqual(cosmetics.parse(["kokiri_cloth=#8030c0", "bomb=A02020"]),
                         {"kokiri_cloth": (128, 48, 192), "bomb": (160, 32, 32)})
        self.assertEqual(cosmetics.parse(None), {})

    def test_bad_values(self):
        for entry in ("hat=#000000", "bomb=red", "bomb=#12345", "bomb"):
            with self.assertRaises(ValueError, msg=entry):
                cosmetics.parse([entry])


class RandomTest(unittest.TestCase):
    def test_random_is_drawn_by_the_seed(self):
        colours = cosmetics.parse(["bow=random", "navi=RANDOM", "bomb=#A02020"])
        self.assertEqual(colours, {"bow": cosmetics.RANDOM, "navi": cosmetics.RANDOM, "bomb": (160, 32, 32)})
        drawn = cosmetics.resolve(colours, 1234)
        self.assertEqual(drawn, cosmetics.resolve(colours, 1234))  # same seed, same colours
        self.assertEqual(drawn["bomb"], (160, 32, 32))
        self.assertNotEqual(drawn["bow"], drawn["navi"])
        self.assertNotEqual(cosmetics.resolve(colours, 1235)["bow"], drawn["bow"])
        # one part's draw does not depend on which other parts are random
        self.assertEqual(cosmetics.resolve({"bow": cosmetics.RANDOM}, 1234)["bow"], drawn["bow"])
        for part in cosmetics.PARTS:
            rgb = cosmetics.random_colour(7, part)
            self.assertTrue(all(0 <= c <= 255 for c in rgb) and max(rgb) >= 140, (part, rgb))


class PlayerColoursTest(unittest.TestCase):
    def test_app_colours_and_overrides(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "longshot_app.json"
            self.assertEqual(cosmetics.app_colours(config), {})
            config.write_text(json.dumps({"colours": {"navi": "#20ff40", "bow": "random", "hat": "#000000"}}),
                              encoding="utf-8")
            chosen = cosmetics.app_colours(config)
            self.assertEqual(chosen, {"navi": "#20FF40", "bow": "random"})
            with mock.patch.object(cosmetics, "app_colours", return_value=chosen):
                first = cosmetics.player_colours("ABC:0", ["navi=#000001"])
                self.assertEqual(first["navi"], (0, 0, 1))  # --color over the app's
                self.assertEqual(first, cosmetics.player_colours("ABC:0", ["navi=#000001"]))
                self.assertNotEqual(first["bow"], cosmetics.player_colours("ABC:1")["bow"])  # each player their own


class SavedColoursTest(unittest.TestCase):
    def test_saved_file_round_trip(self):
        import json
        import tempfile
        from pathlib import Path
        from ootrr.tools import longshot_app
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "set.json"
            path.write_text(json.dumps({"ootrr_colours": 1, "colours": {
                "navi": "#20ff40", "bow": "Random", "hat": "#000000", "bomb": "red"}}), encoding="utf-8")
            self.assertEqual(longshot_app.read_colours(path), {"navi": "#20FF40", "bow": "random"})
            path.write_text(json.dumps({"hat": "#000000"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                longshot_app.read_colours(path)
            path.write_text("[1, 2]", encoding="utf-8")
            with self.assertRaises(ValueError):
                longshot_app.read_colours(path)


class GobTest(unittest.TestCase):
    def test_sector_order(self):
        """Desktop NVIDIA order (checked on the game's textures): row 2 is at byte 32, column 16 at byte 64."""
        offsets = [bntx.gob_offset(x, y, 1, 1) for x, y in ((0, 0), (0, 1), (0, 2), (16, 0), (0, 4), (32, 0))]
        self.assertEqual(offsets, [0, 16, 32, 64, 128, 256])


@unittest.skipIf(np is None, "numpy not installed")
class BlockTest(unittest.TestCase):
    PART = cosmetics.Part("test", "test", (), (50.0, 175.0))  # greens

    def run_block(self, c0, c1, target=(0, 0, 255), always_four=False):
        block = np.frombuffer(struct.pack("<HHI", c0, c1, 0x1B1B1B1B), np.uint8).reshape(1, 8)
        new = cosmetics.recolour_bc1(block, [(self.PART, target, 150.0)], always_four)
        return struct.unpack("<HHI", new.tobytes())

    def test_other_colours_untouched(self):
        self.assertEqual(self.run_block(0xF800, 0x001F), (0xF800, 0x001F, 0x1B1B1B1B))

    def test_order_keeps_the_mode(self):
        green, grey = 0x07E0, 0x8410
        for c0, c1 in ((green, grey), (grey, green)):
            a, b, index = self.run_block(c0, c1)
            self.assertEqual(a > b, c0 > c1)
            # pixel 0 used index 3, pixel 1 index 2, pixel 2 index 1, pixel 3 index 0 (0x1B)
            if c0 > c1 and (a, b) != (c0, c1):
                self.assertIn(index, (0x1B1B1B1B, 0x1B1B1B1B ^ 0x55555555))

    def test_three_colour_mode_keeps_transparent_pixels(self):
        a, b, index = self.run_block(0x0400, 0x07E0)
        self.assertLessEqual(a, b)
        self.assertEqual(index & 3, 3)  # pixel 0 was transparent and stays so



class LinearTest(unittest.TestCase):
    def test_material_colours_are_linear(self):
        self.assertEqual(cosmetics.linear((0, 255, 0)), (0.0, 1.0, 0.0))
        self.assertAlmostEqual(cosmetics.linear((80, 80, 137))[0], 0.0802, places=4)

if __name__ == "__main__":
    unittest.main()
