"""Multiworld game side: per-player patch (multiworld.slot_patch), item giver (mw_items), Longshot bridge logic
(tools.mw_longshot.Bridge) with a fake game and the server's Room."""

from __future__ import annotations

import itertools
import unittest

from ootrr import multiworld as mw
from ootrr import mw_protocol as P
from ootrr import settings
from ootrr.formats.gamedata import flag_hash
from ootrr.longshot_control import ControlError
from ootrr.mw_items import (BOTTLE_SLOTS, POUCH_ACTION_ACK, POUCH_ACTION_CODES, POUCH_ACTION_REQUEST, ItemGiver,
                            JABU_FED_FLAG, LETTER_QUEST_ENUM, LETTER_QUEST_STEP, LETTER_READ_FLAG)
from ootrr.patch import chest_changes, progressive_chains, progressive_location, progressive_scrubs
from ootrr.tools.mw_longshot import Bridge, BridgeError
from ootrr.tools.mw_server import Room

from ootrr.tools import mw_longshot as _mw_longshot

_APPLY_EVERY = _mw_longshot.APPLY_EVERY


def setUpModule() -> None:
    _mw_longshot.APPLY_EVERY = 0.0  # the tests look at the game several times in the same instant


def tearDownModule() -> None:
    _mw_longshot.APPLY_EVERY = _APPLY_EVERY
from ootrr.world import World


class FakeGame:
    """GameData of a game: only the names given exist (like the game: unknown names read None)."""

    def __init__(self, ints: dict[str, int] | None = None, bools: dict[str, bool] | None = None) -> None:
        self.ints = dict(ints or {})
        self.bools = dict(bools or {})
        self.enums: dict[str, str] = {}
        self.calls: list[tuple[str, dict]] = []  # pipe commands (press...)

    def call(self, cmd, **args):
        self.calls.append((cmd, args))
        return {"ok": True}

    def get_int(self, name):
        return self.ints.get(name)

    def get_bool(self, name):
        return self.bools.get(name)

    def set_int(self, name, value, add=False):
        assert name in self.ints, f"no Int {name}"
        self.ints[name] = self.ints[name] + value if add else value

    def set_bool(self, name, value):
        assert name in self.bools, f"no Bool {name}"
        self.bools[name] = value

    def set_enum(self, name, value):
        assert name in self.enums, f"no Enum {name}"
        self.enums[name] = value


def _pouch(*names: str, owned: tuple[str, ...] = ()) -> FakeGame:
    g = FakeGame({"PlayerStatus.CurrentRupee": 0, "PlayerStatus.MaxLife": 12, "PlayerStatus.Life": 12,
                  "PouchData.Obj_Heart_Piece.StockNum": 0, "PlayerStatus.MPMax": 0, "PlayerStatus.MP": 0},
                 {})
    g.enums["PlayerStatus.LiftGrade"] = "None"
    for n in names:
        g.ints[f"PouchData.{n}.StockNum"] = 1 if n in owned else 0
        g.bools[f"IsGet.{n}"] = n in owned
    return g


