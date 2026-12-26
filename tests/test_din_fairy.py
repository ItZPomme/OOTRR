"""skip_cutscenes=safe: the appearance of Din's fairy, which the game does not let the player skip, is not played."""

import os
import unittest
from pathlib import Path

from ootrr.formats.evfl import _flowchart_full
from ootrr.modbuild import ModBuilder, ZsCodec
from ootrr.tools.events import event_line

ROMFS = os.environ.get("OOTRR_ROMFS")


class DinFairyTest(unittest.TestCase):
    @unittest.skipUnless(ROMFS, "OOTRR_ROMFS not set")
    def test_appearance_replaced(self):
        romfs = Path(ROMFS)
        flow = ZsCodec(romfs).decompress(romfs / "Event" / "EventFlow" / f"{ModBuilder.DIN_FAIRY_FLOW}.bfevfl.zs")
        new, _ = ModBuilder._skip_din_appearance(ModBuilder, flow)

        def reached(data: bytes) -> list[str]:
            todo, seen, lines = [_entry(data, "FirstTime_Din"), _entry(data, "VisitedNoAbility_Din")], set(), []
            while todo:
                i = todo.pop()
                if i < _flowchart_full(data)["n_events"] and i not in seen:
                    seen.add(i)
                    line, nxt = event_line(data, i)
                    lines.append(line)
                    todo += nxt
            return lines

        def calls(data: bytes) -> int:
            return sum(ModBuilder.DIN_APPEARANCE_CALL in line for line in reached(data))

        self.assertEqual((calls(flow), calls(new)), (1, 0))
        self.assertTrue(any("(ce fichier):Dm_FairyFountain_Din " in line for line in reached(new)))


def _entry(data: bytes, name: str) -> int:
    from ootrr.formats.evfl import entry_event

    return entry_event(data, name)


if __name__ == "__main__":
    unittest.main()
