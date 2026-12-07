import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ootrr import settings as settings_mod  # noqa: E402
from ootrr.world import DATA_DIR, World  # noqa: E402


class DropBudgetTest(unittest.TestCase):
    """data/drop_budget.json (tools.drop_budget): no map holds more drops than the game handles."""

    def setUp(self):
        self.data = json.loads((Path(DATA_DIR) / "drop_budget.json").read_text(encoding="utf-8"))

    def test_maps_fit(self):
        for key, m in self.data["maps"].items():
            self.assertLessEqual(m["fixed"] + m["locations"] - m["excluded"], self.data["budget"], key)
            self.assertEqual(m["excluded"], sum(1 for k in self.data["excluded"].values() if k == key), key)

    def test_excluded_breakables_are_left_out(self):
        excluded = set(self.data["excluded"])
        self.assertIn("Market", " ".join(self.data["excluded"].values()))
        world = World(settings_mod.build({"shuffle_pots": "all", "shuffle_crates": "all", "shuffle_grass": "all",
                                          "shuffle_rocks": "all"}))
        self.assertFalse(excluded & set(world.locations))
        self.assertTrue(any(l.pot for l in world.locations.values()))


if __name__ == "__main__":
    unittest.main()
