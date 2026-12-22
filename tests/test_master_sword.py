"""Settings shuffle_master_sword and swordless_adult."""

import unittest

from ootrr import settings as settings_mod
from ootrr.fill import generate
from ootrr.patch import build_patch
from ootrr.search import State
from ootrr.world import MASTER_SWORD, World

ADULT_START = {"starting_age": "adult", "open_door_of_time": True, "spawn_point": 17}


def make_world(**values):
    return World(settings_mod.build(values))


class MasterSwordTest(unittest.TestCase):
    def test_off_leaves_the_game_alone(self):
        world = make_world()
        self.assertNotIn(MASTER_SWORD, [item for item, _ in world.pool()])
        self.assertIsNone(build_patch(world, generate(world, 1), "test")["master_sword"])

    def test_placed_in_one_chest(self):
        for extra, mode in (({}, "required"), ({"swordless_adult": True}, "swordless")):
            for seed in range(5):
                world = make_world(shuffle_master_sword=True, open_door_of_time=True, open_forest="open", **extra)
                result = generate(world, seed)
                spots = [n for n, item in result.placements.items() if item == MASTER_SWORD]
                self.assertEqual(len(spots), 1)
                self.assertTrue(world.locations[spots[0]].is_chest)
                self.assertEqual(build_patch(world, result, "test")["master_sword"], mode)

    def test_adult_needs_the_sword_unless_swordless(self):
        for extra, without in (({}, False), ({"swordless_adult": True}, True)):
            world = make_world(shuffle_master_sword=True, open_door_of_time=True, open_forest="open", **extra)
            everything = [item for item, _ in world.pool() if item != MASTER_SWORD]
            state = State(world, everything).sweep({})
            self.assertEqual("Time_Travel" in state.events, without)
            self.assertFalse(state.beaten())  # Ganon always needs it

    def test_adult_start(self):
        kept = make_world(shuffle_master_sword=True, **ADULT_START)
        self.assertIn(MASTER_SWORD, kept.start_items())
        self.assertNotIn(MASTER_SWORD, [item for item, _ in kept.pool()])
        bare = make_world(shuffle_master_sword=True, swordless_adult=True, **ADULT_START)
        self.assertNotIn(MASTER_SWORD, bare.start_items())
        self.assertNotIn("PlayerStatus.EquipWeapon", bare.start_flags())
        self.assertIn(MASTER_SWORD, [item for item, _ in bare.pool()])

    def test_swordless_alone_does_nothing(self):
        world = make_world(swordless_adult=True)
        self.assertFalse(world.swordless_adult())
        self.assertNotIn(MASTER_SWORD, [item for item, _ in world.pool()])


if __name__ == "__main__":
    unittest.main()
