"""The Archipelago logo model (ootrr/ap_model.py) and the BFRES / BNTX helpers it uses.

The RomFS tests run with OOTRR_ROMFS set to the extracted update's romfs folder (no game file in the repository)."""

from __future__ import annotations

import os
import struct
import unittest
from pathlib import Path

try:
    import numpy as np
except ModuleNotFoundError:  # only to recompute the mesh (tools.make_ap_model)
    np = None

from ootrr import ap_model
from ootrr.formats import bntx
from ootrr.formats.nx_res import build_dict, dict_bit


def _lookup(nodes, keys, key: bytes) -> int:
    """Index of `key` in a dictionary built by build_dict, searched as the game does."""
    prev, cur = 0, nodes[0][1]
    while nodes[cur][0] != 0xFFFFFFFF and (nodes[prev][0] == 0xFFFFFFFF or nodes[cur][0] > nodes[prev][0]):
        prev, cur = cur, nodes[cur][2] if dict_bit(key, nodes[cur][0]) else nodes[cur][1]
    return cur if cur and keys[cur - 1] == key else -1


class HelpersTest(unittest.TestCase):
    def test_dict_finds_every_key(self):
        keys = [b"_p0", b"_n0", b"_t0", b"_u0", b"_i0", b"Obj_Archipelago", b"Mt_Obj_Archipelago_Alb", b"Root",
                b"Skl_Root", b"a", b"ab", b"abc"]
        nodes = build_dict(keys)
        self.assertEqual(nodes[0][0], 0xFFFFFFFF)
        for i, key in enumerate(keys):
            self.assertEqual(_lookup(nodes, keys, key), i + 1, key)
        self.assertEqual(_lookup(nodes, keys, b"_x0"), -1)
        with self.assertRaises(ValueError):
            build_dict([b"same", b"same"])

    def test_solid_blocks(self):
        astc = bntx.solid_block(0x3406, (1, 2, 3, 255))
        self.assertEqual(astc[:8], struct.pack("<Q", 0xFFFFFFFFFFFFFDFC))  # void-extent, LDR
        self.assertEqual(struct.unpack_from("<4H", astc, 8), (257, 514, 771, 65535))
        self.assertEqual(bntx.solid_block(0x1D01, (115, 0, 0, 0)), bytes((115, 115)) + bytes(6))
        with self.assertRaises(ValueError):
            bntx.solid_block(0x0B01, (0, 0, 0, 0))

    def test_gob_offsets_cover_the_surface_once(self):
        gobs_x, bh = 3, 2  # 192 bytes wide, blocks of 2 GOBs
        offsets = {bntx.gob_offset(x, y, gobs_x, bh) for y in range(32) for x in range(0, 192, 16)}
        self.assertEqual(len(offsets), 32 * 12)
        self.assertEqual(max(offsets) + 16, 32 * 192)

    def test_logo_mesh(self):
        mesh = ap_model.logo_mesh()  # the stored one
        self.assertLess(mesh.vertex_count, 0x10000)
        indices = struct.unpack(f"<{mesh.index_count}H", mesh.indices)
        self.assertLess(max(indices), mesh.vertex_count)
        self.assertEqual(mesh.index_count % 3, 0)
        self.assertAlmostEqual(mesh.hi[1] - mesh.lo[1], ap_model.HEIGHT, places=4)
        self.assertEqual(mesh.stripes, mesh.stripes[::-1])  # the same colour whichever way U runs
        self.assertEqual(ap_model.LogoMesh.from_bytes(mesh.to_bytes()), mesh)
        # positions: half floats, w = 1
        ws = {mesh.vertices[i * ap_model.STRIDE + 6:i * ap_model.STRIDE + 8] for i in range(mesh.vertex_count)}
        self.assertEqual(ws, {struct.pack("<e", 1.0)})
        # each piece's UVs are in the middle of its own stripe
        us = {struct.unpack_from("<H", mesh.vertices, i * ap_model.STRIDE + 16)[0] for i in range(mesh.vertex_count)}
        self.assertEqual(len({round(u / 65535 * len(mesh.stripes) - 0.5) for u in us}), len(mesh.stripes) // 2)

    @unittest.skipIf(np is None, "numpy not installed")
    def test_stored_mesh_is_up_to_date(self):
        """assets/archipelago/logo_mesh.bin is tools.make_ap_model's mesh: rerun the tool after changing the logo."""
        self.assertEqual(ap_model.compute_mesh(), ap_model.logo_mesh())

ROMFS = os.environ.get("OOTRR_ROMFS")


@unittest.skipUnless(ROMFS, "OOTRR_ROMFS (the extracted update's romfs folder) not set")
class RomfsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from ootrr.formats.zs import ZsCodec
        cls.romfs = Path(ROMFS)
        cls.codec = ZsCodec(cls.romfs)
        cls.model = ap_model.build(cls.romfs, cls.codec)

    def test_dictionaries_match_the_game(self):
        from ootrr.formats.nx_res import NxRes
        for rel in (ap_model.model_path(ap_model.DONOR), "Model/Obj_Heart_Piece.Obj_Heart_Piece.bfres",
                    ap_model.texture_path("Alb", ap_model.DONOR)):
            res = NxRes(self.codec.decompress(self.romfs / f"{rel}.zs"))
            self.assertTrue(res.dicts(), rel)
            self.assertEqual(res.check_dicts(), [], rel)

    def test_model_reads_back(self):
        from ootrr.formats.nx_res import NxRes
        res = NxRes(self.model.files[ap_model.model_path()])
        self.assertEqual(res.check_dicts(), [])
        self.assertTrue(all(res.u64(s) < len(res.data) for s in res.slots()))
        self.assertEqual(res.u32(0x1C), len(res.data))
        names = set(res.string_pool().values())
        self.assertIn(f"{ap_model.ACTOR}.{ap_model.ACTOR}", names)
        self.assertFalse([n for n in names if n.startswith(f"Mt_{ap_model.DONOR}_")])
        logo = ap_model.logo_mesh()
        model = res.u64(0x28)
        vb, shape = res.u64(model + 0x20), res.u64(model + 0x28)
        pool = res.u64(0xB0)
        start = res.u64(pool + 8)
        at, count = res.u32(vb + 0x48), res.u32(vb + 0x50)
        self.assertEqual(bytes(res.data[start + at:start + at + count * ap_model.STRIDE]), logo.vertices)
        for i in range(res.data[shape + 0x5B]):
            mesh = res.u64(shape + 0x18) + 0x38 * i
            offset, prim, fmt, n, first = struct.unpack_from("<5I", res.data, mesh + 0x20)
            self.assertEqual((prim, fmt, n, first), (3, 1, logo.index_count, 0))
            self.assertEqual(bytes(res.data[start + offset:start + offset + 2 * n]), logo.indices)

    def test_textures(self):
        from ootrr.formats.nx_res import NxRes
        for kind in ap_model.TEXTURES:
            res = NxRes(self.model.files[ap_model.texture_path(kind)])
            tex = bntx.layout(res)
            self.assertEqual(tex.name, f"Mt_{ap_model.ACTOR}_{kind}")
            self.assertEqual(res.check_dicts(), [])

    def test_pack(self):
        from ootrr.formats.byml import read_byml
        param = read_byml(self.model.pack[ap_model.actor_param_path()])
        info = param["Components"]["ModelInfoRef"].lstrip("?")
        self.assertEqual(read_byml(self.model.pack[info]),
                         {"FmdbName": ap_model.ACTOR, "ModelProjectName": ap_model.ACTOR})
        self.assertIn(param["Components"]["AnimationRef"].lstrip("?"), self.model.pack)


if __name__ == "__main__":
    unittest.main()
