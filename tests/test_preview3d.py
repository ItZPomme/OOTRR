"""3D preview of the Colours tab (ootrr.preview3d): rasteriser, BC1 decoding, picture helpers; with OOTRR_ROMFS
set (the extracted update's romfs folder), Link's two models drawn with colours."""

import os
import unittest
from pathlib import Path

try:
    import numpy as np
except ModuleNotFoundError:  # only needed by the preview and the colours
    np = None

from ootrr import preview3d

ROMFS = os.environ.get("OOTRR_ROMFS")


@unittest.skipIf(np is None, "numpy not installed")
class RasteriseTest(unittest.TestCase):
    def square(self, colour):
        positions = np.array([[-1, 0, 0], [1, 0, 0], [1, 2, 0], [-1, 2, 0]], np.float32)
        uvs = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32)
        tris = np.array([[0, 1, 2], [0, 2, 3]])
        texture = np.full((4, 4, 4), 255, np.float32)
        texture[..., :3] = colour
        return preview3d.Draw(positions, None, uvs, tris, "t"), texture

    def test_front_square_fills_the_middle(self):
        draw, texture = self.square((200, 40, 40))
        image = preview3d.rasterise([draw], {"t": texture}, 0, 40, 40, 1)
        self.assertEqual(image.shape, (40, 40, 4))
        self.assertEqual(image[20, 20, 3], 255)
        self.assertGreater(image[20, 20, 0], image[20, 20, 1])
        self.assertEqual(image[0, 0, 3], 0)

    def test_nearer_draw_wins(self):
        back, red = self.square((200, 40, 40))
        front, blue = self.square((40, 40, 200))
        front = preview3d.Draw(front.positions * [0.5, 1, 1] + [0, 0, 1], None, front.uvs, front.triangles, "f")
        back = preview3d.Draw(back.positions - [0, 0, 1], None, back.uvs, back.triangles, "t")
        image = preview3d.rasterise([front, back], {"t": red, "f": blue}, 0, 40, 40, 1)
        middle = image[20, 20]
        self.assertGreater(middle[2], middle[0])

    def test_cut_out_pixels_are_skipped(self):
        draw, texture = self.square((200, 40, 40))
        texture[..., 3] = 0
        image = preview3d.rasterise([draw], {"t": texture}, 0, 40, 40, 1)
        self.assertEqual(image[..., 3].max(), 0)

    def test_shrink_and_ppm(self):
        image = np.zeros((4, 4, 4), np.uint8)
        image[:2, :2] = (100, 50, 0, 255)
        small = preview3d.shrink(image, 2)
        self.assertEqual(small.shape, (2, 2, 4))
        self.assertEqual(tuple(small[0, 0]), (100, 50, 0, 255))
        self.assertEqual(small[1, 1, 3], 0)
        data = preview3d.ppm(small, (10, 20, 30))
        self.assertTrue(data.startswith(b"P6 2 2 255 "))
        self.assertEqual(data[-3:], bytes((10, 20, 30)))

    def test_bc1_block(self):
        # c0 = pure red (0xF800) > c1 = black: 4-colour block; every texel index 0 except the last (1)
        block = np.frombuffer(bytes((0x00, 0xF8, 0, 0, 0, 0, 0, 0x40)), np.uint8)[None]
        px = preview3d._decode_bc1(block)
        self.assertEqual(px.shape, (1, 16, 4))
        self.assertEqual(tuple(px[0, 0]), (255, 0, 0, 255))
        self.assertEqual(tuple(px[0, 15]), (0, 0, 0, 255))


@unittest.skipUnless(ROMFS, "OOTRR_ROMFS (the extracted update's romfs folder) not set")
@unittest.skipIf(np is None, "numpy not installed")
class GameModelTest(unittest.TestCase):
    def test_link_drawn_with_the_cloth_colour(self):
        from ootrr.formats.zs import ZsCodec
        romfs = Path(ROMFS)
        preview = preview3d.Preview(romfs, ZsCodec(romfs))
        for age in ("adult", "child"):
            with self.subTest(age=age):
                image = preview.render(age, {"kokiri_cloth": (255, 0, 0)}, 0, 120, 160)
                solid = image[image[..., 3] == 255].astype(int)
                self.assertGreater(len(solid), 2000)
                red = (solid[:, 0] > 2 * solid[:, 1] + 20) & (solid[:, 0] > 2 * solid[:, 2] + 20)
                self.assertGreater(red.sum(), 200)

    def test_textures_listed(self):
        from ootrr.formats.zs import ZsCodec
        romfs = Path(ROMFS)
        codec = ZsCodec(romfs)
        used = {d.texture for age in preview3d.MODELS for d in preview3d.load(romfs, age, codec)}
        present = {t for t in used if (romfs / "Tex" / f"{t}.bntx.zs").is_file()}
        self.assertLessEqual(present - set(preview3d.PLAIN), set(preview3d.TEXTURES))


if __name__ == "__main__":
    unittest.main()
