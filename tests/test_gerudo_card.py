"""Setting gerudo_card: random = the card is in the item pool, vanilla = the Gerudo gives it (fixed location)."""

import unittest

from ootrr import settings
from ootrr.fill import check, generate
from ootrr.world import GERUDO_CARD_LOCATION, GERUDO_GATE_GUARD, GERUDO_WASTELAND_GUARD, World

CARD = "Item_Token_Gerudo"


class GerudoCardTest(unittest.TestCase):
    def test_random_is_the_default(self):
        world = World(settings.build({}))
        self.assertTrue(world.locations[GERUDO_CARD_LOCATION].shuffle)

    def test_vanilla_keeps_the_card(self):
        world = World(settings.build({"gerudo_card": "vanilla"}))
        loc = world.locations[GERUDO_CARD_LOCATION]
        self.assertFalse(loc.shuffle)
        self.assertNotIn(CARD, [item for item, _ in world.pool()])
        for seed in range(10):
            result = generate(world, seed)
            self.assertEqual(result.placements[GERUDO_CARD_LOCATION], CARD)
            self.assertEqual(list(result.placements.values()).count(CARD), 1)
            beaten, unreachable = check(world, result.placements)
            self.assertTrue(beaten)
            self.assertEqual(unreachable, [])


class WastelandGuardTest(unittest.TestCase):
    """reverse_wasteland: a copy of the gate guard waits outside the desert gate, where Link arrives."""

    def test_only_with_the_trick(self):
        self.assertNotIn(GERUDO_GATE_GUARD, World(settings.build({})).actor_changes())
        changes = World(settings.build({"tricks": "reverse_wasteland"})).actor_changes()
        (clone,) = changes[GERUDO_GATE_GUARD]["__clone"]
        self.assertEqual(clone["Hash"], GERUDO_WASTELAND_GUARD)
        self.assertEqual({link["Src"] for link in clone["Links"]}, {GERUDO_WASTELAND_GUARD})
        flags = World(settings.build({"tricks": "reverse_wasteland"})).start_flags()
        self.assertEqual(flags["#421043869"], "Step01")  # the rescue works without meeting the carpenter boss
        self.assertEqual(World(settings.build({})).start_flags()["#421043869"], "Step01")  # with or without the trick
        self.assertLess(clone["Translate"][0], -28.3)  # west of the gate (x = -28.3): the wasteland side


class FastCarpentersTest(unittest.TestCase):
    COUNTER = "GerudoFortress_Meet_FourCarpenter_NumOfCarpenterHelped"

    def test_counter_starts_at_3(self):
        flags = World(settings.build({"gerudo_fortress": "fast"})).start_flags()
        self.assertEqual(flags[self.COUNTER], 3)
        self.assertEqual(flags[self.COUNTER + "_02"], 1)

    def test_normal_leaves_the_counter(self):
        flags = World(settings.build({})).start_flags()
        self.assertNotIn(self.COUNTER, flags)
        self.assertNotIn(self.COUNTER + "_02", flags)


if __name__ == "__main__":
    unittest.main()
