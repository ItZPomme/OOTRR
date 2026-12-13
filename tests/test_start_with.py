"""Setting start_with: items Link has from the new game, taken out of the pool."""

import unittest
from collections import Counter

from ootrr import settings
from ootrr.fill import check, generate, prefill
from ootrr.patch import build_patch
from ootrr.world import DataError, World


def world_with(items: str, **more) -> World:
    return World(settings.build({"start_with": items, **more}))


class StartWithTest(unittest.TestCase):
    def test_items_are_given_and_leave_the_pool(self):
        world = world_with("Item_Hammer,Item_Bottle,Item_Bottle")
        for seed in (1, 2, 3):
            result = generate(world, seed)
            placed = Counter(result.placements.values())
            self.assertEqual(placed["Item_Hammer"], 0)
            self.assertEqual(placed["Item_Bottle"], 1)
            self.assertTrue(check(world, result.placements)[0])
            start = Counter(build_patch(world, result, "TEST")["start_items"])
            self.assertEqual((start["Item_Hammer"], start["Item_Bottle"]), (1, 2))

    def test_an_upgrade_comes_with_the_steps_below(self):
        world = world_with("Item_Longshot")
        self.assertEqual(world.starting_with, ["Item_Hookshot", "Item_Longshot"])
        result = generate(world, 5)
        self.assertFalse({"Item_Hookshot", "Item_Longshot"} & set(result.placements.values()))
        start = build_patch(world, result, "TEST")["start_items"]
        self.assertEqual([i for i in start if "shot" in i], ["Item_Hookshot", "Item_Longshot"])

    def test_multiworld_prefill_takes_them_out_of_the_pool(self):
        import random
        _, _, pool = prefill(world_with("Item_Hammer"), random.Random(1))
        self.assertNotIn("Item_Hammer", pool)

    def test_unknown_item_is_refused(self):
        with self.assertRaises(DataError):
            world_with("Item_Nothing")


if __name__ == "__main__":
    unittest.main()
