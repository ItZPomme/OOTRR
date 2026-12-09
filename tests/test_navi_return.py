"""Way back asked by Navi (World.navi_return): one question per dungeon, one per age outside."""

from __future__ import annotations

import unittest

from ootrr import settings
from ootrr.modbuild import ModBuilder
from ootrr.world import ADULT_MAP_FLAG, NIGHT_FLAG, GAME_DUNGEONS, World


class NaviReturnTest(unittest.TestCase):
    def test_every_dungeon_has_its_entrance(self):
        edit = World(settings.build({})).ainb_edits()["navi_return"]
        self.assertLessEqual(set(GAME_DUNGEONS.values()), set(edit["dungeons"]))
        # entry points of WarpEvent: 14, one unusable (the Deku Tree showed nothing on it), one question outside
        self.assertLessEqual(len(edit["dungeons"]) + 1, 14 - 1)
        maps = list(edit["dungeons"]) + [m for maps in edit["outside"].values() for m in maps]
        self.assertEqual(len(maps), len(set(maps)))

    def test_starting_points(self):
        points = World(settings.build({})).navi_return()["points"]
        self.assertEqual(points["child"], ["KokiriForest_Child", "ReturnFromDreamWorld"])
        self.assertEqual(points["adult"], ["Market_Adult", "LightPrelude"])

    def test_texts(self):
        for texts in ModBuilder.RETURN_TEXTS.values():
            self.assertEqual(set(texts), {"dungeon", "outside", "menu", *ModBuilder.RETURN_LABELS})

    def test_reward_pages_cover_every_boss(self):
        world = World(settings.build({}))
        builder = ModBuilder.__new__(ModBuilder)
        builder.boss_rewards = {l.name: l.vanilla for l in world.reward_locations()}
        pages = builder._reward_pages()
        self.assertEqual([len(p) for p in pages], [3, 3, 3])
        self.assertEqual(dict(line for page in pages for line in page), builder.boss_rewards)

    def test_return_clears_only_active_well_fight(self):
        builder = ModBuilder.__new__(ModBuilder)
        nodes = [
            {"query": "choice", "cases": {0: 1, 1: 2, 2: None}},
            {"action": "EventReserveBancChange", "next": None},
            {"query": "age", "cases": {0: 3, 1: 4}},
            {"action": "EventReserveBancChange", "next": None},
            {"action": "EventReserveBancChange", "next": None},
        ]
        builder._guard_well_returns(nodes, (b"query", 1), (b"boss", 2), (b"reset", 3))
        self.assertIsNone(nodes[0]["cases"][2])
        for warp, guard in ((1, nodes[0]["cases"][0]), (3, nodes[2]["cases"][0]),
                            (4, nodes[2]["cases"][1])):
            for state in ("step04", "BeforeBossRoom", "step03", "step05", "Complete"):
                for defeated in (False, True):
                    index = guard
                    while "query" in nodes[index]:
                        query = nodes[index]
                        name = query["set"]["GameDataName"]
                        if name == "Step_SubEvent_GetStormSong":
                            answer = int(state != query["set"]["Value"])
                        else:
                            self.assertEqual(name, "BottomOfTheWell_Level_Room_06_Boss_Defeat")
                            answer = int(not defeated)
                        index = query["cases"][answer]
                    if state not in ("step04", "BeforeBossRoom"):
                        self.assertEqual(index, warp, state)
                    else:
                        self.assertEqual(nodes[index]["action"], "EventExecuteProgressChallengeStep")
                        self.assertEqual(nodes[index].get("set", {}).get("StepName"),
                                         "step05" if defeated else None)
                        self.assertEqual(nodes[index]["next"], warp)

    def test_adult_map_and_night(self):
        for options in ({}, {"skip_child_zelda": "on", "starting_age": "adult"}):
            flags = World(settings.build(options)).start_flags()
            self.assertTrue(flags[ADULT_MAP_FLAG])
            self.assertTrue(flags[NIGHT_FLAG])


if __name__ == "__main__":
    unittest.main()