class ItemGiverTest(unittest.TestCase):
    def test_simple_item(self):
        g = _pouch("Item_Hookshot", "Item_Longshot")
        ItemGiver(g).give("Item_Hookshot")
        self.assertTrue(g.bools["IsGet.Item_Hookshot"])
        self.assertEqual(g.ints["PouchData.Item_Hookshot.StockNum"], 1)

    def test_progressive(self):
        g = _pouch("Item_Hookshot", "Item_Longshot", owned=("Item_Hookshot",))
        log = ItemGiver(g).give("Item_Hookshot")
        self.assertTrue(g.bools["IsGet.Item_Longshot"])
        self.assertIn("Item_Hookshot -> Item_Longshot", log)
        g = _pouch("Armor_Child_Gauntlet_Goron", "Armor_Adult_Gauntlet_Silver", "Armor_Adult_Gauntlet_Gold",
                   owned=("Armor_Child_Gauntlet_Goron",))
        ItemGiver(g).give("Item_Gauntlet_Gold")
        self.assertTrue(g.bools["IsGet.Armor_Adult_Gauntlet_Silver"])
        self.assertFalse(g.bools["IsGet.Armor_Adult_Gauntlet_Gold"])

    def test_bow_after_a_big_quiver(self):
        """The biggest quiver taken on the ground first: the next copy received is the bow, the quiver stays."""
        g = _pouch("Weapon_Range_Bow", "Item_Quiver_Small", "Item_Quiver_Medium", "Item_Quiver_Large",
                   "Item_Arrow_Normal", owned=("Item_Quiver_Large",))
        g.ints["PouchData.Item_Arrow_Normal.StockNum"] = 50
        ItemGiver(g).give("Item_Quiver_Medium")
        self.assertTrue(g.bools["IsGet.Weapon_Range_Bow"])
        self.assertTrue(g.bools["IsGet.Item_Quiver_Small"])
        self.assertEqual(g.ints["PouchData.Item_Quiver_Small.StockNum"], 1)
        self.assertEqual(g.ints["PouchData.Item_Arrow_Normal.StockNum"], 50)

    def test_strength_and_magic_status(self):
        """The game reads the strength and the magic from PlayerStatus, not from the pouch (2026-11-24)."""
        g = _pouch("Armor_Child_Gauntlet_Goron", "Armor_Adult_Gauntlet_Silver", "Armor_Adult_Gauntlet_Gold",
                   "Item_FairyBless_MP", "Item_FairyBless_MPDouble", "Item_DinFire")
        giver = ItemGiver(g)
        for grade in ("Low", "Middle", "High"):
            giver.give("Item_Gauntlet_Gold")
            self.assertEqual(g.enums["PlayerStatus.LiftGrade"], grade)
        giver.give("Item_FairyBless_MPDouble")  # first copy: the single magic
        self.assertEqual((g.ints["PlayerStatus.MPMax"], g.bools["IsGet.Item_FairyBless_MPDouble"]), (240, False))
        giver.give("Item_FairyBless_MP")
        self.assertEqual((g.ints["PlayerStatus.MPMax"], g.ints["PlayerStatus.MP"]), (480, 480))
        giver.give("Item_DinFire")
        self.assertEqual(g.ints["PlayerStatus.MPMax"], 480)

    def test_rupees_stop_at_the_wallet(self):
        g = _pouch("Item_Wallet_Medium", "Item_Wallet_Large")
        g.ints["PlayerStatus.CurrentRupee"] = 190
        giver = ItemGiver(g)
        giver.give("TBox_Rupee_Purple")
        self.assertEqual(g.ints["PlayerStatus.CurrentRupee"], 200)
        g.bools["IsGet.Item_Wallet_Medium"] = True
        giver.give("TBox_Rupee_Gold")
        self.assertEqual(g.ints["PlayerStatus.CurrentRupee"], 400)

    def test_fixed_chain_given_as_placed(self):
        g = _pouch("Item_Hookshot", "Item_Longshot")
        giver = ItemGiver(g, fixed=["Item_Hookshot"])
        giver.give("Item_Longshot")
        self.assertTrue(g.bools["IsGet.Item_Longshot"])
        giver.give("Item_Hookshot")  # never below what Link owns
        self.assertFalse(g.bools["IsGet.Item_Hookshot"])

    def test_first_bow_includes_small_quiver(self):
        g = _pouch("Weapon_Range_Bow", "Item_Quiver_Small", "Item_Quiver_Medium", "Item_Arrow_Normal")
        ItemGiver(g).give("Item_Range_Bow")
        self.assertTrue(g.bools["IsGet.Weapon_Range_Bow"] and g.bools["IsGet.Item_Quiver_Small"])
        self.assertEqual(g.ints["PouchData.Item_Arrow_Normal.StockNum"], 30)

    def test_bags_fill_ammo(self):
        g = _pouch("Item_BombBag_Small", "Item_BombBag_Medium", "Item_BombBag_Large", "Item_Bomb")
        ItemGiver(g).give("Item_BombBag_Large")  # progressive: the small one first
        self.assertTrue(g.bools["IsGet.Item_BombBag_Small"])
        self.assertEqual(g.ints["PouchData.Item_Bomb.StockNum"], 20)
        self.assertTrue(g.bools["IsGet.Item_Bomb"])  # without it the menu shows no bombs (seen in game)

    def test_bag_upgrade_goes_through_pouch_action(self):
        """An upgrade over an owned bag is the game's own add (a written Large bag kept the Medium's maximum)."""
        g = _pouch("Item_BombBag_Small", "Item_BombBag_Medium", "Item_BombBag_Large", "Item_Bomb")
        g.bools["IsGet.Item_BombBag_Medium"] = True
        g.ints["PouchData.Item_BombBag_Medium.StockNum"] = 1
        giver = ItemGiver(g)
        self.assertEqual(giver.adjusted("Item_BombBag_Small"), "Item_BombBag_Large")
        self.assertIn("Item_BombBag_Large", POUCH_ACTION_CODES)
        giver.give("Item_BombBag_Small", defer_pouch_action=True)
        self.assertFalse(g.bools["IsGet.Item_BombBag_Large"])  # left to the game
        giver.give("Item_BombBag_Small")  # no answer from the game: written, the medium bag leaves the pouch
        self.assertTrue(g.bools["IsGet.Item_BombBag_Large"])
        self.assertEqual(g.ints["PouchData.Item_BombBag_Medium.StockNum"], 0)
        self.assertEqual(g.ints["PouchData.Item_Bomb.StockNum"], 40)

    def test_first_bag_is_a_pouch_action(self):
        """A written bag leaves CurrentExpansionActor_Bomb empty (maximum 0): every bag is the game's own add."""
        g = _pouch("Item_BombBag_Small", "Item_BombBag_Medium", "Item_BombBag_Large", "Item_Bomb")
        giver = ItemGiver(g)
        self.assertEqual(giver.pouch_action_code(giver.adjusted("Item_BombBag_Large")),
                         POUCH_ACTION_CODES["Item_BombBag_Small"])
        self.assertIsNotNone(giver.pouch_action_code("Item_Wallet_Medium"))

    def test_pouch_requests_fit_the_int_branches(self):
        from ootrr.mw_items import POUCH_ACTION_REQUESTS, pouch_request
        for code in POUCH_ACTION_CODES.values():
            name, value = pouch_request(code)
            self.assertIn(name, POUCH_ACTION_REQUESTS)
            self.assertTrue(1 <= value <= 15)  # 16 cases per Int branch, 0 = nothing asked

    def test_bow_with_a_quiver_is_written(self):
        """The bow's action adds the small quiver: with a bigger one already there, the bow is written instead."""
        g = _pouch("Weapon_Range_Bow", "Item_Quiver_Small", "Item_Quiver_Medium", "Item_Arrow_Normal")
        giver = ItemGiver(g)
        self.assertEqual(giver.pouch_action_code("Item_Range_Bow"), POUCH_ACTION_CODES["Item_Range_Bow"])
        g.bools["IsGet.Item_Quiver_Medium"] = True
        self.assertIsNone(giver.pouch_action_code("Item_Range_Bow"))

    def test_quiver_upgrade_keeps_bow_drops_small_quiver(self):
        g = _pouch("Weapon_Range_Bow", "Item_Quiver_Small", "Item_Quiver_Medium", "Item_Arrow_Normal")
        g.bools["IsGet.Weapon_Range_Bow"] = g.bools["IsGet.Item_Quiver_Small"] = True
        g.ints["PouchData.Weapon_Range_Bow.StockNum"] = g.ints["PouchData.Item_Quiver_Small.StockNum"] = 1
        ItemGiver(g).give("Item_Quiver_Large")
        self.assertTrue(g.bools["IsGet.Item_Quiver_Medium"])
        self.assertEqual(g.ints["PouchData.Weapon_Range_Bow.StockNum"], 1)
        self.assertEqual(g.ints["PouchData.Item_Quiver_Small.StockNum"], 0)
        self.assertEqual(g.ints["PouchData.Item_Arrow_Normal.StockNum"], 40)

    def test_rupees_hearts_bundles(self):
        g = _pouch("Item_Bomb", "Item_Bombchu", "Item_BombBag_Small")
        giver = ItemGiver(g)
        giver.give("TBox_Rupee_Red")
        self.assertEqual(g.ints["PlayerStatus.CurrentRupee"], 20)
        giver.give("Item_BombBundle_Small")  # no bag: 5 rupees
        self.assertEqual(g.ints["PlayerStatus.CurrentRupee"], 25)
        giver.give("Item_BombchuBundle_Small")  # same bag as the bombs (seen: 5 bombchus without a bag)
        self.assertEqual((g.ints["PlayerStatus.CurrentRupee"], g.ints["PouchData.Item_Bombchu.StockNum"]), (30, 0))
        g.bools["IsGet.Item_BombBag_Small"] = True
        giver.give("Item_BombchuBundle_Small")
        self.assertEqual(g.ints["PouchData.Item_Bombchu.StockNum"], 5)
        giver.give("Obj_Heart_Container")
        self.assertEqual((g.ints["PlayerStatus.MaxLife"], g.ints["PlayerStatus.Life"]), (16, 16))
        for _ in range(4):
            giver.give("Obj_Heart_Piece")
        self.assertEqual((g.ints["PlayerStatus.MaxLife"], g.ints["PouchData.Obj_Heart_Piece.StockNum"]), (20, 0))

    def test_hearts_are_a_pouch_action(self):
        """MaxLife written from outside goes back (the fourth piece gave no life): the game's own add gives hearts."""
        g = _pouch("Obj_Heart_Piece")
        g.ints["PlayerStatus.MaxLife"] = g.ints["PlayerStatus.Life"] = 12
        giver = ItemGiver(g)
        for item in ("Obj_Heart_Container", "Obj_Heart_Piece"):
            self.assertIn(item, POUCH_ACTION_CODES)
            self.assertEqual(giver.pouch_action_code(item), POUCH_ACTION_CODES[item])
            self.assertIn("waiting for the game's pouch action", giver.give(item, defer_pouch_action=True)[0])
        self.assertEqual((g.ints["PlayerStatus.MaxLife"], g.ints["PouchData.Obj_Heart_Piece.StockNum"]), (12, 0))

    def test_scales_go_through_the_game(self):
        """Written to GameData, a scale is owned but not equipped."""
        giver = ItemGiver(FakeGame(bools={"IsGet.Item_Scale_Silver": False}))
        self.assertEqual(giver.mod_grants(giver.adjusted("Item_Scale_Silver")), ["Item_Scale_Silver"])
        giver = ItemGiver(FakeGame(bools={"IsGet.Item_Scale_Silver": True}))
        self.assertEqual(giver.mod_grants(giver.adjusted("Item_Scale_Silver")), ["Item_Scale_Gold"])

    def test_bottles(self):
        """No counter: the first free slot of the five (main 0x110d570)."""
        g = FakeGame(bools={f"{s}.IsValid": False for s in BOTTLE_SLOTS})
        g.bools.update({f"{BOTTLE_SLOTS[0]}.IsValid": True, "IsGet.Item_Bottle": False, "IsGet.Item_Bottle_Milk": False,
                        "IsGet.Item_Bottle_Letter": False, "Get_StoneOfWater_GetRutoLetter": False,
                        LETTER_READ_FLAG: False, JABU_FED_FLAG: False})
        g.enums = {f"{s}.BottleItem": "Empty" for s in BOTTLE_SLOTS}
        g.enums[LETTER_QUEST_ENUM] = "Step03"
        giver = ItemGiver(g)
        for item in ("Item_Bottle", "Item_Bottle", "Item_Bottle_Milk", "Item_Bottle_Letter"):
            self.assertNotIn("nothing given", giver.give(item)[-1])
        self.assertTrue(g.bools["Get_StoneOfWater_GetRutoLetter"])
        self.assertEqual([g.enums[f"{s}.BottleItem"] for s in BOTTLE_SLOTS],
                         ["Empty", "Empty", "Empty", "MaxMilk", "Letter"])
        self.assertEqual(g.enums[LETTER_QUEST_ENUM], LETTER_QUEST_STEP)
        self.assertIn("nothing given", giver.give("Item_Bottle")[-1])  # five bottles already

    def test_letter_does_not_regress_a_later_quest_state(self):
        for read, fed in ((True, False), (False, True)):
            with self.subTest(read=read, fed=fed):
                g = FakeGame(bools={f"{s}.IsValid": False for s in BOTTLE_SLOTS})
                g.bools.update({"IsGet.Item_Bottle_Letter": False, "Get_StoneOfWater_GetRutoLetter": False,
                                LETTER_READ_FLAG: read, JABU_FED_FLAG: fed})
                g.enums = {f"{s}.BottleItem": "Empty" for s in BOTTLE_SLOTS}
                g.enums[LETTER_QUEST_ENUM] = "Step10"

                ItemGiver(g).give("Item_Bottle_Letter")

                self.assertEqual(g.enums[LETTER_QUEST_ENUM], "Step10")

    def test_shields_and_songs(self):
        g = _pouch("Weapon_Shield_Deku")
        ItemGiver(g).give("TBox_Shield_Deku")
        self.assertTrue(g.bools["IsGet.Weapon_Shield_Deku"])
        self.assertEqual(g.ints["PouchData.Weapon_Shield_Deku.StockNum"], 1)
        g.bools["IsGet.Item_Melody_SariaSong"] = False
        ItemGiver(g).give("Item_Melody_SariaSong")
        self.assertTrue(g.bools["IsGet.Item_Melody_SariaSong"])

    def test_bottle_hashes(self):
        self.assertEqual(flag_hash("Empty"), 0xbe69de49)  # the value the game writes when it clears a slot
        self.assertEqual(flag_hash(f"{BOTTLE_SLOTS[0]}.BottleItem"), 2101927798)
        self.assertEqual(flag_hash(f"{BOTTLE_SLOTS[0]}.IsValid"), 4087145488)

    def test_pouch_name_of_another_actor(self):
        """The Lens of Truth's counter is Armor_GlassTruth's (seen in game, 2026-11-21)."""
        g = _pouch("Armor_GlassTruth")
        ItemGiver(g).give("Item_GlassTruth")
        self.assertTrue(g.bools["IsGet.Armor_GlassTruth"])
        self.assertEqual(g.ints["PouchData.Armor_GlassTruth.StockNum"], 1)

    def test_unknown_item_writes_nothing(self):
        g = _pouch()
        log = ItemGiver(g).give("Item_Nothing_Like_This")
        self.assertIn("nothing given", log[-1])

    def test_ocarinas(self):
        g = _pouch("Item_Ocarina_Fairy", "Item_Ocarina_Time")
        giver = ItemGiver(g)
        giver.give("Item_Ocarina_Time")
        self.assertTrue(g.bools["IsGet.Item_Ocarina_Fairy"])
        giver.give("Item_Ocarina_Fairy")
        self.assertTrue(g.bools["IsGet.Item_Ocarina_Time"])

    def test_native_flag_hashes(self):
        """The flags of the chains are the native module's (ingame.cpp kChains)."""
        self.assertEqual(flag_hash("IsGet.Weapon_Range_Bow"), 0x69ec28be)
        self.assertEqual(flag_hash("IsGet.Armor_Adult_Gauntlet_Silver"), 0x87e58de3)
        self.assertEqual(flag_hash("IsGet.Item_Hookshot"), 0xff98ed58)


