"""easy_fishing: any bass wins the pond's prize and the pond's bass are tuned to bite and tire (PC-built mod)."""

import unittest

from ootrr import settings
from ootrr.fill import generate
from ootrr.modbuild import ModBuilder
from ootrr.patch import build_patch
from ootrr.world import FISHING_FISH_ACTOR, FISHING_FISH_PARAM, FISHING_FLOW, World


class EasyFishingTest(unittest.TestCase):
    def patch(self, values):
        world = World(settings.build(values))
        result = generate(world, 1)
        return build_patch(world, result, "TEST"), result.placements

    def test_patch(self):
        off, placed_off = self.patch({})
        on, placed_on = self.patch({"easy_fishing": True})
        self.assertNotIn(FISHING_FLOW, off["event_ints"])
        self.assertNotIn(FISHING_FISH_ACTOR, off["pack_changes"])
        self.assertEqual(on["event_ints"][FISHING_FLOW],
                         [[218, "Value", 40, 1], [213, "Value", 50, 1], [219, "Value", 60, 1]])
        self.assertIn(FISHING_FISH_PARAM, on["pack_changes"][FISHING_FISH_ACTOR])
        self.assertEqual(placed_off, placed_on)  # outside the logic

    def test_off_by_default(self):
        self.assertIs(settings.defaults()["easy_fishing"], False)

    def test_merge_param(self):
        # hash keys are ints in the game file and strings in a JSON patch
        node = {391818: {"ParamInterest": [{"MouseOpenDist": 0.7, "Other": 1.0}]}}
        report = []
        ModBuilder._merge_param(node, {"391818": {"ParamInterest": [{"MouseOpenDist": 1.5}]}}, "x", report)
        self.assertEqual(node[391818]["ParamInterest"][0], {"MouseOpenDist": 1.5, "Other": 1.0})
        self.assertEqual(len(report), 1)
        with self.assertRaises(KeyError):
            ModBuilder._merge_param(node, {"391818": {"Unknown": 1}}, "x", report)
            ModBuilder._merge_param(node, {"391818": {"ParamInterest": [{"Unknown": 1}]}}, "x", report)


if __name__ == "__main__":
    unittest.main()
