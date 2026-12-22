import unittest

from ootrr import fill, settings
from ootrr.shops import same_item_prices
from ootrr.world import World


class ShopItemsTest(unittest.TestCase):
    def test_a_shop_does_not_sell_the_same_junk_twice(self):
        world = World(settings.build({"shuffle_shops": "4"}))
        for seed in range(30):
            placements = fill.generate(world, seed).placements
            sold: dict[str, list[str]] = {}
            for loc in world.locations.values():
                if loc.shop and loc.shuffle and not world.is_progression(placements[loc.name]):
                    sold.setdefault(loc.name.rsplit(" Item ", 1)[0], []).append(placements[loc.name])
            self.assertTrue(sold)
            for shop, items in sold.items():
                self.assertEqual(len(items), len(set(items)), f"seed {seed}, {shop}: {items}")


class SameItemPricesTest(unittest.TestCase):
    def test_one_shop_shares_the_lowest_price(self):
        places = [("KF Shop", "Obj_Rupee_Red", 90), ("KF Shop", "Item_Heart", 10), ("KF Shop", "Obj_Rupee_Red", 30),
                  ("Kak Bazaar", "Obj_Rupee_Red", 70)]
        self.assertEqual(same_item_prices(places), [30, 10, 30, 70])


if __name__ == "__main__":
    unittest.main()
