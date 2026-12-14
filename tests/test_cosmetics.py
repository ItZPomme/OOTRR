"""Cosmetic colours (ootrr.cosmetics): command line values and block recolouring."""

import struct
import unittest

from ootrr import cosmetics
from ootrr.formats import bntx

try:
    import numpy as np
except ModuleNotFoundError:  # only needed when a colour is set
    np = None


class ParseTest(unittest.TestCase):
    def test_values(self):
        self.assertEqual(cosmetics.parse(["kokiri_tunic=#8030c0", "bomb=A02020"]),
                         {"kokiri_tunic": (128, 48, 192), "bomb": (160, 32, 32)})
        self.assertEqual(cosmetics.parse(None), {})

    def test_bad_values(self):
        for entry in ("hat=#000000", "bomb=red", "bomb=#12345", "bomb"):
            with self.assertRaises(ValueError, msg=entry):
                cosmetics.parse([entry])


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
