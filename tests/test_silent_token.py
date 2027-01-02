import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ootrr.modbuild import (  # noqa: E402
    persistent_skulltula_death_table,
    silent_token_death_table,
)


class SilentTokenTests(unittest.TestCase):
    def test_silent_pickup_keeps_the_token_respawn_field(self):
        table = {
            "CellList": {
                "PickedUp___Data": {
                    "IsSetRespawnFlagToFalse": True,
                    "IsWaitForSignal": True,
                },
            }
        }

        result = silent_token_death_table(table)

        cell = result["CellList"]["PickedUp___Data"]
        self.assertTrue(cell["IsSetRespawnFlagToFalse"])
        self.assertNotIn("IsWaitForSignal", cell)
        self.assertTrue(cell["IsEmitDeathEffect"])

    def test_silent_pickup_rejects_missing_token_respawn_field(self):
        table = {"CellList": {"PickedUp___Data": {"IsWaitForSignal": True}}}

        with self.assertRaisesRegex(ValueError, "no longer clears its respawn flag"):
            silent_token_death_table(table)

    def test_gold_skulltula_death_clears_its_game_data_respawn_flag(self):
        table = {
            "CellList": {
                "LifeDepleted___Data": {
                    "IsSetGmdRespawnFlagToFalse": False,
                    "DeathProcedureType": 3594736239,
                },
            }
        }

        result = persistent_skulltula_death_table(table)

        cell = result["CellList"]["LifeDepleted___Data"]
        self.assertTrue(cell["IsSetGmdRespawnFlagToFalse"])
        self.assertEqual(cell["DeathProcedureType"], 3594736239)

    def test_gold_skulltula_death_rejects_unexpected_flag_value(self):
        table = {"CellList": {"LifeDepleted___Data": {"IsSetGmdRespawnFlagToFalse": True}}}

        with self.assertRaisesRegex(ValueError, "no longer leaves its respawn flag set"):
            persistent_skulltula_death_table(table)


if __name__ == "__main__":
    unittest.main()
