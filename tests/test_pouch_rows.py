"""Actors that get a PouchActorInfo row must sort after the vanilla ones: the game reads per-item state by row
position, and rows ahead of the bow showed an Ice Arrow with it (GAME_KNOWLEDGE "Rows added to PouchActorInfo")."""

import unittest

from ootrr import keys, multiworld, patch, shop_levels, shops

LAST_VANILLA_ROW = "Weapon_Sword_Master"


class PouchRowNames(unittest.TestCase):
    def test_added_rows_sort_last(self):
        names = [patch.PICKUP_PREFIX + "000", shops.PC_TOKEN_PREFIX + "00", shop_levels.ARTICLE.format(0, 0),
                 multiworld.remote_actor(0), multiworld.remote_pickup_actor(0),
                 keys.key_actor(keys.SMALL, "ForestTemple")]
        for name in names:
            with self.subTest(name=name):
                self.assertGreater(name, LAST_VANILLA_ROW)


if __name__ == "__main__":
    unittest.main()