class ProgressiveMixTest(unittest.TestCase):
    """Chain copies split between one's own chests / gifts and other worlds."""

    def test_fill_keeps_chains_progressive(self):
        players = [mw.Player("A", settings.build({})), mw.Player("B", settings.build({}))]
        worlds = mw.build_worlds(players)
        self.assertEqual([c[0] for c in mw.strict_chains(worlds[0])],
                         ["Item_Hookshot", "Item_Range_Bow", "Item_Range_SlingShot", "Item_BombBag_Small",
                          "Item_Gauntlet_Goron", "Item_Scale_Silver", "Item_FairyBless_MP", "Item_Ocarina_Fairy"])
        for seed in range(6):
            result = mw.generate(players, seed, worlds=worlds)
            for k, world in enumerate(worlds):
                data = mw.slot_data(result, k)
                self.assertEqual(mw.fixed_chains(data, world), [])
                self.assertEqual(progressive_chains(mw.slot_patch(result, k, world)), world.progressive)
                for name, (_, item) in result.placements[k].items():
                    loc = world.locations[name]
                    if loc.shuffle and any(item in c for c in mw.strict_chains(world)):
                        self.assertTrue(progressive_location(loc), (seed, name, item))

    def test_fill_with_shuffled_scrubs(self):
        """Deku Scrubs accept few items: the chain rule must leave some."""
        players = [mw.Player(n, settings.build({"shuffle_scrubs": True, "shuffle_songs": "random"})) for n in "AB"]
        worlds = mw.build_worlds(players)
        for seed in range(6):
            result = mw.generate(players, seed, worlds=worlds)
            self.assertLessEqual(result.attempts, 5)
            for k, world in enumerate(worlds):  # quivers and bullet bags may be sold, never the logic's chains
                self.assertEqual(mw.fixed_chains(mw.slot_data(result, k), world), [])

    def test_scrub_chain_is_progressive_in_the_mod_and_bridge(self):
        """A chain copy sold by a Deku Scrub uses the progressive path in both the mod and bridge."""
        players = [mw.Player(n, settings.build({"shuffle_scrubs": True})) for n in "AB"]
        worlds = mw.build_worlds(players)
        for seed in range(2, 20):  # one of A's scrubs must hold one of A's items (others may sell B's)
            result = mw.generate(players, seed, worlds=worlds)
            places = result.placements[0]
            ground = next((n for n, l in worlds[0].locations.items()
                           if l.shuffle and l.scrub and places[n][0] == 0), None)
            if ground:
                break
        here = next((n for n, p in places.items() if p == (0, "Item_Hookshot")), None)
        if here:
            places[here] = places[ground]
        places[ground] = (0, "Item_Hookshot")
        patch = mw.slot_patch(result, 0, worlds[0])
        self.assertEqual(mw.fixed_chains(mw.slot_data(result, 0), worlds[0]), [])
        done = [c[0] for c in progressive_chains(patch)]
        self.assertIn("Item_Hookshot", done)
        self.assertIn("Item_Hookshot", progressive_scrubs(patch))
        self.assertIn("Item_Scale_Silver", done)

    def test_level_never_below_the_logic(self):
        """Any mix of chests, gifts and received copies, any order: the real level >= the number of copies."""
        data = World(settings.build({}))
        for chain in (c for c in data.progressive if c[0] in data.progressive_logic):
            for kinds in itertools.product(("chest", "gift", "remote"), repeat=len(chain)):
                chests = [{"location": f"L{i}", "hashes": [i + 1], "vanilla": "TBox_Rupee_Green", "item": item,
                           "event": "keep", "gift": kind == "gift"}
                          for i, (item, kind) in enumerate(zip(chain, kinds)) if kind != "remote"]
                patch = {"chests": chests, "progressive": data.progressive, "progressive_pouch": {},
                         "progressive_kept": data.progressive_kept, "progressive_logic": data.progressive_logic,
                         "progressive_remote": True}
                self.assertIn(chain, progressive_chains(patch))
                changes = chest_changes(patch)
                for order in itertools.permutations(range(len(chain))):
                    owned: set[str] = set()
                    for n, i in enumerate(order, 1):
                        c = changes.get(i + 1) if kinds[i] == "chest" else None
                        if c and c["__progressive_chest"] is True:  # 2 steps: one condition
                            owned.add(c["Drop__DropActor_Substitute"] if chain[0] in owned else c["Drop__DropActor"])
                        else:  # gifts, the bridge, 3-step chests: the step after the highest one
                            top = max((chain.index(x) for x in owned), default=-1)
                            owned.add(chain[min(top + 1, len(chain) - 1)])
                        self.assertGreaterEqual(max(chain.index(x) for x in owned) + 1, n, (kinds, order, owned))


class SlotPatchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = mw.generate([mw.Player("A", settings.build({})), mw.Player("B", settings.build({}))], 4)

    def test_remote_chests(self):
        for slot in range(2):
            patch = mw.slot_patch(self.result, slot)
            self.assertTrue(patch["mw_item_actions"])
            sent = self.result.sent(slot)
            remote = [c for c in patch["chests"] if c.get("remote")]
            self.assertEqual({c["location"] for c in remote}, set(sent))
            changes = chest_changes(patch)
            for c in remote:
                self.assertEqual(c["item"], mw.REMOTE_PLACEHOLDER)
                if c["remote"]["kind"] != "chest":
                    continue  # RemoteGiftAndGroundTest
                for h in c["hashes"]:
                    expected = {"Drop__DropActor": mw.remote_actor(c["index"]), "GetEventName": c["remote"]["event"]}
                    if c.get("trap"):  # a game's trap chest holding an item: a plain chest
                        expected["Gyaml"] = "Obj_TBox_A_01"
                    self.assertEqual(changes[int(h)], expected)
                self.assertEqual(patch["mw_events"][c["remote"]["event"]], mw.location_counter(c["index"]))
                owner, item = sent[c["location"]]
                self.assertEqual(patch["mw_actors"][mw.remote_actor(c["index"])],
                                 {"owner": "AB"[owner], "item": item})
                self.assertIn(c["remote"]["event"], patch["rsdb_changes"]["EventSetting"])
            # own items stay as placed
            for c in patch["chests"]:
                if not c.get("remote"):
                    owner, item = self.result.placements[slot][c["location"]]
                    self.assertEqual((owner, c["item"]), (slot, item))
            self.assertEqual(patch["multiworld"]["locations"], mw.remote_watch(self.result, slot))

    def test_chest_item_texts(self):
        """Each remote chest's item names its owner and the item ("You found B's Hookshot!"); a missing text blocks
        the game, so all three labels are there; control characters of a name are dropped."""
        from ootrr.modbuild import ModBuilder
        builder = ModBuilder.__new__(ModBuilder)
        builder.romfs = None
        texts = builder._mw_texts({"OoTRR_MW_A0001": {"owner": "B", "item": "Item_Hookshot"},
                                   "OoTRR_MW_A0002": {"owner": "Ev\x0eil\n", "item": "Item_Hookshot"}})
        labels = ("Name", "GetMessage", "GetCaption", "Caption", "ShopCaption")
        self.assertEqual(set(texts), {f"OoTRR_MW_A000{i}_{k}" for i in (1, 2) for k in labels})
        self.assertTrue(texts["OoTRR_MW_A0001_GetMessage"].startswith(b"You found B's "))
        self.assertTrue(texts["OoTRR_MW_A0002_GetMessage"].startswith(b"You found Evil's "))
        self.assertFalse(any(b"\x0e" in t or b"\n" in t for t in texts.values()))

    def test_remote_items_only_where_they_can_be(self):
        from ootrr.world import World
        world = World(settings.build({}))
        for slot in range(2):
            for loc in self.result.sent(slot):
                self.assertTrue(mw.can_hold_remote(world.locations[loc]), loc)


