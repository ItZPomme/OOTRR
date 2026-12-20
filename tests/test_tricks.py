"""Setting tricks: rules that call trick(name), written in settings strings."""

import unittest

from ootrr import race, settings
from ootrr.rules import RuleError
from ootrr.search import State
from ootrr.world import World


class TricksTest(unittest.TestCase):
    def test_setting_is_a_sorted_set_of_known_names(self):
        built = settings.build({"tricks": "reverse_wasteland,botw_lensless,botw_lensless"})
        self.assertEqual(built["tricks"], "botw_lensless,reverse_wasteland")
        with self.assertRaises(settings.SettingsError):
            settings.build({"tricks": "nope"})

    def test_rule(self):
        for chosen, expected in (("", False), ("botw_lensless", True)):
            compiler = World(settings.build({"tricks": chosen})).compiler
            self.assertIs(compiler.compile("trick(botw_lensless)").constant, expected)
        with self.assertRaises(RuleError):
            compiler.compile("trick(nope)")

    def _from(self, region, trick):
        """Adult search without any item, started in `region`, with the Lens required and `trick` allowed."""
        state = State(World(settings.build({"tricks": trick, "logic_lens_required": True, "small_keys": "removed"})))
        state.reached["adult"] = {region}
        state.expand()
        return state

    def test_wasteland_tricks(self):
        for trick, start, target in (("lensless_wasteland", "Haunted Wasteland", "Desert Colossus"),
                                     ("reverse_wasteland", "Desert Colossus", "Haunted Wasteland")):
            self.assertNotIn(target, self._from(start, "").reached["adult"], trick)
            self.assertIn(target, self._from(start, trick).reached["adult"], trick)

    def test_botw_lensless(self):
        for trick, expected in (("", False), ("botw_lensless", True)):
            state = self._from("Bottom of the Well", trick)
            chest = state.world.locations["Bottom of the Well Red Rupee Chest 1"]
            self.assertIs(state.can_reach(chest), expected)

    def test_every_trick_is_used(self):
        world = World(settings.build({}))
        sources = [*world.compiler.helper_src.values(),
                   *(e.rule_src for r in world.regions.values() for e in r.exits)]
        for trick in settings.tricks():
            self.assertTrue(any(f"trick({trick})" in str(s) for s in sources), trick)

    def test_order_is_frozen(self):
        # settings strings hold a trick's rank: only append to data/tricks.json
        self.assertEqual(list(settings.tricks())[:4],
                         ["fewer_tunic_requirements", "lensless_wasteland", "reverse_wasteland", "botw_lensless"])

    def test_settings_string(self):
        values = {"tricks": "lensless_wasteland,botw_lensless", "start_with": "Item_Hookshot"}
        text = race.encode(values, 727557, "0123456789")
        self.assertEqual(race.decode(text), (settings.build(values), "727557"))
        with self.assertRaises(race.SettingsStringError):
            race.decode(text[:-2])


if __name__ == "__main__":
    unittest.main()
