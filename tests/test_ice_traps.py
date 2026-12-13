"""ice_traps: trap chests in the item pool (PC-built mod)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ootrr import ap_logic, settings as settings_mod  # noqa: E402
from ootrr.fill import generate  # noqa: E402
from ootrr.modbuild import ICE_TRAP_ACTOR, ICE_TRAP_LOGIC, _add_ice_trap, _remove_ice_trap  # noqa: E402
from ootrr.patch import ICE_TRAP_CHEST, build_patch, chest_changes  # noqa: E402
from ootrr.world import CHILD_CONDITION_PARAM, ICE_TRAP, ICE_TRAP_LEVELS, World  # noqa: E402


class IceTrapTests(unittest.TestCase):
    def seed(self, mode):
        world = World(settings_mod.build({"ice_traps": mode}))
        return world, generate(world, 3)

    def traps(self, result):
        return [loc for loc, item in result.placements.items() if item == ICE_TRAP]

    def test_modes(self):
        counts = {}
        for mode in ("off", "normal", *ICE_TRAP_LEVELS):
            world, result = self.seed(mode)
            traps = self.traps(result)
            counts[mode] = len(traps)
            self.assertTrue(all(world.locations[name].trap_ok for name in traps), mode)
            self.assertEqual(len(world.pool()), len(world.shuffled_locations()), mode)
        most = counts["ice_age"]
        self.assertEqual((counts["off"], counts["normal"]), (0, 6))
        self.assertGreater(most, 6)
        for mode, level in ICE_TRAP_LEVELS.items():
            self.assertEqual(counts[mode], max(6, round(most * level)), mode)

    def test_patch(self):
        world, result = self.seed("ice_age")
        changes = chest_changes(build_patch(world, result, "x"))
        for name, loc in world.locations.items():
            if not (loc.shuffle and loc.trap_ok):
                continue
            item = result.placements[name]
            for h in loc.hashes:
                if item != ICE_TRAP:
                    self.assertNotIn(ICE_TRAP_CHEST, changes.get(h, {}), name)
                elif loc.trap:
                    self.assertNotIn(h, changes, name)  # the game's own trap chest is left as it is
                else:
                    self.assertEqual(changes[h], {ICE_TRAP_CHEST: True}, name)

    def test_logic_group(self):
        chest = {"Hash": 1234, "Gyaml": ICE_TRAP_ACTOR, "Translate": [1.0, 2.0, 3.0], "Rotate": [0.0, 1.0, 0.0]}
        root = {"Actors": [chest]}
        _add_ice_trap(root, chest)
        event = root["Actors"][1]
        self.assertEqual(event["Dynamic"], {"RequestEventName": "TrapTreasureBoxOpen"})
        self.assertEqual(event["Translate"], [1.0, 6.0, 3.0])
        self.assertEqual(event["Links"][0]["Dst"], 1234)
        group = root["AiGroups"][0]
        self.assertEqual(group["Logic"], ICE_TRAP_LOGIC)
        self.assertEqual([r["Reference"] for r in group["References"]], [1234, event["Hash"]])
        self.assertEqual(root["SimultaneousGroups"], [[1234, event["Hash"]]])

    def test_trap_logic_removed(self):
        chest = {"Hash": 1234, "Gyaml": ICE_TRAP_ACTOR, "Translate": [1.0, 2.0, 3.0]}
        root = {"Actors": [chest]}
        _add_ice_trap(root, chest)  # a group of its own, as in Ganon's Castle
        _remove_ice_trap(root, chest)
        self.assertEqual(root["Actors"], [chest])
        self.assertEqual((root["AiGroups"], root["SimultaneousGroups"]), ([], []))
        _add_ice_trap(root, chest)  # inside a room's group, as in the Gerudo Training Ground
        root["AiGroups"][0]["Logic"] = "Logic/Room.ain"
        root["AiGroups"][0]["References"].append({"Id": "Other", "Reference": 99})
        _remove_ice_trap(root, chest)
        self.assertEqual(root["AiGroups"][0]["References"], [{"Id": "Other", "Reference": 99}])

    def test_child_can_freeze(self):
        for mode, frozen in (("off", None), ("normal", True)):
            changes = World(settings_mod.build({"ice_traps": mode})).pack_changes().get("Player_Child", {})
            self.assertEqual(changes.get(CHILD_CONDITION_PARAM, {}).get("IsEnableFrozen"), frozen, mode)

    def test_archipelago_option(self):
        specs = {spec["name"]: spec for spec in ap_logic.option_specs()}
        self.assertEqual(specs["ice_traps"]["default"], "normal")
        self.assertEqual(ap_logic.resolve_settings({"ice_traps": "ice_age"}, 1)["ice_traps"], "ice_age")


if __name__ == "__main__":
    unittest.main()