class RemoteShopAndScrubTest(unittest.TestCase):
    """Another player's item sold by a shop or a Deku Scrub: the article is that location's key (never put in the
    pouch); the shop's "sold" flag or the scrub's Int tells the bridge."""

    def test_slot_patch(self):
        from ootrr.patch import scrub_changes
        from ootrr.shop_levels import SOLD_FLAG
        from ootrr.world import World
        options = settings.build({"shuffle_shops": "4", "shuffle_scrubs": True})
        world = World(options)
        players = [mw.Player("A", options), mw.Player("B", options)]
        result = mw.generate(players, 3)
        kinds = set()
        for slot in range(2):
            patch = mw.slot_patch(result, slot)
            watch = patch["multiworld"]["locations"]
            self.assertEqual(watch, mw.remote_watch(result, slot))
            shops = mw.shop_places(c["location"] for c in patch["chests"] if c.get("shop"))
            self.assertEqual(shops, mw.shop_places(n for n, l in world.locations.items() if l.shop and l.shuffle))
            changes, sales = scrub_changes(patch)
            for c in patch["chests"]:
                if not c.get("remote") or c["remote"]["kind"] not in ("shop", "scrub"):
                    continue
                kind, key = c["remote"]["kind"], c["remote"]["actor"]
                kinds.add(kind)
                self.assertEqual(patch["mw_actors"][key]["item"], c["remote"]["item"])
                self.assertNotIn(key, patch["mw_remote"])
                if kind == "shop":
                    self.assertEqual(watch[SOLD_FLAG.format(shops[c["location"]])], c["location"])
                else:
                    counter = mw.location_counter(c["index"])
                    self.assertEqual(watch[counter], c["location"])
                    self.assertEqual(patch["mw_scrub_counts"][key], counter)
                    self.assertIn(key, sales)
                    for h in c["hashes"]:
                        self.assertEqual(changes[int(h)]["ScrubBusiness_ShopItemActorName0"], key)
        self.assertEqual(kinds, {"shop", "scrub"})


class RemoteGiftAndGroundTest(unittest.TestCase):
    """Another player's item in a gift or on the ground (freestanding, Gold Skulltula, pot): the location's saved Int
    is raised by the gift / the pickup script, nothing is added to the pouch."""

    @classmethod
    def setUpClass(cls):
        from ootrr.world import World
        cls.settings = settings.build({"shuffle_skulltulas": "all", "shuffle_pots": "all"})
        cls.world = World(cls.settings)
        cls.result = mw.generate([mw.Player("A", cls.settings), mw.Player("B", cls.settings)], 7)

    def test_kinds(self):
        kinds = {mw.remote_kind(l) for l in self.world.locations.values() if l.shuffle}
        self.assertTrue({"chest", "gift", "ground"} <= kinds)
        for loc in self.world.locations.values():
            if loc.ocarina or loc.kind != "general":
                self.assertIsNone(mw.remote_kind(loc), loc.name)
        sent = [mw.remote_kind(self.world.locations[l]) for s in range(2) for l in self.result.sent(s)]
        self.assertIn("gift", sent)
        self.assertIn("ground", sent)

    def test_ground_limits_do_not_apply_to_remote_items(self):
        """A ground location only gives ground items, but another player's item is never given there."""
        loc = next(l for l in self.world.locations.values() if l.pickup and l.shuffle and not l.no_progression)
        worlds = [self.world, self.world]
        self.assertFalse(mw._accepts(worlds, 0, loc, (0, "Item_Ocarina_Fairy")))
        self.assertTrue(mw._accepts(worlds, 0, loc, (1, "Item_Ocarina_Fairy")))

    def test_slot_patch(self):
        from ootrr.patch import pickup_changes, pot_changes, pot_flag, pot_own_pickups, skulltula_changes
        for slot in range(2):
            patch = mw.slot_patch(self.result, slot)
            remote = {c["location"]: c for c in patch["chests"] if c.get("remote")}
            self.assertEqual(set(remote), set(self.result.sent(slot)))
            others = patch["mw_remote"]
            gifts = {c["remote"]["actor"] for c in remote.values() if c["remote"]["kind"] == "gift"}
            ground = {c["remote"]["actor"]: c for c in remote.values() if c["remote"]["kind"] == "ground"}
            self.assertEqual(set(others), gifts | set(ground))
            for c in remote.values():
                if c["remote"]["kind"] == "chest":
                    self.assertNotIn(c["remote"]["actor"], others)
                    continue
                spec = others[c["remote"]["actor"]]
                owner, item = self.result.sent(slot)[c["location"]]
                self.assertEqual(spec, {"owner": "AB"[owner], "item": item, "kind": c["remote"]["kind"],
                                        "counter": mw.location_counter(c["index"])})
                self.assertIn(spec["counter"], patch["multiworld"]["locations"])
            # every gift step of a remote gift gives its key, and nothing else names a key
            steps = {e[3][0][0] for entries in patch["gift_progressive"].values() for e in entries
                     if e[3][0][0] in others}
            self.assertEqual(steps, gifts)
            for loc, c in remote.items():
                if c["remote"]["kind"] == "gift":
                    for flow, event, _, _ in self.world.gift_edits[loc]:
                        entry, = [e for e in patch["gift_progressive"][flow] if e[0] == event]
                        self.assertEqual(entry[3], [[c["remote"]["actor"], mw.REMOTE_PLACEHOLDER]])
            # ground: a pickup of its own each, sorted after the vanilla rows, with its own flag
            changes, pickups = pickup_changes(patch)
            changes.update(skulltula_changes(patch, pickups))
            pots = pot_changes(patch, pickups)
            changes.update(pots)
            by_key = {key: actor for actor, key in patch.get("mw_pickups", {}).items()}
            self.assertEqual(set(by_key), set(ground))
            own = pot_own_pickups(pickups)
            for key, c in ground.items():
                actor = by_key[key]
                self.assertEqual(actor, mw.remote_pickup_actor(c["index"]))
                self.assertGreater(actor, "Weapon_Sword_Master")
                owner, item = self.result.sent(slot)[c["location"]]
                base = "@Obj_Token_Gold" if c.get("skulltula") else ""  # a Skulltula drop: a copy of the token
                self.assertEqual(pickups[actor], f"OWN%{mw.REMOTE_PLACEHOLDER}%{item}{base}")
                self.assertEqual(own[actor], (mw.REMOTE_PLACEHOLDER, pot_flag(actor)))
                for h in c["hashes"]:
                    change = changes[int(h)]
                    self.assertEqual(change.get("Gyaml") or change.get("Drop__DropActor"), actor)
                    if c.get("pot"):
                        self.assertEqual(change["__pot"]["flag"], pot_flag(actor))
            self.assertEqual(len({pot_flag(a) for a in pickups if a in own}), len([a for a in pickups if a in own]))

    def test_texts(self):
        """Navi / the text box names the owner of an item found in a gift or on the ground."""
        from ootrr.modbuild import ModBuilder
        builder = ModBuilder.__new__(ModBuilder)
        builder.romfs = None
        builder.fast_songs, builder.gift_progressive, builder.ground_chains = {}, {}, []
        builder.pot_generic, builder.boss_rooms = {}, {}
        key = mw.remote_actor(3)
        builder.mw_remote = {key: {"owner": "Bob", "item": "Item_Hookshot", "counter": mw.location_counter(3),
                                   "kind": "ground"}}
        builder.mw_pickups = {mw.remote_pickup_actor(3): key}
        builder.pot_own = {mw.remote_pickup_actor(3): (mw.REMOTE_PLACEHOLDER, "OoTRR_Pot_P0003")}
        builder._fast_moat_on = lambda: False
        # two locations, same owner and item: one balloon (pots may hold hundreds of the others' items)
        key2 = mw.remote_actor(4)
        builder.mw_remote[key2] = dict(builder.mw_remote[key], counter=mw.location_counter(4))
        builder.mw_pickups[mw.remote_pickup_actor(4)] = key2
        builder.pot_own[mw.remote_pickup_actor(4)] = (mw.REMOTE_PLACEHOLDER, "OoTRR_Pot_P0004")
        self.assertEqual(builder._balloon_key("pot", key), builder._balloon_key("gift", key2))
        texts = builder._fast_navi_texts()
        self.assertEqual(len(texts), 1)
        text, = texts.values()
        self.assertTrue(text.startswith(b"You found Bob's "), text)


