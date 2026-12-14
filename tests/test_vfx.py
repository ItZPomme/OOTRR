"""Effect colours (ootrr.formats.vfx): a small file built like the game's."""

import struct
import unittest

from ootrr.formats import vfx


def effect_file() -> bytearray:
    """One effect set with a two-key gradient, a constant colour and a size vector."""
    data = bytearray(0x1400)
    data[:4] = b"BFFH"
    pool, emitters = 0x1300, 0x1100
    struct.pack_into("<Q", data, 0x1018, pool)
    data[pool + 1:pool + 6] = b"Spin\0"
    struct.pack_into("<QQQ", data, 0x1040, pool + 1, emitters, 8 << 32 | 1)
    keys = emitters + 60
    struct.pack_into("<I8xQII", data, emitters, vfx.CURVES[0], keys, 2, 16)
    data[emitters + 4:emitters + 12] = sorted(vfx.COLOUR_CURVES)[0]
    struct.pack_into("<6f", data, emitters + 28, 1.0, 2.0, 8.0, 1.0, 1.0, 1.0)  # highest, lowest
    struct.pack_into("<8f", data, keys, 1.0, 2.0, 8.0, 0.0, 1.0, 1.0, 1.0, 1.0)
    for at, ident in ((emitters + 0x80, sorted(vfx.COLOUR_FIELDS)[0]), (emitters + 0xC0, bytes(8))):
        data[at - 12:at - 4] = ident
        struct.pack_into("<I3f", data, at, vfx.VEC3, 0.5, 1.0, 0.5)
    return data


class VfxTest(unittest.TestCase):
    def test_sets_and_colours(self):
        data = effect_file()
        self.assertEqual(vfx.ranges(data), {"Spin": (0x1100, 0x1300)})
        self.assertEqual(vfx.colour_offsets(data, 0x1100, 0x1300), [0x113C, 0x114C, 0x1184])

    def test_last_set_stops_before_the_shaders(self):
        data = effect_file()
        data[0x1200:0x1204] = b"BNSH"
        self.assertEqual(vfx.ranges(data), {"Spin": (0x1100, 0x1200)})

    def test_recolour_keeps_brightness_white_and_sizes(self):
        data = effect_file()
        self.assertEqual(vfx.recolour(data, ("Sp*",), (1.0, 0.0, 0.0)), 2)
        self.assertEqual(struct.unpack_from("<4f", data, 0x113C), (8.0, 0.0, 0.0, 0.0))  # brightness and time kept
        self.assertEqual(struct.unpack_from("<3f", data, 0x114C), (1.0, 1.0, 1.0))  # white core
        self.assertEqual(struct.unpack_from("<6f", data, 0x111C), (8.0, 1.0, 1.0, 1.0, 0.0, 0.0))  # bounds follow
        self.assertEqual(struct.unpack_from("<3f", data, 0x1184), (1.0, 0.0, 0.0))
        self.assertEqual(struct.unpack_from("<3f", data, 0x11C4), (0.5, 1.0, 0.5))  # not a colour field

    def test_other_names_untouched(self):
        data = effect_file()
        self.assertEqual(vfx.recolour(data, ("Navi*",), (1.0, 0.0, 0.0)), 0)
        self.assertEqual(data, effect_file())


class ShaderTest(unittest.TestCase):
    """A gradient (2, 6, 10) -> (0, 0.5, 1) compiled as in the game: a MOV loads a slope or a value into a register,
    an FFMA multiplies the time by a register (byte 8) and adds its constant, an FSETP compares the time."""

    @staticmethod
    def shader(code):
        out = bytearray(b"BNSH" + bytes(0x1C))
        struct.pack_into("<I", out, 0x1C, 0x20 + 16 * len(code))
        for op, dest, factor, value in code:
            out += struct.pack("<HBxfB7x", op, dest, value, factor)
        return out

    def test_constants_follow_the_keys(self):
        old = [(2.0, 6.0, 10.0, 0.0), (0.0, 0.5, 1.0, 1.0)]
        new = [(10.0, 0.0, 0.0, 0.0), (1.0, 0.0, 0.0, 1.0)]
        code = [(0x802, 2, 0, 9.0),  # blue slope (1 - 10)
                (0x423, 3, 2, 10.0),  # blue key
                (0x802, 5, 0, 6.0),  # green key, a value: nothing multiplies by R5
                (0x802, 6, 0, 5.5),  # green slope (0.5 - 6)
                (0x423, 7, 6, 6.0),
                (0x80B, 0, 0, 1.0),  # a time: untouched
                (0x802, 8, 0, 7.25)]  # not a value of the gradient
        data = bytearray(self.shader(code))
        self.assertEqual(vfx.patch_shaders(data, [(old, new)]), 5)
        got = [abs(round(struct.unpack_from("<f", data, 0x24 + 16 * i)[0], 4)) for i in range(len(code))]
        self.assertEqual(got, [0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 7.25])

    def test_same_number_as_value_and_slope(self):
        """Red 1.5 -> 0: 1.5 is both the first key and the slope; the new red is 10 -> 1."""
        old = [(1.5, 6.0, 10.0, 0.0), (0.0, 0.5, 1.0, 1.0)]
        new = [(10.0, 0.2, 0.2, 0.0), (1.0, 0.02, 0.02, 1.0)]
        code = [(0x802, 5, 0, 1.5), (0x802, 1, 0, 5.5), (0x802, 3, 0, 9.0), (0x423, 22, 5, 1.5),
                (0x423, 23, 1, 6.0), (0x423, 28, 3, 10.0)]
        data = bytearray(self.shader(code))
        vfx.patch_shaders(data, [(old, new)])
        got = [round(struct.unpack_from("<f", data, 0x24 + 16 * i)[0], 4) for i in range(len(code))]
        self.assertEqual(got, [9.0, 0.18, 0.18, 10.0, 0.2, 0.2])

if __name__ == "__main__":
    unittest.main()
