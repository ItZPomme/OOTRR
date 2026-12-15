import unittest

from ootrr.patch import chest_changes
from ootrr import settings as settings_mod
from ootrr.world import World

NAME = "Market Treasure Chest Game"
HASH = 16881481538337649070


def entry(item):
    return {"location": NAME, "hashes": [HASH], "vanilla": "Obj_Heart_Piece", "item": item, "event": "keep",
            "fixed_actor": True}


class TreasureChestGameTests(unittest.TestCase):
    def test_shuffled_without_conditional_items(self):
        world = World(settings_mod.build({}))
        loc = world.locations[NAME]
        self.assertTrue(loc.shuffle and loc.is_chest)
        for item in ("Item_Hookshot", "Item_BombBag_Small", "Item_BombBundle_Small", "Ice_Trap"):
            self.assertFalse(world.can_place(item, loc), item)
        self.assertTrue(world.can_place("Item_Boomerang", loc))

    def test_chest_keeps_the_minigame_event(self):
        change = chest_changes({"chests": [entry("Item_Boomerang")]})[HASH]
        self.assertEqual(change, {"Drop__DropActor": "Item_Boomerang", "DropViewActor": None})
        self.assertEqual(chest_changes({"chests": [entry("Obj_Heart_Piece")]}), {})


if __name__ == "__main__":
    unittest.main()
