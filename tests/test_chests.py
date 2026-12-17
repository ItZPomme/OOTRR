import unittest

from ootrr import chests, patch, settings
from ootrr.fill import generate
from ootrr.world import ICE_TRAP, World


class LookTest(unittest.TestCase):
    def test_look_of_each_kind_of_item(self):
        self.assertEqual(chests.look_of("Obj_Heart_Piece", False, None), chests.HEART)
        self.assertEqual(chests.look_of("OoTRR_SmallKey_ForestTemple", True, "small"), chests.KEY)
        self.assertEqual(chests.look_of("OoTRR_BossKey_ForestTemple", True, "boss"), chests.BOSS)
        self.assertEqual(chests.look_of("Item_Hookshot", True, None), chests.MAJOR)
        self.assertEqual(chests.look_of("Item_Wallet_Large", False, None), chests.MAJOR)
        self.assertEqual(chests.look_of("TBox_Rupee_Red", False, None), chests.JUNK)
        self.assertEqual(chests.look_of("Obj_Token_Gold", True, None), chests.JUNK)

    def test_resized_actor_keeps_no_bake(self):
        self.assertEqual(chests.resized("Obj_TBox_A_02_NoBake", chests.JUNK), "Obj_TBox_A_01_NoBake")
        self.assertEqual(chests.resized("Obj_TBox_A_01", chests.MAJOR), "Obj_TBox_A_02")
        self.assertEqual(chests.resized("Obj_TBox_A_06", chests.BOSS), "Obj_TBox_A_03")
        self.assertEqual(chests.unskinned(chests.skinned_actor("Obj_TBox_A_02", chests.MAJOR)), "Obj_TBox_A_02")
        self.assertFalse(chests.is_chest("Obj_Pot_A_01"))

    def test_lens_and_memo_chests(self):
        lens, memo = "Obj_TBox_GlassTruth_A_01", "Obj_TBox_A_01_memo11"
        self.assertTrue(chests.is_chest(lens) and chests.is_chest(memo))
        self.assertEqual(chests.resized(lens, chests.MAJOR), lens)  # stays hidden until the Lens of Truth
        self.assertEqual(chests.skin_for(lens, chests.MAJOR), chests.MAJOR_SMALL)
        self.assertEqual(chests.resized(memo, chests.JUNK), memo)
        self.assertEqual(chests.resized(memo, chests.MAJOR), "Obj_TBox_A_02")
        self.assertIsNone(chests.skin_for(memo, chests.JUNK))


class PatchTest(unittest.TestCase):
    def build(self, **overrides):
        world = World(settings.build({"small_keys": "vanilla", "boss_keys": "vanilla", **overrides}))
        return patch.build_patch(world, generate(world, 1), "hash")

    def test_off_by_default(self):
        data = self.build()
        self.assertFalse(any(chests.LOOK in change for change in patch.chest_changes(data).values()))

    def test_every_chest_has_the_look_of_its_item(self):
        data = self.build(chest_appearance="contents")
        changes = patch.chest_changes(data)
        looks = {change[chests.LOOK] for change in changes.values() if chests.LOOK in change}
        self.assertEqual(looks, {chests.JUNK, chests.HEART, chests.MAJOR, chests.KEY, chests.BOSS})
        for chest in data["chests"]:
            if chest["item"] == ICE_TRAP or any(chest.get(k) for k in ("pickup", "scrub", "skulltula", "pot", "shop")):
                continue
            for h in chest["hashes"]:
                self.assertEqual(changes[int(h)][chests.LOOK], chest["look"], chest["location"])

    def test_forest_temple_boss_chest_keeps_its_actor(self):
        world = World(settings.build({"boss_keys": "random"}))
        hashes = {int(h) for h in world.locations["Forest Temple Boss Key Chest"].hashes}
        self.assertEqual(hashes, set(chests.KEPT))
        chest = "Obj_TBox_A_03_NoBake"
        self.assertIsNone(chests.skin_for(chest, chests.BOSS, kept=True))
        for look in (chests.JUNK, chests.HEART, chests.KEY, chests.MAJOR, chests.AP):
            skin = chests.skin_for(chest, look, kept=True)
            self.assertEqual((chests.SKINS[skin].size, chests.base_look(skin)), (2, look))
        letters = [skin.letter for skin in chests.SKINS.values()]
        self.assertEqual(len(letters), len(set(letters)))

    def test_another_players_item_has_its_own_chest(self):
        data = self.build(chest_appearance="contents")
        chest = next(c for c in data["chests"] if c["hashes"] and c["item"] != ICE_TRAP
                     and not any(c.get(k) for k in ("pickup", "scrub", "skulltula", "pot", "shop")))
        chest["remote"] = {"actor": "OoTRR_Remote", "event": "OoTRR_GetRemote"}
        self.assertEqual(patch.chest_changes(data)[int(chest["hashes"][0])][chests.LOOK], chests.AP)


if __name__ == "__main__":
    unittest.main()
