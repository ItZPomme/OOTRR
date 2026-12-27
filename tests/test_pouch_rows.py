import tempfile
import unittest
from pathlib import Path

from ootrr.formats.byml import read_byml, write_byml
from ootrr.modbuild import ModBuilder

FILE = "PouchActorInfo.Product.111.rstbl.byml.zs"


class _Codec:
    def decompress(self, path):
        return Path(path).read_bytes()

    def compress(self, name, data):
        return data


class _Restbl:
    def resize_like(self, *args):
        pass


class AddedPouchRowTest(unittest.TestCase):
    def test_a_copied_row_takes_no_button_slot(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "RSDB").mkdir()
            rows = [{"__RowId": "Item_Hammer", "AssignableItem": "Hammer", "PouchTabCategory": "Item"}]
            (Path(tmp) / "RSDB" / FILE).write_bytes(write_byml(rows, 7))
            builder = object.__new__(ModBuilder)
            builder.romfs, builder.codec, builder.restbl = Path(tmp), _Codec(), _Restbl()
            builder._write_rsdb({"PouchActorInfo": {"ZZ_Pickup": {"__new": True, "__copy_from": "Item_Hammer"}}},
                                Path(tmp) / "out")
            new = {r["__RowId"]: r for r in read_byml((Path(tmp) / "out" / "RSDB" / FILE).read_bytes())}
        self.assertEqual(new["Item_Hammer"]["AssignableItem"], "Hammer")
        self.assertNotIn("AssignableItem", new["ZZ_Pickup"])
        self.assertEqual(new["ZZ_Pickup"]["PouchTabCategory"], "Item")


if __name__ == "__main__":
    unittest.main()