class BridgeTest(unittest.TestCase):
    """Bridge <-> Room (the server's state) with a fake game; messages relayed by hand."""

    def setUp(self):
        players = [mw.Player("A", settings.build({})), mw.Player("B", settings.build({}))]
        self.result = mw.generate(players, 4)
        self.room = Room(self.result)
        self.watch = mw.remote_watch(self.result, 1)  # we are player 2 (B)
        ints = {name: 0 for name in self.watch}
        ints.update({mw.RECEIVED_COUNTER: 0, "PlayerStatus.CurrentRupee": 0, "PlayerStatus.MaxLife": 12,
                     "PlayerStatus.Life": 12, "PouchData.Obj_Heart_Piece.StockNum": 0,
                     POUCH_ACTION_REQUEST: 0, POUCH_ACTION_ACK: 0})
        bools = {"IsGet.Armor_Child_Gauntlet_Goron": True, "IsGet.Armor_Adult_Gauntlet_Silver": False,
                 "IsGet.Armor_Adult_Gauntlet_Gold": False, "IsGet.Item_Ocarina_Fairy": False,
                 "IsGet.Item_Ocarina_Time": False}
        self.game = FakeGame(ints, bools)
        self.out: list[tuple] = []
        self.said: list[str] = []
        self.bridge = Bridge(self.game, self.watch, self.room.hash, 2, ["A", "B"],
                             lambda *f: self.out.append(tuple(str(x) for x in f)), self.said.append)

    def _server(self):
        """Plays the server for the bridge's messages: CHECK -> Room, returns ITEMs for player 2."""
        msgs = []
        for m in self.out:
            if m[0] == P.CHECK:
                self.room.check(1, m[1])
        self.out.clear()
        for i, (finder, item, loc) in enumerate(self.room.received[1]):
            msgs.append([P.ITEM, str(i), str(finder + 1), item, loc])
        return msgs

    def test_found_location_is_sent(self):
        self.bridge.hello()
        self.assertEqual(self.out[0][:3], (P.HELLO, str(P.PROTOCOL), self.room.hash))
        self.bridge.on_server([P.WELCOME, "2", "2", "A", "B"])
        self.assertIn((P.SYNC, "0"), self.out)
        name, loc = next(iter(self.watch.items()))
        self.bridge.on_game({"changed": {f"0x{flag_hash(name):08x}": 1}, "event": False, "loading": False})
        self.assertIn((P.CHECK, loc), self.out)
        self.out.clear()
        self.bridge.on_game({"changed": {f"0x{flag_hash(name):08x}": 1}})
        self.assertEqual(self.out, [])  # once

    def test_goal_on_ganon_final_blow(self):
        from ootrr.tools.mw_longshot import GOAL_FLAG
        self.bridge.on_server([P.WELCOME, "2", "2", "A", "B"])
        self.assertNotIn((P.GOAL,), self.out)
        changed = {"changed": {f"0x{flag_hash(GOAL_FLAG):08x}": True}, "event": True, "loading": False}
        self.bridge.on_game(changed)
        self.bridge.on_game(changed)
        self.assertEqual(self.out.count((P.GOAL,)), 1)

    def test_no_goal_in_the_dream_world_rematch(self):
        from ootrr.tools.mw_longshot import GOAL_FLAG
        self.bridge.on_server([P.WELCOME, "2", "2", "A", "B"])
        self.bridge.on_game({"changed": {f"0x{flag_hash(GOAL_FLAG):08x}": True}, "map": "Banc/DreamWorld/GanonStage",
                             "event": True})
        self.assertNotIn((P.GOAL,), self.out)

    def test_goal_read_at_connection(self):
        from ootrr.tools.mw_longshot import GOAL_FLAG
        self.game.bools[GOAL_FLAG] = True  # Ganon beaten while the bridge was off
        self.bridge.on_server([P.WELCOME, "2", "2", "A", "B"])
        self.assertIn((P.GOAL,), self.out)

    def test_boss_rewards_archipelago_only(self):
        from ootrr import ap_logic
        self.game.bools["IsGet.Item_Medal_Fire"] = True  # owned while the bridge was off
        self.game.bools["IsGet.Item_Stone_Forest"] = False
        self.bridge.on_server([P.WELCOME, "2", "2", "A", "B"])
        self.assertFalse([m for m in self.out if m[0] == P.REWARD])  # OoTRR's own server: never sent
        out: list[tuple] = []
        bridge = Bridge(self.game, self.watch, self.room.hash, 2, ["A", "B"],
                        lambda *f: out.append(tuple(map(str, f))), lambda _: None, rewards=True)
        bridge.on_server([P.WELCOME, "2", "2", "A", "B"])
        self.assertEqual([m for m in out if m[0] == P.REWARD], [(P.REWARD, "Item_Medal_Fire")])
        changed = {"changed": {f"0x{flag_hash('IsGet.Item_Stone_Forest'):08x}": True}, "event": True}
        bridge.on_game(changed)
        bridge.on_game(changed)
        self.assertEqual([m for m in out if m[0] == P.REWARD],
                         [(P.REWARD, "Item_Medal_Fire"), (P.REWARD, "Item_Stone_Forest")])
        self.assertEqual(len(bridge.reward_flags), len(ap_logic.REWARD_ACTORS))

    def test_scan_after_connect(self):
        name, loc = sorted(self.watch.items())[-1]
        self.game.ints[name] = 1  # found while the bridge was off
        self.bridge.on_server([P.WELCOME, "2", "2", "A", "B"])
        self.assertIn((P.CHECK, loc), self.out)

    def test_own_flags_and_counted_sales(self):
        # Archipelago: a Bool watched (a song's scene, a pickup's flag), an Int counting one item's scrub sales
        watch = {"HavePlayedEvent.Dm_MelodyGet_Saria": "Song A", "OoTRR.AP.Scrub00": ["Scrub 1", "Scrub 2"]}
        game = FakeGame({mw.RECEIVED_COUNTER: 0, "OoTRR.AP.Scrub00": 1},
                        {"HavePlayedEvent.Dm_MelodyGet_Saria": True})
        out: list[tuple] = []
        bridge = Bridge(game, watch, self.room.hash, 2, ["A", "B"], lambda *f: out.append(tuple(map(str, f))),
                        lambda _: None)
        bridge.on_server([P.WELCOME, "2", "2", "A", "B"])  # scan: the Bool by get_bool, the first scrub
        self.assertIn((P.CHECK, "Song A"), out)
        self.assertIn((P.CHECK, "Scrub 1"), out)
        self.assertNotIn((P.CHECK, "Scrub 2"), out)
        bridge.on_game({"changed": {f"0x{flag_hash('OoTRR.AP.Scrub00'):08x}": 2}})
        self.assertIn((P.CHECK, "Scrub 2"), out)
        self.assertEqual(len([m for m in out if m[0] == P.CHECK]), 3)

    def test_received_items_applied_once(self):
        self.bridge.on_server([P.WELCOME, "2", "2", "A", "B"])
        sent, giver = self.result.sent(0), self.bridge.giver
        # items written at once (not through the game's pouch action, which the fake game never acknowledges)
        written = [loc for loc in sorted(sent) if giver.pouch_action_code(giver.adjusted(sent[loc][1])) is None]
        for loc in written[:3]:  # A finds three locations; some hold B's items
            self.room.check(0, loc)
        items = self._server()
        for m in items:
            self.bridge.on_server(m)
        self.bridge.on_game({"event": True})  # in a scene: wait
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 0)
        self.bridge.on_game({"event": False, "loading": False})
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], len(items))
        # the server sends them again (SYNC from an older save would): nothing is given twice
        for m in items:
            self.bridge.on_server(m)
        self.assertEqual(self.bridge.apply(), 0)
        # an older save reloaded: the counter goes back, the items are given again
        self.game.ints[mw.RECEIVED_COUNTER] = 0
        self.bridge.reloaded()
        for m in items:
            self.bridge.on_server(m)
        self.assertEqual(self.bridge.apply(), len(items))

    def test_own_items_given_unless_the_game_gave_them(self):
        # Archipelago sends our own items too (console /send_location, release): given when the location was not
        # found in the game, skipped (counted only) when it was
        name, found = sorted(self.watch.items())[-1]
        self.game.ints[name] = 1
        self.bridge.on_server([P.WELCOME, "2", "2", "A", "B"])
        self.assertIn(found, self.bridge.sent)
        self.bridge.on_server([P.ITEM, "0", "2", "Item_Ocarina_Fairy", found])  # ours, found in the game
        self.bridge.on_server([P.ITEM, "1", "2", "Item_Ocarina_Fairy", "Cheat Console"])  # ours, not found
        self.assertEqual(self.bridge.apply(), 1)  # the skipped one; the other waits for the pouch action
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 1)  # the first only counted, the second staged
        self.assertEqual(self.bridge.pouch_action.index, 1)

    def test_pouch_actions_wait_for_ack_and_clear_stale_ack(self):
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Gauntlet_Silver", "Silver Check"])
        self.bridge.on_server([P.ITEM, "1", "1", "Item_Ocarina_Fairy", "Ocarina Check"])

        self.assertEqual(self.bridge.apply(), 0)  # stage the first action, do not count it yet
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 0)
        self.assertFalse(self.game.bools["IsGet.Armor_Adult_Gauntlet_Silver"])
        self.assertEqual(self.bridge.apply(), 0)  # request the silver gauntlets
        self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], POUCH_ACTION_CODES["Item_Gauntlet_Silver"])
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 0)

        self.game.ints[POUCH_ACTION_REQUEST] = 0  # EventFlow cleared the request and ran PouchAdd
        self.game.ints[POUCH_ACTION_ACK] = POUCH_ACTION_CODES["Item_Gauntlet_Silver"]
        self.game.bools["IsGet.Armor_Adult_Gauntlet_Silver"] = True
        self.assertEqual(self.bridge.apply(), 1)
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 1)

        self.assertEqual(self.bridge.apply(), 0)  # clear the old acknowledgement before the next request
        self.assertEqual(self.game.ints[POUCH_ACTION_ACK], 0)
        self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], 0)
        self.assertEqual(self.bridge.apply(), 0)
        self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], POUCH_ACTION_CODES["Item_Ocarina_Fairy"])
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 1)

        self.game.ints[POUCH_ACTION_REQUEST] = 0
        self.game.ints[POUCH_ACTION_ACK] = POUCH_ACTION_CODES["Item_Ocarina_Fairy"]
        self.game.bools["IsGet.Item_Ocarina_Fairy"] = True
        self.assertEqual(self.bridge.apply(), 1)
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 2)

    def test_pouch_action_calls_navi_on_her_maps(self):
        from unittest import mock
        from ootrr.tools import mw_longshot
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Ocarina_Fairy", "Ocarina Check"])
        press = ("press", {"buttons": ["right"], "frames": 2})
        clock = [100.0]
        with mock.patch.object(mw_longshot.time, "monotonic", lambda: clock[0]):
            self.bridge.map, self.bridge.age = "Banc/LinkHouse", "child"  # no way back there
            for _ in range(3):
                self.bridge.apply()
            self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], POUCH_ACTION_CODES["Item_Ocarina_Fairy"])
            self.assertEqual(self.game.calls, [])
            self.bridge.map = "Banc/HyruleField"  # + the age: HyruleField_Child
            self.bridge.apply()
            self.assertEqual(self.game.calls, [])  # not on the write's frame
            clock[0] += 1.0
            self.bridge.apply()
            self.bridge.apply()  # not again at once
            self.assertEqual(self.game.calls, [press])
            # the call did nothing: the request is not left written (Navi buggy for minutes, 2026-12-15) ...
            clock[0] += mw_longshot.ATTEMPT_WINDOW
            self.bridge.apply()
            self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], 0)
            clock[0] += 1.0
            self.bridge.apply()
            self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], 0)  # backing off
            # ... and written again later, then Navi called again
            self.bridge.map, self.bridge.age = "Banc/ForestTemple", ""  # dungeons have no age
            clock[0] += mw_longshot.ATTEMPT_BACKOFF
            self.bridge.apply()
            self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], POUCH_ACTION_CODES["Item_Ocarina_Fairy"])
            clock[0] += 1.0
            self.bridge.apply()
            self.assertEqual(len(self.game.calls), 2)
            self.game.ints[POUCH_ACTION_REQUEST] = 0
            self.game.ints[POUCH_ACTION_ACK] = POUCH_ACTION_CODES["Item_Ocarina_Fairy"]
            self.game.bools["IsGet.Item_Ocarina_Fairy"] = True
            clock[0] += mw_longshot.POUCH_ACTION_PRESS_EVERY
            self.assertEqual(self.bridge.apply(), 1)
            self.assertEqual(len(self.game.calls), 2)  # acknowledged: no more presses

    def test_pouch_request_not_left_written_in_a_fight(self):
        """Link took damage lately: the request is not written (or is taken back) and Navi is not called; it is
        armed once Link has been calm for CALM_AFTER seconds."""
        from unittest import mock
        from ootrr.tools import mw_longshot
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Ocarina_Fairy", "Ocarina Check"])
        code = POUCH_ACTION_CODES["Item_Ocarina_Fairy"]
        clock = [100.0]
        with mock.patch.object(mw_longshot.time, "monotonic", lambda: clock[0]):
            self.bridge.map, self.bridge.age = "Banc/HyruleField", "child"
            self.bridge.on_game({"life": 12})
            self.bridge.apply()
            self.bridge.apply()
            self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], code)  # calm: armed
            self.bridge.on_game({"life": 8})  # a fight starts
            self.bridge.apply()
            self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], 0)
            for life in (7, 6, 5, 4, 3):  # still fighting, hit again every 10 s: nothing written, nobody called
                clock[0] += mw_longshot.POUCH_ACTION_PRESS_EVERY
                self.bridge.on_game({"life": life})
                self.bridge.apply()
                self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], 0)
            self.assertEqual(self.game.calls, [])
            clock[0] += mw_longshot.CALM_AFTER
            self.bridge.apply()
            self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], code)
            clock[0] += 1.0
            self.bridge.apply()
            self.assertEqual(len(self.game.calls), 1)

    def test_lost_pouch_request_is_written_again(self):
        """The request Int lost without an acknowledgement (a chest opened as it was written): Navi would only ask
        "What do you need?", so the bridge writes it again before calling her."""
        from unittest import mock
        from ootrr.tools import mw_longshot
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Ocarina_Fairy", "Ocarina Check"])
        code = POUCH_ACTION_CODES["Item_Ocarina_Fairy"]
        press = ("press", {"buttons": ["right"], "frames": 2})
        clock = [100.0]
        with mock.patch.object(mw_longshot.time, "monotonic", lambda: clock[0]):
            self.bridge.map, self.bridge.age = "Banc/HyruleField", "child"
            self.bridge.apply()
            self.bridge.apply()
            self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], code)
            self.game.ints[POUCH_ACTION_REQUEST] = 0  # lost
            clock[0] += 1.0
            self.bridge.apply()
            self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], code)
            self.assertEqual(self.game.calls, [])  # not on the write's frame
            clock[0] += 1.0
            self.bridge.apply()
            self.assertEqual(self.game.calls, [press])
            self.game.ints[POUCH_ACTION_REQUEST] = 0
            self.game.ints[POUCH_ACTION_ACK] = code
            self.assertEqual(self.bridge.apply(), 1)

    def test_busy_write_queue_keeps_the_item(self):
        """A failed queued write (ControlError) is not a reconnection: the item stays pending, given later."""
        self.bridge.on_server([P.WELCOME, "2", "2", "A", "B"])
        self.bridge.on_server([P.ITEM, "0", "1", "TBox_Rupee_Red", "Somewhere"])
        real = self.game.set_int

        def busy(name, value, add=False):
            raise ControlError("GameData queue append failed: count moving 1 -> 2")
        self.game.set_int = busy
        self.bridge.on_game({"event": False, "loading": False})  # no exception
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 0)
        self.assertEqual(len([s for s in self.said if "retrying" in s]), 1)
        self.bridge.on_game({"event": False, "loading": False})
        self.assertEqual(len([s for s in self.said if "retrying" in s]), 1)  # said once
        self.game.set_int = real
        self.bridge.on_game({"event": False, "loading": False})
        self.assertEqual((self.game.ints[mw.RECEIVED_COUNTER], self.game.ints["PlayerStatus.CurrentRupee"]), (1, 20))

    def test_not_a_multiworld_mod(self):
        del self.game.ints[mw.RECEIVED_COUNTER]
        with self.assertRaises(BridgeError):
            self.bridge.on_server([P.WELCOME, "2", "2", "A", "B"])


