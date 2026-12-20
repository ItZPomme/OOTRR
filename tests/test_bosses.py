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
        deku = before[0]["Deku Tree Queen Gohma Heart"][0]
        morpha = world.locations["Morpha"]
        self.assertEqual(morpha.region, deku)
        self.assertIn(morpha, world.regions[deku].locations)
        self.assertIn("Boomerang", morpha.rule_src)
        self.assertEqual({e.name: e.region for e in world.events}["Water_Temple_Clear"], deku)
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

    def test_off_by_default_and_not_built(self):
        self.assertEqual(fill.generate(World(settings.defaults()), 1).bosses, {})
        self.assertEqual(settings.unsupported_by_patcher(settings.build({"shuffle_bosses": True})),
                         ["shuffle_bosses=True"])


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

    def test_only_the_listed_pairs(self):
        boss_rooms.check({"Deku Tree": "Water Temple", "Fire Temple": "Fire Temple"})
        boss_rooms.check({"Deku Tree": "Water Temple", "Water Temple": "Deku Tree"})
        self.assertEqual(len(boss_rooms.flags({"Deku Tree": "Water Temple", "Water Temple": "Deku Tree"})), 2)
        boss_rooms.check({"Fire Temple": "Water Temple", "Water Temple": "Fire Temple"})
        with self.assertRaises(ValueError):
            boss_rooms.check({"Spirit Temple": "Water Temple"})
        with self.assertRaises(ValueError):
            boss_rooms.check({"Deku Tree": "Jabu Jabus Belly"})


if __name__ == "__main__":
    unittest.main()
