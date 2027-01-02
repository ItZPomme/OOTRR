import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ootrr import settings as settings_mod  # noqa: E402
from ootrr.fill import Result  # noqa: E402
from ootrr.patch import build_patch  # noqa: E402
from ootrr.search import State  # noqa: E402
from ootrr.world import (
    CHILD_BRIDGE_FLAG,
    CHILD_BRIDGE_FLOW,
    CRATER_SHEIK_EXP,
    DARUNIA_JOY_DONE_EXP,
    FAIRY_PRICE_EVENTS,
    FAIRY_PRICE_FLAGS,
    FAIRY_GIVEN,
    GERUDO_CARD_EXP,
    GERUDO_NO_CARD_EXP,
    World,
)  # noqa: E402


class StoryGateTests(unittest.TestCase):
    def setUp(self):
        self.world = World(settings_mod.build())

    def test_gold_skulltula_token_skips_get_animation(self):
        from ootrr.world import TOKEN_SEEN_FLAG
        self.assertTrue(self.world.start_flags()[TOKEN_SEEN_FLAG])

    def can_access(self, location, age, items):
        state = State(self.world, items)
        return state._check(self.world.locations[location].rule, age)

    def test_sheik_locations_use_medallions(self):
        """As the runtime gates (world.PRELUDE_*, NOCTURNE_MEDALLIONS_EXP): with shuffled rewards a temple clear does
        not bring its medallion, and the game's own quest gates are replaced."""
        self.assertTrue(self.can_access("Sheik at Temple", "adult", ["Forest_Medallion"]))
        self.assertFalse(self.can_access("Sheik at Temple", "adult", ["Forest_Temple_Clear"]))

        medallions = ["Forest_Medallion", "Fire_Medallion", "Water_Medallion"]
        clears = ["Forest_Temple_Clear", "Fire_Temple_Clear", "Water_Temple_Clear"]
        self.assertTrue(self.can_access("Sheik in Kakariko", "adult", medallions))
        self.assertFalse(self.can_access("Sheik in Kakariko", "adult", clears))

    def test_light_arrow_cutscene_uses_shadow_and_spirit_medallions(self):
        temple_clears = ["Shadow_Temple_Clear", "Spirit_Temple_Clear"]
        medallions = ["Shadow_Medallion", "Spirit_Medallion"]
        self.assertFalse(self.can_access("ToT Light Arrows Cutscene", "adult", temple_clears))
        self.assertTrue(self.can_access("ToT Light Arrows Cutscene", "adult", medallions))

    def test_gerudo_guards_read_the_card(self):
        """The guards' alarm and capture scene read the card item; the carpenter rescue keeps the quest."""
        edits = self.world.logic_graph_edits()
        for module in ("GerudoFortress_Common_178b", "GerudoFortress_Level_Exterior_01_a401",
                       "MiniGame_HorsebackArchery_8380"):
            self.assertIn(module, edits)
        self.assertNotIn("GerudoFortress_Common_Level_CarpenterSet_01_e139", edits)
        archery = edits["MiniGame_HorsebackArchery_8380"]
        self.assertEqual([e["expression"] for e in archery], [GERUDO_NO_CARD_EXP, GERUDO_CARD_EXP])
        self.assertEqual(self.world.bool_exps()[GERUDO_CARD_EXP], [("Bool", "IsGet.Item_Token_Gerudo")])
        self.assertIn((174, "GameDataName", "SageOfSpirit_IsAfter_Step01_Exp", GERUDO_CARD_EXP),
                      self.world.event_strings()["SageOfSpirit"])
        self.assertIn("#4", self.world.event_skips()["Npc_Gerudo_006"])

    def test_sheik_in_crater_is_available_on_adult_arrival(self):
        self.assertFalse(self.can_access("Sheik in Crater", "child", []))
        self.assertTrue(self.can_access("Sheik in Crater", "adult", []))

    def test_sheik_in_crater_uses_the_game_trigger(self):
        """The map's own trigger (module _e63c) reads the expression; no gate in the arrival flows."""
        self.assertFalse(any("Crater" in entry for entry in self.world.event_entry_gates().get(
            "Dm_SY_BancChangeArrive", {})))
        edit = self.world.logic_graph_edits()["DeathMountainCrater_Adult_Prefab_e63c"]
        self.assertEqual(edit["expression"], CRATER_SHEIK_EXP)
        self.assertEqual(edit["expected_inputs"]["ChallengeStepName"], "EnterTemple")
        self.assertNotIn("DeathMountainCrater_Adult_Prefab_e63c", self.world.logic_patches())
        self.assertEqual(self.world.bool_exps()[CRATER_SHEIK_EXP], [
            ("Bool", "Sequence_IsChildhood"),
            ("NOT",),
            ("Bool", "HavePlayedEvent.Dm_MelodyGet_Fire"),
            ("NOT",),
            ("AND",),
        ])

    def test_diving_game_leaves_a_completed_sapphire_quest(self):
        from ootrr.modbuild import ModBuilder

        gate = self.world.event_entry_gates()["Get_StoneOfWater"]["StoneOfWater_ClearDivingGame"]
        nodes = ModBuilder._skip_gate_nodes(gate, ())
        self.assertEqual([n["set"]["GameDataName"] for n in nodes],
                         ["Get_StoneOfWater_IsAfter_Step06_Exp", "Get_StoneOfWater_IsCompleted_Exp"])
        self.assertEqual([n["cases"] for n in nodes], [{0: None, 1: 1}, {0: None, 1: "old"}])

    def test_darunia_joy_after_dodongo(self):
        """Saria's Song plays the reward scene until it has played, whatever the Goron Ruby quest step."""
        self.assertEqual(self.world.event_strings()["Get_StoneOfFire"], [
            (16, "GameDataName", "Get_StoneOfFire_IsAfter_SariaMelodyPlay_Exp", DARUNIA_JOY_DONE_EXP)])
        self.assertEqual(self.world.bool_exps()[DARUNIA_JOY_DONE_EXP], [("Bool", "HavePlayedEvent.Dm_Goron_0030")])
        gate = self.world.event_entry_gates()["Dm_Goron_0030"]["C11"]
        self.assertEqual(gate, {"condition": "Get_StoneOfFire_IsAfter_DodongoCavernOpne_Exp", "before": "164",
                                "skip_to": "47"})
        placements = {name: loc.vanilla for name, loc in self.world.locations.items()}
        patch = build_patch(self.world, Result(1, 1, placements), "test")
        self.assertEqual(patch["event_entry_gates"]["Dm_Goron_0030"]["C11"], gate)
        self.assertEqual(patch["event_strings"]["Get_StoneOfFire"],
                         [[16, "GameDataName", "Get_StoneOfFire_IsAfter_SariaMelodyPlay_Exp", DARUNIA_JOY_DONE_EXP]])

    def test_great_fairies_do_not_need_dins_fire(self):
        """The Triforce mark opens every fountain without Din's Fire, as the rules say."""
        edit = (3, "GameDataName", "IsGet.Item_DinFire", "UI_IsFinishChallengeMenuOpenEvent")
        self.assertEqual(self.world.event_strings()["TriForcePoint"], [edit])
        self.assertTrue(self.world.start_flags()[edit[3]])

    def test_dins_fountain_introduction_skipped(self):
        """skip_cutscenes=safe: the first Great Fairy counts as met, so her unskippable introduction never plays."""
        self.assertNotIn("GreatFairy_MeetFirst", self.world.start_flags())
        world = World(settings_mod.build({"skip_cutscenes": "safe"}))
        self.assertTrue(world.start_flags()["GreatFairy_MeetFirst"])

    def test_great_fairy_rewards_use_their_own_flags(self):
        """A fountain's "reward taken" test reads a flag of ours, not "Link owns the vanilla reward"."""
        import json
        gifts = json.loads((Path(__file__).resolve().parents[1] / "ootrr" / "data" / "gifts.json").read_text("utf-8"))
        flows = {steps[0][0] for name, steps in gifts["gifts"].items() if "Great Fairy" in name}
        self.assertEqual(len(FAIRY_GIVEN), 6)
        self.assertEqual(len({flag for flag, _, _ in FAIRY_GIVEN.values()}), 6)
        for flow, (flag, gives, questions) in FAIRY_GIVEN.items():
            self.assertEqual(gives, (flow, None))
            self.assertTrue(flag.startswith("OoTRR.Given.Fairy."))
            self.assertTrue(all(item.startswith("Item_") for item in questions.values()))
        self.assertEqual(flows, set(FAIRY_GIVEN))

    def test_cheap_great_fairies(self):
        """cheap_great_fairies: every fountain tests and takes 25 rupees, and the messages show 25."""
        self.assertNotIn("GreatFairy_Price1", self.world.start_flags())
        self.assertFalse(any(flow in self.world.event_ints() for flow in FAIRY_PRICE_EVENTS))
        world = World(settings_mod.build({"cheap_great_fairies": True}))
        flags, ints = world.start_flags(), world.event_ints()
        self.assertTrue(all(flags[name] == 25 for name in FAIRY_PRICE_FLAGS))
        self.assertEqual(len(FAIRY_PRICE_FLAGS), 6)
        for flow, (test, pay, price) in FAIRY_PRICE_EVENTS.items():
            self.assertEqual(ints[flow], [(test, "Value", price, 25), (pay, "Value", -price, -25)])

    def test_ocarina_checks_use_stones(self):
        """As the moat module (world.MOAT_OCARINA_*): the ocarina is there once Link owns the three stones."""
        stones = ["Kokiri_Emerald", "Goron_Ruby", "Zora_Sapphire"]
        clears = ["Deku_Tree_Clear", "Dodongos_Cavern_Clear", "Jabu_Jabus_Belly_Clear"]
        for location in ("HF Ocarina of Time Item", "Song from Ocarina of Time"):
            self.assertTrue(self.can_access(location, "child", stones), location)
            self.assertFalse(self.can_access(location, "child", clears), location)

        event_names = {event.name for event in self.world.events}
        self.assertTrue(set(clears) <= event_names)

    def test_child_market_bridge_stays_down(self):
        self.assertFalse(self.world.start_flags()[CHILD_BRIDGE_FLAG])
        self.assertEqual(self.world.event_bools()[CHILD_BRIDGE_FLOW], [(30, "Value", True, False)])
        placements = {name: loc.vanilla for name, loc in self.world.locations.items()}
        patch = build_patch(self.world, Result(1, 1, placements), "test")
        self.assertEqual(patch["event_bools"][CHILD_BRIDGE_FLOW], [[30, "Value", True, False]])


if __name__ == "__main__":
    unittest.main()
