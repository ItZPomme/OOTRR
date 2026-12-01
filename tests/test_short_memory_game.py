"""short_memory_game: the first phase of the Lost Woods ocarina memory game pays the final reward (PC-built mod)."""

import unittest

from ootrr import settings
from ootrr.fill import generate
from ootrr.formats.evfl import redirect_event
from ootrr.modbuild import ModBuilder
from ootrr.patch import build_patch
from ootrr.world import World


class ShortMemoryGameTest(unittest.TestCase):
    def patch(self, values):
        world = World(settings.build(values))
        result = generate(world, 1)
        return build_patch(world, result, "TEST"), result.placements

    def test_patch(self):
        off, placed_off = self.patch({})
        on, placed_on = self.patch({"short_memory_game": True})
        self.assertIs(off["short_memory_game"], False)
        self.assertIs(on["short_memory_game"], True)
        self.assertEqual(placed_off, placed_on)  # outside the logic

    def test_off_by_default(self):
        self.assertIs(settings.defaults()["short_memory_game"], False)
        self.assertIs(ModBuilder.short_memory_game, False)

    def test_redirect_rejects_unknown_events(self):
        with self.assertRaises(Exception):
            redirect_event(b"", 1, 2)


if __name__ == "__main__":
    unittest.main()
