"""ignore_b_on_choices: B does nothing on the game's choice boxes (PC-built mod)."""

import unittest

from ootrr import settings
from ootrr.fill import generate
from ootrr.modbuild import ModBuilder
from ootrr.patch import build_patch
from ootrr.world import World


class ChoiceCancelTest(unittest.TestCase):
    def patch(self, values):
        world = World(settings.build(values))
        result = generate(world, 1)
        return build_patch(world, result, "TEST"), result.placements

    def test_patch(self):
        off, placed_off = self.patch({})
        on, placed_on = self.patch({"ignore_b_on_choices": True})
        self.assertIs(off["ignore_b_on_choices"], False)
        self.assertIs(on["ignore_b_on_choices"], True)
        self.assertEqual(placed_off, placed_on)  # outside the logic

    def test_off_by_default(self):
        self.assertIs(settings.defaults()["ignore_b_on_choices"], False)
        self.assertIs(ModBuilder.ignore_b_on_choices, False)


if __name__ == "__main__":
    unittest.main()
