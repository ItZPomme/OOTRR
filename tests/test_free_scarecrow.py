"""free_scarecrow: Pierre appears as soon as the ocarina is out in one of his call areas (PC-built mod)."""

import unittest

from ootrr import settings
from ootrr.fill import generate
from ootrr.modbuild import ModBuilder
from ootrr.patch import build_patch
from ootrr.world import World


class FreeScarecrowTest(unittest.TestCase):
    def patch(self, values):
        world = World(settings.build(values))
        result = generate(world, 1)
        return build_patch(world, result, "TEST"), result.placements

    def test_patch(self):
        off, placed_off = self.patch({})
        on, placed_on = self.patch({"free_scarecrow": True})
        self.assertIs(off["free_scarecrow"], False)
        self.assertIs(on["free_scarecrow"], True)
        self.assertEqual(placed_off, placed_on)  # outside the logic

    def test_off_by_default(self):
        self.assertIs(settings.defaults()["free_scarecrow"], False)
        self.assertIs(ModBuilder.free_scarecrow, False)


if __name__ == "__main__":
    unittest.main()