class GrantModTest(unittest.TestCase):
    """Pouch action items are asked of the grant mod through its flags (Longshot's `items.grant`), not of Navi."""

    def setUp(self):
        from ootrr.longshot_profile import grant_codes, grant_flag
        BridgeTest.setUp(self)
        self.flag, self.codes = grant_flag, grant_codes()
        for name in ("Room", "Req", "Seq", "Code", "Ack"):
            self.game.ints[grant_flag(name)] = 0
        for name in ("Item_Range_SlingShot", "Item_BulletBag_Small", "Item_Quiver_Small", "Item_Range_Bow"):
            self.game.bools.setdefault(f"IsGet.{name}", False)
            self.game.ints.setdefault(f"PouchData.{name}.StockNum", 0)
        self.bridge = Bridge(self.game, self.watch, self.room.hash, 2, ["A", "B"], lambda *f: None, self.said.append,
                             grant_mod=True)
        self.bridge.ready = True

    def _asked(self):
        """The request written: (actor, Seq, Req)."""
        i = self.game.ints
        return self.codes[i[self.flag("Code")] - 1], i[self.flag("Seq")], i[self.flag("Req")]

    def _take(self):
        """The mod takes the request (in play)."""
        self.game.ints[self.flag("Ack")] = self.game.ints[self.flag("Req")]

    def test_ocarina_is_asked_of_the_mod_without_navi(self):
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Ocarina_Fairy", "Ocarina Check"])
        self.assertEqual(self.bridge.apply(), 0)
        self.assertEqual(self._asked(), ("Item_Ocarina_Fairy", 1, 1))
        from ootrr.longshot_profile import grant_room
        self.assertEqual(self.game.ints[self.flag("Room")], grant_room(self.room.hash))
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 0)  # counted once the mod took it
        self.assertEqual(self.bridge.apply(), 0)  # no answer yet: asked once, nothing more
        self.assertEqual(self._asked(), ("Item_Ocarina_Fairy", 1, 1))
        self._take()
        self.assertEqual(self.bridge.apply(), 1)
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 1)
        self.assertEqual(self.game.ints[POUCH_ACTION_REQUEST], 0)  # no request for Navi's event
        self.assertIsNone(self.bridge.pouch_action)
        self.assertEqual(self.game.calls, [])  # no D-pad press
        self.assertTrue(any("grant mod" in line for line in self.said))

    def test_slingshot_without_a_bag_asks_for_both(self):
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Range_SlingShot", "Sling Check"])
        self.bridge.apply()
        self.assertEqual(self._asked(), ("Item_Range_SlingShot", 1, 1))
        self._take()
        self.assertEqual(self.bridge.apply(), 0)
        self.assertEqual(self._asked(), ("Item_BulletBag_Small", 2, 2))
        self._take()
        self.assertEqual(self.bridge.apply(), 1)

    def test_slingshot_with_a_bag_gives_the_next_bag(self):
        self.game.bools["IsGet.Item_BulletBag_Small"] = True
        self.game.ints["PouchData.Item_BulletBag_Small.StockNum"] = 1
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Range_SlingShot", "Sling Check"])
        self.bridge.apply()
        # `adjusted`: a slingshot received while holding the small bag is the next bag of its chain
        self.assertEqual(self._asked()[0], "Item_BulletBag_Medium")

    def test_hearts_go_through_the_mod(self):
        self.bridge.on_server([P.ITEM, "0", "1", "Obj_Heart_Container", "Heart Check"])
        self.bridge.on_server([P.ITEM, "1", "1", "Obj_Heart_Piece", "Piece Check"])
        self.bridge.apply()
        self.assertEqual(self._asked(), ("Obj_Heart_Container", 1, 1))
        self._take()
        self.bridge.apply()
        self.assertEqual(self._asked(), ("Obj_Heart_Piece", 1 * _mw_longshot.GRANT_PARTS + 1, 2))
        self._take()
        self.bridge.apply()
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 2)
        self.assertIsNone(self.bridge.pouch_action)

    def test_an_older_save_asks_again_with_a_new_request(self):
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Ocarina_Fairy", "Ocarina Check"])
        self.bridge.apply()
        self._take()
        self.bridge.apply()
        self.game.ints[mw.RECEIVED_COUNTER] = 0  # an older save loaded
        self.bridge.reloaded()
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Ocarina_Fairy", "Ocarina Check"])
        self.bridge.apply()
        # the same grant (Seq 1: the mod skips it if that save had it), a new request (Req 2: Ack 1 is not an answer)
        self.assertEqual(self._asked(), ("Item_Ocarina_Fairy", 1, 2))
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 0)

    def test_skipped_by_the_mod_is_not_said_given(self):
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Range_SlingShot", "Sling Check"])
        self.bridge.apply()
        self.game.ints[self.flag("Ack")] = -self.game.ints[self.flag("Req")]  # the save had the slingshot
        self.bridge.apply()
        self._take()  # the bag is granted
        self.assertEqual(self.bridge.apply(), 1)
        self.assertTrue(self.said[-1].startswith("  given by the grant mod: "), self.said[-1])
        self.assertTrue(self.said[-1].endswith("Sling Check; Item_BulletBag_Small; already in this save: "
                                               "Item_Range_SlingShot)"), self.said[-1])
        self.bridge.on_server([P.ITEM, "1", "1", "Item_Ocarina_Fairy", "Ocarina Check"])
        self.bridge.apply()
        self.game.ints[self.flag("Ack")] = -self.game.ints[self.flag("Req")]
        self.assertEqual(self.bridge.apply(), 1)  # counted all the same
        self.assertTrue(self.said[-1].startswith("  already in this save, not given again: "), self.said[-1])
        self.assertTrue(self.said[-1].endswith("(from A, Ocarina Check)"), self.said[-1])
        self.assertEqual(self.game.ints[mw.RECEIVED_COUNTER], 2)

    def test_request_numbers_go_on_from_the_running_game(self):
        self.game.ints[self.flag("Req")] = 7  # a bridge restarted, the game ran on
        self.game.ints[self.flag("Ack")] = -7
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Ocarina_Fairy", "Ocarina Check"])
        self.bridge.apply()
        self.assertEqual(self._asked()[2], 8)

    def test_slow_answer_is_said_once(self):
        from unittest import mock
        clock = [1000.0]
        with mock.patch.object(_mw_longshot.time, "monotonic", lambda: clock[0]):
            self.bridge.on_server([P.ITEM, "0", "1", "Item_Ocarina_Fairy", "Ocarina Check"])
            self.bridge.apply()
            clock[0] += _mw_longshot.GRANT_SLOW + 1
            self.bridge.apply()
            self.bridge.apply()
        self.assertEqual(sum("has not taken it yet" in line for line in self.said), 1)

    def test_mod_not_running_navi_is_used(self):
        for name in ("Room", "Req", "Seq", "Code", "Ack"):
            del self.game.ints[self.flag(name)]
        self.bridge.on_server([P.ITEM, "0", "1", "Item_Ocarina_Fairy", "Ocarina Check"])
        self.bridge.apply()
        self.assertIsNotNone(self.bridge.pouch_action)
        self.assertTrue(any("flags are not in the game" in line for line in self.said))

    def test_without_the_mod_navi_is_used(self):
        bridge = Bridge(self.game, self.watch, self.room.hash, 2, ["A", "B"], lambda *f: None, self.said.append)
        bridge.on_server([P.ITEM, "0", "1", "Item_Ocarina_Fairy", "Ocarina Check"])
        bridge.apply()
        self.assertIsNotNone(bridge.pouch_action)

    def test_codes_cover_every_pouch_action_item(self):
        from ootrr.mw_items import POUCH_ACTIONS
        self.assertEqual(set(self.codes), {a for actors in POUCH_ACTIONS.values() for a in actors})
        self.assertLessEqual(max(len(a) for a in POUCH_ACTIONS.values()), _mw_longshot.GRANT_PARTS)


