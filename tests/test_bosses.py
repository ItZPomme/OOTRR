"""shuffle_bosses: boss rooms traded between dungeons, each boss beatable by the age that gets to its door."""

import os
import unittest

from ootrr import boss_rooms, bosses, fill, settings, spoiler
from ootrr.search import State
from ootrr.world import World

SEEDS = max(int(os.environ.get("OOTRR_TEST_SEEDS", "100")) // 4, 20)


def world_of(**values) -> World:
    return World(settings.build({"shuffle_bosses": True, **values}))


class BossShuffle(unittest.TestCase):
    def test_draw_keeps_the_given_dungeons(self):
        import random
        for seed in range(50):
            mapping = bosses.draw(random.Random(seed), ["Fire Temple"])
            bosses.check_mapping(mapping)
            self.assertEqual(mapping["Fire Temple"], "Fire Temple")

    def test_set_bosses_moves_and_restores(self):
        world = world_of()
        def snapshot():
            return ({n: (l.region, l.rule_src) for n, l in world.locations.items()},
                    {e.name: (e.region, e.rule_src) for e in world.events})
        before = snapshot()
        swap = {d: d for d in bosses.bosses()}
        swap["Deku Tree"], swap["Water Temple"] = "Water Temple", "Deku Tree"
        world.set_bosses(swap)
        # a dungeon keeps its heart, reward and clear event whichever boss waits behind its door; the boss only
        # adds its fight (player, 2026-12-20)
        gohma = world.locations["Queen Gohma"]
        self.assertEqual(gohma.region, before[0]["Queen Gohma"][0])
        self.assertIn("Boomerang", gohma.rule_src)  # Morpha's fight
        morpha = world.locations["Morpha"]
        self.assertEqual(morpha.region, before[0]["Morpha"][0])
        self.assertIn("Slingshot", morpha.rule_src)  # Gohma's fight
        self.assertEqual({e.name: e.region for e in world.events}["Water_Temple_Clear"], before[1]["Water_Temple_Clear"][0])
        world.set_bosses(None)
        self.assertEqual(snapshot(), before)
        self.assertEqual(sum(len(r.locations) for r in world.regions.values()), len(world.locations))

    def _check(self, world, seed):
        result = fill.generate(world, seed)
        bosses.check_mapping(result.bosses)
        self.assertTrue(State(world).sweep(result.placements).beaten())
        state = State(world).sweep(result.placements)
        for body in bosses.bosses().values():
            for name in body["locations"]:
                self.assertTrue(state.can_reach(world.locations[name]), (seed, name, result.bosses))
        return result

    def test_seeds(self):
        for values in ({}, {"shuffle_dungeon_entrances": True}):
            world = world_of(**values)
            moved = {door: set() for door in bosses.bosses()}
            for seed in range(SEEDS):
                for door, guest in self._check(world, seed).bosses.items():
                    moved[door].add(guest)
            # adult-only bosses never sit where only a child can go, and the other way round
            if not values:
                self.assertFalse(moved["Deku Tree"] & {"Fire Temple", "Spirit Temple"}, moved["Deku Tree"])
                self.assertNotIn("Jabu Jabus Belly", moved["Fire Temple"])
                self.assertGreater(len(moved["Deku Tree"]), 1)

    def test_spoiler_lists_the_bosses(self):
        world = world_of()
        result = fill.generate(world, 3)
        text = spoiler.to_text(spoiler.build(world, result))
        self.assertIn("== Bosses (dungeon -> boss behind its boss door) ==", text)

    def test_jabu_keeps_his_fish_with_moved_bosses(self):
        from ootrr.world import JABU_FED_EXP, KING_ZORA_MOVED_EXP
        world = World(settings.build({}))
        module = "ZoraFountain_Child_Prefab_41c4"
        self.assertNotIn(module, world.logic_graph_edits())
        world.moved_bosses = True
        self.assertIn(module, world.logic_graph_edits())
        self.assertIn(JABU_FED_EXP, world.bool_exps())
        self.assertNotIn(KING_ZORA_MOVED_EXP, world.bool_exps())

    def test_off_by_default(self):
        self.assertEqual(fill.generate(World(settings.defaults()), 1).bosses, {})

    def test_built_with_the_seeds_bosses(self):
        from ootrr.patch import build_patch
        self.assertEqual(settings.unsupported_by_patcher(settings.build({"shuffle_bosses": True})), [])
        world = world_of()
        result = fill.generate(world, 3)
        patch = build_patch(world, result, "0" * 10)
        self.assertEqual(patch["bosses"], result.bosses)
        self.assertTrue(any(door != guest for door, guest in result.bosses.items()))
        boss_rooms.check(patch["bosses"])
        # the heart on the ground of the boss's room holds the item of the door's dungeon
        hearts = {name: b["locations"][0] for name, b in bosses.bosses().items()}
        chests = {c["location"]: c for c in patch["chests"]}
        for door, guest in result.bosses.items():
            self.assertEqual(chests[hearts[door]]["hashes"], world.locations[hearts[guest]].hashes)
            self.assertEqual(chests[hearts[door]]["item"], result.placements[hearts[door]])
        every = [h for c in patch["chests"] for h in c["hashes"]]
        self.assertEqual(len(every), len(set(every)))
        self.assertIn("ZoraFountain_Child_Prefab_41c4", patch["logic_graph_edits"])


class BossRooms(unittest.TestCase):
    """The game side (data/boss_rooms.json): the arithmetic and what can be built; the files need a RomFS."""

    def test_the_boss_door_lands_on_the_arena_door(self):
        door = boss_rooms.data()["rooms"]["Deku Tree"]["frame"]
        boss = boss_rooms.data()["rooms"]["Water Temple"]["frame"]
        self.assertEqual([round(v, 6) for v in boss_rooms.moved(boss["pos"], boss, door)], door["pos"])
        # one step into Morpha's room (-Z) is one step into the Deku arena (+X)
        step = [boss["pos"][0], boss["pos"][1], boss["pos"][2] - 1]
        self.assertEqual([round(v, 6) for v in boss_rooms.moved(step, boss, door)],
                         [door["pos"][0] + 1, door["pos"][1], door["pos"][2]])

    def test_exit_goes_where_the_door_dungeon_ends(self):
        from ootrr import entrances
        ends = boss_rooms.destinations("Deku Tree", [])
        self.assertEqual(ends["child"], ("KokiriForest_Child", "FrontDekuTree"))
        self.assertEqual(ends["adult"], ("KokiriForest_Adult", "FrontDekuTree"))
        moved = entrances.script_changes({"Dodongos Cavern": "Deku Tree", "Deku Tree": "Dodongos Cavern"})["returns"]
        self.assertEqual(boss_rooms.destinations("Deku Tree", moved), {
            "child": ("DeathMountainTrail_Child", "MountainTrail_DodongoCavernSide"),
            "adult": ("DeathMountainTrail_Adult", "MountainTrail_DodongoCavernSide")})
        self.assertEqual(boss_rooms.destinations("Water Temple", moved)["adult"],
                         ("HyruleField_Adult", "WaterSerenade"))

    def test_only_what_is_behind_the_door_is_the_room(self):
        room = boss_rooms.data()["rooms"]["Jabu Jabus Belly"]
        at = lambda name, z: {"Gyaml": name, "Translate": [41.9, 104.0, z]}
        self.assertTrue(boss_rooms._behind(room, at("Land_InsideJabu_Jabu_Heart_A_01", -112.0)))
        self.assertTrue(boss_rooms._behind(room, at("Land_InsideJabu_Jabu_RoomBoss_A_01", -90.0)))
        self.assertFalse(boss_rooms._behind(room, at("Land_InsideJabu_Jabu_Ceiling_A_41", -65.0)))

    def test_only_the_listed_pairs(self):
        boss_rooms.check({"Deku Tree": "Water Temple", "Fire Temple": "Fire Temple"})
        boss_rooms.check({"Deku Tree": "Water Temple", "Water Temple": "Deku Tree"})
        self.assertEqual(len(boss_rooms.flags({"Deku Tree": "Water Temple", "Water Temple": "Deku Tree"})), 4)  # visited, and quest done
        boss_rooms.check({"Fire Temple": "Water Temple", "Water Temple": "Fire Temple"})
        boss_rooms.check({"Spirit Temple": "Water Temple", "Water Temple": "Spirit Temple"})
        boss_rooms.check({"Deku Tree": "Jabu Jabus Belly", "Jabu Jabus Belly": "Deku Tree"})
        self.assertEqual(boss_rooms.bool_exps({"Jabu Jabus Belly": "Deku Tree"}), {})  # only a guest needs them
        for guest in ("Jabu Jabus Belly", "Spirit Temple"):
            mapping = {"Deku Tree": guest}
            for names in boss_rooms.logic_patches(mapping).values():
                self.assertEqual(set(names.values()), set(boss_rooms.bool_exps(mapping)))
                self.assertTrue(all(len(old) == len(new) for old, new in names.items()))
        with self.assertRaises(ValueError):  # a dungeon without a room in the data
            boss_rooms.check({"Deku Tree": "Ganons Castle"})
        for name, room in boss_rooms.data()["rooms"].items():  # every room names what its exit needs
            self.assertIn("exit", room, name)
            self.assertIn("after_boss", room, name)

    def test_boss_quests_do_not_keep_warping_refused(self):
        lock = "Work/Game/GameSafetySetting/Common_DisableWarp.game__GameSafetySetting.gyml"
        fight = "Work/Game/GameSafetySetting/SageOfForest_Step06.game__GameSafetySetting.gyml"
        rows = [{"Steps": [{"Name": "Ready", "ReplaceGameSafetySetting": lock},
                           {"Name": "Step06", "ReplaceGameSafetySetting": fight},
                           {"Name": "Step09", "ReplaceGameSafetySetting": lock}]}]
        self.assertEqual(boss_rooms.open_warps(rows), 1)
        self.assertEqual([s["ReplaceGameSafetySetting"] for s in rows[0]["Steps"]], [lock, fight, ""])
        self.assertEqual((rows[0]["Steps"][2]["IsMiniGame"], rows[0]["Steps"][2]["IsBossBattle"]), (False, False))


if __name__ == "__main__":
    unittest.main()
