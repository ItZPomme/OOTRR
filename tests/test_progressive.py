import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ootrr import settings as settings_mod  # noqa: E402
from ootrr.patch import (PROGRESSIVE_CHEST, chest_changes, progressive_chains, progressive_chest,
                         progressive_chest_gyaml, progressive_gifts,
                         progressive_location, progressive_scrubs)  # noqa: E402
from ootrr.world import World  # noqa: E402


def counted(chain, owned, kept):
    """Pouch model (validated in game, Longshot 2026-11-15): the kept first step, and only the biggest of the
    other steps."""
    seen = {i for i in owned if i == chain[0] and i in kept}
    rest = [i for i in owned if i not in seen]
    if rest:
        seen.add(max(rest, key=chain.index))
    return seen


def opened(chest, chain, owned, kept, pouch):
    """What a progressive chest gives (patch.progressive_chest, ainb_graph.three_step_chest)."""
    have = counted(chain, owned, kept)
    if chest[PROGRESSIVE_CHEST] is True:
        reverse = {v: k for k, v in pouch.items()}
        check = reverse.get(chest["Drop__CheckActor"], chest["Drop__CheckActor"])
        return chest["Drop__DropActor_Substitute"] if check in have else chest["Drop__DropActor"]
    higher = chain[1] in have or chain[2] in have
    if pouch.get(chain[0], chain[0]).startswith("Weapon_"):
        return chain[0] if chain[0] not in have else chain[2] if higher else chain[1]
    return chain[2] if higher else chain[1] if chain[0] in have else chain[0]