class GrantModInstallTest(unittest.TestCase):
    def test_room_is_a_positive_int(self):
        from ootrr.longshot_profile import grant_room
        self.assertEqual(grant_room("26614638E7"), 0x26614638E7 & 0x7FFFFFFF)
        self.assertTrue(0 <= grant_room("not hex") <= 0x7FFFFFFF)

    def test_flag_names_are_longshots(self):
        from ootrr.longshot_profile import grant_flag
        self.assertEqual(grant_flag("Req", "local/ootrr-flagtest"), "Mc586548a.Req")  # seen in Longshot's log

    def test_install_and_switch_on(self):
        import json
        import tempfile
        from pathlib import Path
        from ootrr import longshot_profile as lp
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp)
            (profile / "profile.json").write_text(json.dumps({"mods": [
                {"id": "local/OoTRR", "on": True, "path": "mods/OoTRR"},
                {"id": "local/ootrr-grant", "on": False, "path": "mods/ootrr-grant", "granted": ["items.grant"]}]}),
                encoding="utf-8")
            folder = profile / "mods" / "ootrr-grant"
            folder.mkdir(parents=True)
            (folder / "inbox.json").write_text("{}", encoding="utf-8")  # an older build's mailbox
            self.assertFalse(lp.grant_mod_on(profile))
            self.assertTrue(lp.install_grant_mod(profile))
            self.assertTrue(lp.grant_mod_on(profile))
            for name in ("mod.toml", "grants.json", "src/main.ts", "src/content.ts"):
                self.assertTrue((folder / name).is_file(), name)
            self.assertFalse((folder / "inbox.json").exists())
            mods = {m["id"]: m for m in json.loads((profile / "profile.json").read_text(encoding="utf-8"))["mods"]}
            self.assertTrue(mods["local/OoTRR"]["on"])  # the OoTRR mod stays on
            # granted before the game starts: its content stage (the flags) runs at the first start
            self.assertEqual(mods["local/ootrr-grant"]["granted"], ["items.grant"] + [
                p for p in lp.GRANT_PERMISSIONS if p != "items.grant"])
            stamp = (folder / "src" / "main.ts").stat().st_mtime_ns
            self.assertTrue(lp.install_grant_mod(profile))
            self.assertEqual((folder / "src" / "main.ts").stat().st_mtime_ns, stamp)  # unchanged: not written again
            self.assertTrue(lp.enable_mod(profile, "OoTRR-Archipelago"))  # the OoTRR family switch leaves it on
            mods = {m["id"]: m["on"] for m in json.loads((profile / "profile.json").read_text(encoding="utf-8"))["mods"]}
            self.assertTrue(mods["local/ootrr-grant"])
            self.assertFalse(mods["local/OoTRR"])


