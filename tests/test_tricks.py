"""Setting tricks: rules that call trick(name), written in settings strings."""

import unittest

from ootrr import race, settings
from ootrr.rules import RuleError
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
