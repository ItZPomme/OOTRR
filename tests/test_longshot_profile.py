"""Longshot 4 layout (ootrr.longshot_profile): profile, RomFS index read from the .nup, mod switched on."""

from __future__ import annotations

import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ootrr import entrances, settings
from ootrr import longshot_profile as lp
from ootrr.world import World
from ootrr.tools.longshot_support import (launch_command, longshot_binary, longshot_folder, longshot_romfs,
                                         valid_romfs)

NUP_HASH = bytes(range(32))


def _write_game(build_data: Path, nup: Path, files: dict[str, bytes], packed: tuple[str, ...] = ()) -> None:
    """A .nup holding `files` (those in `packed` as zstd frames) and its longshot_romfs.idx, in the format Longshot 4.0
    writes (host/romfs_index.c)."""
    import zstandard
    blob = bytearray(b"NUP\x01" + bytes(0x14) + NUP_HASH)
    blob += bytes(0x80 - len(blob))
    entries, names = [], bytearray()
    for name, data in sorted(files.items()):
        stored = zstandard.ZstdCompressor().compress(data) if name in packed else data
        entries.append((len(blob), len(data), len(stored), len(names), len(name.encode()), int(name in packed)))
        names += name.encode()
        blob += stored
    nup.write_bytes(bytes(blob))
    path = str(nup).encode()
    head = struct.pack("<4sIIIQ", b"LSRI", 1, len(files), 0, len(blob)) + NUP_HASH
    head += struct.pack("<II", len(path), len(names)) + path + bytes((8 - len(path) % 8) % 8)
    body = b"".join(struct.pack("<QQQIHBB", off, size, stored, noff, nlen, zstd, 0)
                    for off, size, stored, noff, nlen, zstd in entries)
    build_data.mkdir(parents=True, exist_ok=True)
    (build_data / lp.INDEX_NAME).write_bytes(head + body + bytes(names))


class LongshotProfileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.data = root / "Longshot" / "data"
        self.profile = self.data / "profiles" / "default"
        (self.profile / "mods").mkdir(parents=True)
        version = self.data / "versions" / "abc123"
        (version / "Longshot.exe").parent.mkdir(parents=True)
        (version / "Longshot.exe").write_bytes(b"")
        (version / "version.json").write_text(json.dumps({"version": "v4.0.0"}), encoding="utf-8")
        self.files = {"GameData/GameDataList.Product.110.byml.zs": b"gamedata",
                      "Pack/Actor/Npc.pack.zs": b"pack",
                      "Tex/Big_Alb.bntx.zs": b"texture",
                      "Tex/Rock_Pot_A_Alb.bntx.zs": b"pot texture",
                      "Model/Item_ClaimCheck.Item_ClaimCheck.bfres.zs": b"claim check",
                      "Event/Movie/Intro.mp4": b"movie"}
        self.nup = root / "game.nup"
        self.files["Pack/Actor/Packed.pack.zs"] = b"packed " * 100
        _write_game(version / "builds" / "default" / "data", self.nup, self.files,
                    packed=("Pack/Actor/Packed.pack.zs", "Tex/Big_Alb.bntx.zs"))
        self.profile_json = {"color": "#7F9D53", "game": str(self.nup), "mods": [
            {"id": "local/OoTRR-essai", "on": True, "path": "mods/OoTRR-essai"},
            {"id": "someone/other", "on": True, "hash": "sha256:00"}], "mods_recorded": 1, "version": "abc123"}
        (self.profile / "profile.json").write_text(json.dumps(self.profile_json), encoding="utf-8")
        self.cache = mock.patch.object(lp, "cache_root", return_value=root / "cache")
        self.cache.start()

    def tearDown(self):
        self.cache.stop()
        self.tmp.cleanup()

    def test_layout(self):
        self.assertTrue(lp.is_profile(self.profile))
        self.assertEqual(longshot_binary(self.profile).name, "Longshot.exe")
        self.assertEqual(lp.profile_version_name(self.profile), "v4.0.0")
        command, cwd = launch_command(self.profile)
        self.assertEqual(command[1:], ["play", "--profile", str(self.profile)])
        self.assertEqual(longshot_romfs(self.profile), self.profile)
        self.assertTrue(valid_romfs(self.profile))

    def test_picked_folder_is_the_profile(self):
        version = self.data / "versions" / "abc123"
        for picked in (self.data.parent, self.data, self.data / "versions", version, version / "builds" / "default",
                       self.profile, self.profile / "mods"):
            self.assertEqual(longshot_folder(picked), self.profile, picked)
        self.assertIsNone(longshot_folder(Path(self.tmp.name) / "elsewhere"))

    def test_romfs_from_nup(self):
        self.assertIsNone(lp.cached_romfs(self.profile))
        romfs = lp.resolve_romfs(self.profile, log=lambda _: None)
        self.assertEqual((romfs / "GameData" / "GameDataList.Product.110.byml.zs").read_bytes(), b"gamedata")
        self.assertEqual((romfs / "Pack" / "Actor" / "Npc.pack.zs").read_bytes(), b"pack")
        self.assertEqual((romfs / "Pack" / "Actor" / "Packed.pack.zs").read_bytes(), b"packed " * 100)  # zstd in the .nup
        self.assertTrue((romfs / "Tex" / "Rock_Pot_A_Alb.bntx.zs").is_file())  # the pot tint reads it
        self.assertTrue((romfs / "Model" / "Item_ClaimCheck.Item_ClaimCheck.bfres.zs").is_file())  # ap_model's donor
        self.assertFalse((romfs / "Tex" / "Big_Alb.bntx.zs").exists())
        self.assertFalse((romfs / "Event" / "Movie").exists())
        self.assertEqual(lp.cached_romfs(self.profile), romfs)
        self.assertEqual(lp.resolve_romfs(self.profile, log=self.fail), romfs)  # once only
        plain = Path(self.tmp.name) / "romfs"
        self.assertEqual(lp.resolve_romfs(plain), plain)

    def test_older_cache_gets_the_new_files(self):
        """A cache made before a file was kept gets it added, without reading the .nup again."""
        romfs = lp.resolve_romfs(self.profile, log=lambda _: None)
        donor = romfs / "Model" / "Item_ClaimCheck.Item_ClaimCheck.bfres.zs"
        donor.unlink()
        self.assertEqual(lp.resolve_romfs(self.profile, log=self.fail), romfs)
        self.assertEqual(donor.read_bytes(), b"claim check")

    def test_archipelago_mod_switched_on(self):
        """Archipelago's client: its own mod on, the other OoTRR mods (the app's, test mods) off, others untouched."""
        from ootrr import ap_play
        said = []
        ap_play.activate(self.profile, said.append)
        mods = {m["id"]: m.get("on") for m in json.loads((self.profile / "profile.json").read_text(encoding="utf-8"))["mods"]}
        self.assertEqual(mods, {"local/OoTRR-essai": False, "someone/other": True, f"local/{ap_play.MOD_NAME}": True})
        self.assertIn("on", said[0])

    def test_other_game_file(self):
        self.nup.write_bytes(b"NUP\x01" + bytes(0x200))
        with self.assertRaises(ValueError):
            lp.resolve_romfs(self.profile, log=lambda _: None)

    @unittest.skipUnless(os.name == "nt", "the pipe name is Windows only")
    def test_enable_control(self):
        path = self.profile / lp.CONTROL_ENV
        self.assertTrue(lp.enable_control(self.profile))
        self.assertEqual(path.read_text(encoding="utf-8"), "HOS_CONTROL=1\n")
        path.write_text("OTHER=x\nHOS_CONTROL=abc\nHOS_CONTROL_MEM=ro\n", encoding="utf-8")
        self.assertTrue(lp.enable_control(self.profile))  # solo: the memory access is the player's choice
        self.assertEqual(path.read_text(encoding="utf-8"), "OTHER=x\nHOS_CONTROL=1\nHOS_CONTROL_MEM=ro\n")
        self.assertTrue(lp.enable_control(self.profile, memory=True))
        self.assertEqual(path.read_text(encoding="utf-8"), "OTHER=x\nHOS_CONTROL=1\nHOS_CONTROL_MEM=rw\n")

    def test_enable_mod(self):
        self.assertTrue(lp.enable_mod(self.profile, "OoTRR"))
        data = json.loads((self.profile / "profile.json").read_text(encoding="utf-8"))
        mods = {m["id"]: m for m in data["mods"]}
        self.assertEqual(mods["local/OoTRR"], {"id": "local/OoTRR", "on": True, "path": "mods/OoTRR"})
        self.assertFalse(mods["local/OoTRR-essai"]["on"])  # one OoTRR mod at a time
        self.assertTrue(mods["someone/other"]["on"])
        self.assertEqual(data["color"], "#7F9D53")
        self.assertEqual(data["mods_recorded"], 1)
        mods["local/OoTRR"]["on"] = False
        (self.profile / "profile.json").write_text(json.dumps(data), encoding="utf-8")
        lp.enable_mod(self.profile, "OoTRR")
        data = json.loads((self.profile / "profile.json").read_text(encoding="utf-8"))
        self.assertEqual([m["id"] for m in data["mods"]].count("local/OoTRR"), 1)
        self.assertTrue(next(m for m in data["mods"] if m["id"] == "local/OoTRR")["on"])


class CollisionAssetsTest(unittest.TestCase):
    def test_changed_static_compounds_are_kept(self):
        """Every static compound a mod build rewrites must be copied out of the .nup."""
        extra = lp.extra_assets()
        cells = list(World(settings.build({})).collision_removals())
        cells += [c for e in entrances.dungeons().values() for c in e.get("adult_collision", {})]
        for cell in cells:
            self.assertTrue(lp.keep_file(cell + ".zs", extra), cell)

if __name__ == "__main__":
    unittest.main()