class KeysModInstallTest(unittest.TestCase):
    def test_wanted_only_with_shuffled_keys(self):
        from ootrr.longshot_profile import wants_keys_mod
        self.assertFalse(wants_keys_mod({}))
        self.assertFalse(wants_keys_mod({"small_keys": "removed", "boss_keys": "vanilla"}))
        self.assertTrue(wants_keys_mod({"small_keys": "random"}))
        self.assertTrue(wants_keys_mod({"boss_keys": "own_dungeon"}))
        self.assertTrue(wants_keys_mod({"ganon_boss_key": "medallions"}))

    def test_install_then_switch_off(self):
        import json
        import tempfile
        from pathlib import Path
        from ootrr import longshot_profile as lp
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp)
            (profile / "profile.json").write_text(json.dumps({"mods": []}), encoding="utf-8")

            def entry():
                mods = json.loads((profile / "profile.json").read_text(encoding="utf-8"))["mods"]
                return next((m for m in mods if m["id"] == "local/ootrr-keys"), None)

            self.assertFalse(lp.set_keys_mod(profile, False))
            self.assertIsNone(entry())  # never installed: nothing added
            self.assertTrue(lp.set_keys_mod(profile, True))
            self.assertEqual(entry()["granted"], lp.KEYS_PERMISSIONS)
            for name in ("mod.toml", "src/main.tsx"):
                self.assertTrue((profile / "mods" / "ootrr-keys" / name).is_file(), name)
            self.assertFalse(lp.set_keys_mod(profile, False))  # the next seed has vanilla keys
            self.assertFalse(entry()["on"])


if __name__ == "__main__":
    unittest.main()


class LogTest(unittest.TestCase):
    """Who sent what to whom: server INFO lines, log files, readable names (ootrr.mw_log)."""

    def test_plain_names_and_line(self):
        from ootrr.mw_log import exchange, plain_label
        self.assertEqual(plain_label("Item_Gauntlet_Silver"), "Gauntlet Silver")
        self.assertEqual(plain_label("TBox_Rupee_Purple"), "Rupee Purple")
        self.assertEqual(exchange("Bot", "Pomme", "Hookshot", "GF Rupee Chest"), "Bot -> Pomme: Hookshot (GF Rupee Chest)")

    def test_log_file(self):
        import tempfile
        from pathlib import Path
        from ootrr.mw_log import Log
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "mw.log"
            shown = []
            log = Log(path, echo=shown.append)
            log("first")
            log("second")
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertTrue(lines[0].endswith("] first") and lines[0].startswith("["))
            self.assertEqual(shown, lines)

    def test_server_and_bridge_lines(self):
        result = mw.generate([mw.Player("A", settings.build({})), mw.Player("B", settings.build({}))], 4)
        room = Room(result, label=lambda item: f"<{item}>")
        # no Piece of Heart nor container: only given when Navi is called, the test wants the immediate "given in game" line
        loc, (owner, item) = next((l, p) for l, p in sorted(result.sent(0).items())
                                  if p[0] == 1 and not p[1].startswith("Obj_Heart"))
        ev = room.check(0, loc)
        self.assertEqual(ev.info, [f"A -> B: <{item}> ({loc})"])
        # B's bridge logs the server's line, then the item once given in its game
        said: list[str] = []
        game = FakeGame({mw.RECEIVED_COUNTER: 0, "PlayerStatus.CurrentRupee": 0, "PlayerStatus.MaxLife": 12,
                         "PlayerStatus.Life": 12, "PouchData.Obj_Heart_Piece.StockNum": 0}, {})
        bridge = Bridge(game, {}, room.hash, 2, ["A", "B"], lambda *f: None, said.append,
                        label=lambda it: f"<{it}>")
        bridge.on_server([P.WELCOME, "2", "2", "A", "B"])
        bridge.on_server([P.INFO, ev.info[0]])
        bridge.on_server([P.ITEM, "0", "1", item, loc])
        bridge.apply()
        self.assertIn(ev.info[0], said)
        self.assertTrue(any(s.startswith(f"  given in game: <{item}> (from A, {loc}") for s in said), said)


class DeathLinkTest(unittest.TestCase):
    """Archipelago DeathLink in the bridge: Link's life watched, a received death written for the way back's event."""

    def setUp(self) -> None:
        from unittest import mock

        from ootrr.mw_items import DEATH_REQUEST
        from ootrr.tools import mw_longshot
        self.request = DEATH_REQUEST
        self.now = 1000.0
        patcher = mock.patch.object(mw_longshot.time, "monotonic", lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.game = FakeGame({mw.RECEIVED_COUNTER: 0, DEATH_REQUEST: 1}, {})
        self.out: list[tuple[str, ...]] = []
        self.bridge = Bridge(self.game, {}, "H", 1, ["A", "B"], lambda *f: self.out.append(tuple(map(str, f))),
                             say=lambda line: None, death_link=True)
        self.bridge.on_server([P.WELCOME, "1", "2", "A", "B"])
        self.map = "Banc/" + sorted(mw_longshot.navi_maps())[0]

    def _look(self, life: int, **extra) -> None:
        self.bridge.on_game({"map": self.map, "life": life, **extra})

    def deaths(self) -> list[tuple[str, ...]]:
        return [m for m in self.out if m[0] == P.DEATH]

    def test_stale_request_cleared_at_connection(self) -> None:
        self.assertEqual(self.game.ints[self.request], 0)

    def test_death_sent_after_a_while_at_zero(self) -> None:
        self._look(12)
        self._look(0)
        self.assertEqual(self.deaths(), [])
        self.now += 20
        self._look(0)
        self._look(0)
        self.assertEqual(self.deaths(), [(P.DEATH, "died.")])

    def test_death_sent_on_retry(self) -> None:
        self._look(12)
        self._look(0)
        self.bridge.reloaded()
        self.assertEqual(len(self.deaths()), 1)

    def test_fairy_is_no_death(self) -> None:
        self._look(12)
        self._look(0)
        self.now += 3
        self._look(8)
        self.now += 20
        self._look(8)
        self.bridge.reloaded()
        self.assertEqual(self.deaths(), [])

    def test_received_death(self) -> None:
        self._look(12)
        self.bridge.on_server([P.DEATH, "B", "B fell in lava."])
        self._look(12)  # request written
        self.assertEqual(self.game.ints[self.request], 1)
        self._look(12)
        self.assertEqual(self.game.calls, [])  # not on the write's frame
        self.now += 1
        self._look(12)  # Navi called (D-pad right)
        self.assertIn(("press", {"buttons": ["right"], "frames": 2}), self.game.calls)
        self.game.ints[self.request] = 0  # the way back's event ran
        self._look(12)
        self.assertIsNone(self.bridge.death_in)
        # Link's own death that follows is not sent back
        self._look(0)
        self.bridge.reloaded()
        self.assertEqual(self.deaths(), [])

    def test_received_death_not_sent_back_without_a_free_look(self) -> None:
        # the real order: the way back's event, Link's death and the game over follow each other without Link free
        # in between, so the bridge never sees the request cleared before Try Again
        self._look(12)
        self.bridge.on_server([P.DEATH, "B", ""])
        self._look(12)  # request written
        self.now += 1
        self._look(12)  # Navi called
        self.game.ints[self.request] = 0
        self._look(12, event=True)  # the way back's event
        self._look(0, event=True)  # dying
        self.now += 20
        self._look(0, event=True)  # game over screen
        self.bridge.reloaded()  # Try Again
        self._look(12)
        self.assertEqual(self.deaths(), [])
        self.assertIsNone(self.bridge.death_in)
        self.assertFalse(self.bridge.death_asked)
        # a later death of his own is sent
        self.now += 100
        self._look(0)
        self.bridge.reloaded()
        self.assertEqual(self.deaths(), [(P.DEATH, "died.")])

    def test_own_death_while_a_received_one_waits(self) -> None:
        self._look(12)
        self.bridge.on_server([P.DEATH, "B", ""])
        self._look(12)  # request written, Navi not called yet (a house: no way back)
        self._look(0)  # an enemy kills Link first: that is the received death, the request is cleared
        self.bridge.reloaded()
        self._look(12)
        self.assertEqual(self.game.ints[self.request], 0)
        self.assertEqual(self.deaths(), [])

    def test_off_by_default(self) -> None:
        bridge = Bridge(self.game, {}, "H", 1, ["A", "B"], lambda *f: self.out.append(f), say=lambda line: None)
        bridge.on_server([P.WELCOME, "1", "2", "A", "B"])
        bridge.on_server([P.DEATH, "B", ""])
        bridge.on_game({"map": self.map, "life": 0})
        bridge.reloaded()
        self.assertEqual(self.deaths(), [])
        self.assertIsNone(bridge.death_in)


class ThrottleTest(unittest.TestCase):
    def test_game_read_at_most_every_apply_every(self) -> None:
        from unittest import mock
        now = [100.0]
        reads: list[str] = []

        class Counting(FakeGame):
            def get_int(self, name):
                reads.append(name)
                return super().get_int(name)

        game = Counting({mw.RECEIVED_COUNTER: 0}, {})
        bridge = Bridge(game, {}, "H", 1, ["A", "B"], lambda *f: None, say=lambda line: None)
        bridge.on_server([P.WELCOME, "1", "2", "A", "B"])
        reads.clear()
        with mock.patch.object(_mw_longshot, "APPLY_EVERY", _APPLY_EVERY),                 mock.patch.object(_mw_longshot.time, "monotonic", lambda: now[0]):
            for _ in range(10):  # ten events in the same half second: one round of reads
                bridge.on_game({"event": False, "loading": False})
            self.assertEqual(reads, [mw.RECEIVED_COUNTER])
            now[0] += _APPLY_EVERY
            bridge.on_game({"event": False, "loading": False})
            self.assertEqual(len(reads), 2)
