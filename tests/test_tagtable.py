import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ootrr.formats.tagtable import ACTOR_ROW, copy_actor_tags  # noqa: E402


class TagTableTest(unittest.TestCase):
    def test_copy_and_set(self):
        folder, extension = ACTOR_ROW
        table = {"TagList": ["a", "b", "skipDropPreLoad"], "PathList": [folder, "Src", extension],
                 "BitTable": bytes([0b001])}
        copy_actor_tags(table, {"Copy": "Src"}, "skipDropPreLoad", ("Copy", "Pickup"))
        self.assertEqual(table["PathList"][1::3], ["Copy", "Pickup", "Src"])
        # three tags per row, least significant bit first: Copy a + skip, Pickup skip, Src a
        self.assertEqual(int.from_bytes(table["BitTable"], "little"), 0b001_100_101)


if __name__ == "__main__":
    unittest.main()
