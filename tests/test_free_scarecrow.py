"""free_scarecrow: Pierre appears as soon as the ocarina is out in one of his call areas (PC-built mod)."""

import unittest
from unittest.mock import patch

from ootrr import settings
from ootrr.fill import generate
from ootrr.formats import evfl
from ootrr.modbuild import ModBuilder
from ootrr.patch import build_patch
from ootrr.world import World


class FreeScarecrowTest(unittest.TestCase):
    def patch(self, values):
        world = World(settings.build(values))
        result = generate(world, 1)
        return build_patch(world, result, "TEST"), result.placements

    def test_patch(self):
        off, placed_off = self.patch({})
        on, placed_on = self.patch({"free_scarecrow": True})
        self.assertIs(off["free_scarecrow"], False)
        self.assertIs(on["free_scarecrow"], True)
        self.assertEqual(placed_off, placed_on)  # outside the logic

    def test_off_by_default(self):
        self.assertIs(settings.defaults()["free_scarecrow"], False)
        self.assertIs(ModBuilder.free_scarecrow, False)

    def test_scarecrow_query_uses_the_matching_appearance_event(self):
        builder = ModBuilder.__new__(ModBuilder)
        transitions = {spot: spot + 100 for spot in range(1, 17)}
        transitions[11] = 144  # Sacred Forest Meadow in the update's event flow.
        with patch.object(evfl, "entry_event", return_value=200), \
                patch.object(evfl, "switch_cases", return_value=transitions), \
                patch.object(evfl, "insert_flow", return_value=(b"patched", [])) as insert:
            builder._free_scarecrow(b"flow")

        nodes = insert.call_args.args[2]
        self.assertEqual(nodes[0]["cases"][0], "old")
        self.assertEqual(nodes[0]["cases"][11], {"event": 144})
        self.assertEqual(nodes[0]["cases"][16], {"event": 116})

    def test_switch_cases_reads_query_targets(self):
        data = bytearray(0x220)
        event_offset, table_offset = 0x100, 0x200
        data[event_offset + 8] = evfl.EV_SWITCH
        data[event_offset + 0x0A:event_offset + 0x0C] = (2).to_bytes(2, "little")
        data[table_offset:table_offset + 16] = (
            (11).to_bytes(4, "little") + (144).to_bytes(2, "little") + b"\0\0"
            + (12).to_bytes(4, "little") + (145).to_bytes(2, "little") + b"\0\0"
        )
        with patch.object(evfl, "_flowchart_full", return_value={"n_events": 1, "events": event_offset}), \
                patch.object(evfl, "_q", return_value=table_offset):
            self.assertEqual(evfl.switch_cases(bytes(data), 0), {11: 144, 12: 145})


if __name__ == "__main__":
    unittest.main()