class ProgressiveChestTests(unittest.TestCase):
    def setUp(self):
        world = World(settings_mod.build())
        self.chains, self.pouch, self.kept = world.progressive, world.progressive_pouch, world.progressive_kept
        self.logic = world.progressive_logic

    def test_two_steps(self):
        for item in ("Item_Hookshot", "Item_Longshot"):
            c = progressive_chest(item, self.chains)
            self.assertEqual((c["Drop__DropActor"], c["Drop__CheckActor"], c["Drop__DropActor_Substitute"]),
                             ("Item_Hookshot", "Item_Hookshot", "Item_Longshot"))
            self.assertTrue(c[PROGRESSIVE_CHEST])

    def test_three_steps(self):
        # exact chests: step 1 and step 2 in the map fields, the whole chain for the chain's own chest
        for chain in (c for c in self.chains if len(c) == 3):
            for item in chain:
                c = progressive_chest(item, self.chains, self.pouch)
                self.assertEqual((c["Drop__DropActor"], c["Drop__CheckActor"], c["Drop__DropActor_Substitute"]),
                                 (chain[0], self.pouch.get(chain[0], chain[0]), chain[1]))
                self.assertEqual(c[PROGRESSIVE_CHEST], [[s, self.pouch.get(s, s)] for s in chain])
                self.assertEqual(progressive_chest_gyaml(c[PROGRESSIVE_CHEST], "Obj_TBox_A_01"),
                                 "Obj_OoTRR_TBox3_" + chain[0].removeprefix("Item_"))
                self.assertTrue(progressive_chest_gyaml(c[PROGRESSIVE_CHEST], "Obj_TBox_A_01_NoBake")
                                .endswith("_NoBake"))
                # big chests keep their own type in a copy of their own
                self.assertEqual(progressive_chest_gyaml(c[PROGRESSIVE_CHEST], "Obj_TBox_A_03_NoBake"),
                                 "Obj_OoTRR_TBox3_" + chain[0].removeprefix("Item_") + "_A_03_NoBake")
        self.assertEqual(progressive_chest_gyaml(True, "Obj_TBox_A_01"), "Obj_TBox_A_06")
        self.assertEqual(progressive_chest_gyaml(True, "Obj_TBox_A_01_NoBake"), "Obj_TBox_A_06_NoBake")
        self.assertEqual(progressive_chest_gyaml(True, "Obj_TBox_A_02"), "Obj_OoTRR_TBoxC_A_02")
        self.assertEqual(progressive_chest_gyaml(True, "Obj_TBox_A_03_NoBake"), "Obj_OoTRR_TBoxC_A_03_NoBake")
        for chain in self.chains:  # idempotent: tools.verify passes the built type back
            marker = True if len(chain) == 2 else [[s, s] for s in chain]
            for old in ("Obj_TBox_A_01", "Obj_TBox_A_01_NoBake", "Obj_TBox_A_02", "Obj_TBox_A_02_NoBake",
                        "Obj_TBox_A_03", "Obj_TBox_A_03_NoBake"):
                built = progressive_chest_gyaml(marker, old)
                self.assertEqual(progressive_chest_gyaml(marker, built), built)

    def test_strength_opening_orders(self):
        """Any order of the three strength chests: Goron Bracelet, Silver, then Gold Gauntlets."""
        chain = next(c for c in self.chains if c[0] == "Item_Gauntlet_Goron")
        for order in itertools.permutations(chain):
            owned, got = set(), []
            for item in order:
                got.append(opened(progressive_chest(item, self.chains, self.pouch), chain, owned, self.kept,
                                  self.pouch))
                owned.add(got[-1])
            self.assertEqual(got, chain)

    def _patch(self, kinds):
        """Patch with the three gauntlets, each in a chest or a gift, and the Hookshot / Longshot in chests."""
        chests = [{"location": f"L{i}", "hashes": [i + 1], "vanilla": "TBox_Rupee_Green", "item": item,
                   "event": "keep", "gift": kind == "gift", "pickup": "freestanding" if kind == "pickup" else None,
                   "scrub": kind == "scrub"}
                  for i, (item, kind) in enumerate(zip(("Item_Gauntlet_Goron", "Item_Gauntlet_Silver",
                                                        "Item_Gauntlet_Gold"), kinds))]
        chests += [{"location": "H1", "hashes": [10], "vanilla": "TBox_Rupee_Green", "item": "Item_Hookshot",
                    "event": "keep"},
                   {"location": "H2", "hashes": [11], "vanilla": "TBox_Rupee_Green", "item": "Item_Longshot",
                    "event": "keep"}]
        return {"chests": chests, "progressive": self.chains, "progressive_pouch": self.pouch,
                "progressive_kept": self.kept, "progressive_logic": self.logic}

    def test_logic_chains_need_every_copy_progressive(self):
        strength = next(c for c in self.chains if c[0] == "Item_Gauntlet_Goron")
        self.assertIn(strength, progressive_chains(self._patch(("chest", "chest", "chest"))))
        self.assertIn(strength, progressive_chains(self._patch(("chest", "gift", "chest"))))
        patch = self._patch(("chest", "scrub", "chest"))
        self.assertIn(strength, progressive_chains(patch))
        changes = chest_changes(patch)
        self.assertEqual(changes[1]["Drop__DropActor"], "Item_Gauntlet_Goron")
        self.assertIn("Drop__CheckActor", changes[1])
        self.assertEqual(changes[3]["Drop__DropActor"], "Item_Gauntlet_Goron")
        self.assertIn("Drop__CheckActor", changes[10])  # the Hookshot chain is still progressive
        self.assertIn("Item_Gauntlet_Silver", progressive_scrubs(patch))

    def test_chests_next_to_gifts_stay_exact(self):
        for kinds in (("chest", "gift", "chest"), ("chest", "chest", "chest")):
            changes = chest_changes(self._patch(kinds))
            for h in (1, 3):
                self.assertEqual(changes[h]["Drop__DropActor_Substitute"], "Item_Gauntlet_Silver")
                self.assertIsInstance(changes[h][PROGRESSIVE_CHEST], list)

    def test_gift_questions(self):
        patch = self._patch(("chest", "gift", "chest"))
        gifts = progressive_gifts(patch, {"L1": [("Dm_Goron_0030", 128, "ActorName", "Item_Gauntlet_Goron")]})
        self.assertEqual(gifts, {"Dm_Goron_0030": [[128, "ActorName", "Item_Gauntlet_Goron", [
            ["Item_Gauntlet_Goron", "Armor_Child_Gauntlet_Goron"], ["Item_Gauntlet_Silver", "Item_Gauntlet_Silver"],
            ["Item_Gauntlet_Gold", "Item_Gauntlet_Gold"]]]]})

    def test_bow_gift_next_to_a_quiver_at_a_scrub(self):
        """A quiver sold by a scrub participates in the same progressive chain as a gift."""
        patch = self._patch(("chest", "chest", "chest"))
        patch["chests"] = [
            {"location": "G", "hashes": [], "vanilla": "X", "item": "Item_Range_Bow", "event": "keep", "gift": True},
            {"location": "P", "hashes": [20], "vanilla": "X", "item": "Item_Quiver_Large", "event": "keep",
             "scrub": True}]
        edits = {"G": [("Npc", 1, "ActorName", "X")]}
        self.assertIn("Npc", progressive_gifts(patch, edits))
        self.assertIn("Item_Quiver_Large", progressive_scrubs(patch))
        patch["chests"][1].pop("scrub")  # in a chest: progressive
        self.assertIn("Npc", progressive_gifts(patch, edits))

    def test_mixed_sources_never_ahead_of_the_logic(self):
        """Chests and exact gifts mixed, any order: Goron Bracelet, Silver, then Gold Gauntlets."""
        chain = next(c for c in self.chains if c[0] == "Item_Gauntlet_Goron")
        for kinds in itertools.product(("chest", "gift"), repeat=3):
            chests = chest_changes(self._patch(kinds))
            for order in itertools.permutations(range(3)):
                owned, got = set(), []
                for i in order:
                    if kinds[i] == "gift":
                        top = max((chain.index(x) for x in owned), default=-1)
                        got.append(chain[min(top + 1, 2)])
                    else:
                        got.append(opened(chests[i + 1], chain, owned, self.kept, self.pouch))
                    owned.add(got[-1])
                self.assertEqual(got, chain, (kinds, order))

    def test_every_opening_order(self):
        """Every chain, every copy in a chest, any order: the steps come in order, one per chest (the logic's count
        is always the real level)."""
        for chain in self.chains:
            chests = [progressive_chest(item, self.chains, self.pouch) for item in chain]
            for order in itertools.permutations(chests):
                owned, got = set(), []
                for c in order:
                    got.append(opened(c, chain, owned, self.kept, self.pouch))
                    owned.add(got[-1])
                self.assertEqual(got, chain)

    def test_weapon_chest_after_a_bag(self):
        """A quiver owned without the bow (a ground item gives the last step first): the next chest gives the bow."""
        chain = next(c for c in self.chains if c[0] == "Item_Range_Bow")
        chest = progressive_chest("Item_Quiver_Medium", self.chains, self.pouch)
        self.assertEqual(opened(chest, chain, {"Item_Quiver_Large"}, self.kept, self.pouch), "Item_Range_Bow")

    def test_other_items(self):
        self.assertIsNone(progressive_chest("Item_HoverBoot", self.chains))

    def test_vanilla_chain_item_still_progressive(self):
        chest = {"location": "Water Temple Longshot Chest", "hashes": [1], "vanilla": "Item_Longshot",
                 "item": "Item_Longshot", "event": "keep"}
        changes = chest_changes({"chests": [chest], "progressive": self.chains})
        self.assertEqual(changes[1]["Drop__DropActor"], "Item_Hookshot")
        self.assertNotIn("GetEventName", changes[1])
        changes = chest_changes({"chests": [dict(chest, event="drop")], "progressive": self.chains})
        self.assertIsNone(changes[1]["GetEventName"])

    def test_conditional_chest_same_item_in_both_branches(self):
        """Both branches of a vanilla conditional chest give the placed item (its test may answer either way)."""
        chest = {"location": "x", "hashes": [1], "vanilla": "TBox_Shield_Deku", "item": "Item_Boomerang",
                 "event": "keep", "conditional": True}
        change = chest_changes({"chests": [chest], "progressive": self.chains})[1]
        self.assertEqual(change, {"Drop__DropActor": "Item_Boomerang", "Drop__DropActor_Substitute": "Item_Boomerang"})

    def test_trap_chest_becomes_a_plain_chest(self):
        """An ice trap chest reads no item: it changes type even when it gets the item that stands for the trap."""
        chest = {"location": "x", "hashes": [1], "vanilla": "TBox_Rupee_Blue", "item": "TBox_Rupee_Blue",
                 "event": None, "trap": True}
        change = chest_changes({"chests": [chest], "progressive": self.chains})[1]
        self.assertEqual(change, {"Drop__DropActor": "TBox_Rupee_Blue", "Gyaml": "Obj_TBox_A_01"})
        change = chest_changes({"chests": [dict(chest, item="Item_Longshot")], "progressive": self.chains})[1]
        self.assertNotIn("Gyaml", change)  # the conditional chest of the chain (progressive_chest_gyaml)
        self.assertEqual(progressive_chest_gyaml(change[PROGRESSIVE_CHEST], "Obj_TBox_A_04"), "Obj_TBox_A_06")

    def test_ground_items_untouched(self):
        chest = {"location": "x", "hashes": [1], "vanilla": "Obj_Heart_Piece", "item": "Item_Longshot",
                 "event": "keep", "pickup": "freestanding"}
        self.assertEqual(chest_changes({"chests": [chest], "progressive": self.chains}), {})



