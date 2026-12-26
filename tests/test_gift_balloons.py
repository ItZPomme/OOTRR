"""Navi's balloon of a shuffled gift is not replaced by a balloon of the game."""

import os
import unittest
from pathlib import Path

from ootrr.formats.evfl import find_action_events, following_action
from ootrr.modbuild import ModBuilder, ZsCodec

ROMFS = os.environ.get("OOTRR_ROMFS")


class GiftBalloonTest(unittest.TestCase):
    @unittest.skipUnless(ROMFS, "OOTRR_ROMFS not set")
    def test_only_dins_fountain_has_a_later_balloon(self):
        romfs = Path(ROMFS)
        flow = ZsCodec(romfs).decompress(romfs / "Event" / "EventFlow" / "TriForcePoint.bfevfl.zs")
        later = set()
        for scene, parents in ModBuilder.GIFT_PARENTS.items():
            if "TriForcePoint" not in parents:
                continue
            for step in find_action_events(flow, "EventSystemActor", "EventTransition", "EventName", scene):
                if following_action(flow, step, "Npc_Navi", "EventNaviRequestBallonMessage") is not None:
                    later.add(scene)
        self.assertEqual(later, {"Dm_FairyFountain_Din"})


if __name__ == "__main__":
    unittest.main()