class MoatProgressive(unittest.TestCase):
    """A chain item at the Ocarina of Time's location keeps its whole chain progressive: before, every other copy was
    given as placed, and a shop sold the Golden Scale to a Link without the Silver one (reported by a player)."""

    def patch(self, moat: str, shop: str) -> dict:
        def chest(location, item, **extra):
            return {"location": location, "item": item, "hashes": [], **extra}

        return {"progressive": [["Item_Scale_Silver", "Item_Scale_Gold"], ["Item_Ocarina_Fairy", "Item_Ocarina_Time"]],
                "progressive_logic": ["Item_Scale_Silver"], "progressive_whole": ["Item_Ocarina_Fairy"],
                "chests": [chest("HF Ocarina of Time Item", moat, ocarina=True),
                           chest("KF Shop Item 1", shop, shop=1)]}

    def test_scale_at_the_moat(self):
        from ootrr.patch import progressive_chains, progressive_moat

        patch = self.patch("Item_Scale_Silver", "Item_Scale_Gold")
        self.assertIn(["Item_Scale_Silver", "Item_Scale_Gold"], progressive_chains(patch))
        self.assertEqual([s for s, _ in progressive_moat(patch)], ["Item_Scale_Silver", "Item_Scale_Gold"])

    def test_ocarinas_stay_as_placed(self):
        from ootrr.patch import progressive_chains, progressive_moat

        patch = self.patch("Item_Ocarina_Time", "Item_Ocarina_Fairy")
        self.assertNotIn(["Item_Ocarina_Fairy", "Item_Ocarina_Time"], progressive_chains(patch))
        self.assertEqual(progressive_moat(patch), [])


if __name__ == "__main__":
    unittest.main()
