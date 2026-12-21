"""Pre-completed dungeons (setting precompleted_dungeons, ootrr/precompleted.py)."""

import unittest

from ootrr import hints, multiworld as mw, precompleted, settings
from ootrr.fill import check, generate
from ootrr.patch import build_patch
from ootrr.search import State
from ootrr.starting import resolve
from ootrr.world import World

SEEDS = range(1, 6)
WATER_QUEST = "#1443521711"


def world_for(values: dict, seed: int = 1) -> World:
    return World(settings.build(resolve(settings.build(values), seed)))


def world_with(dungeons: list[str], values: dict | None = None) -> World:
    names = precompleted.dungeons()
    mask = sum(1 << names.index(d) for d in dungeons)
    return World(settings.build({**(values or {}), "precompleted_dungeons": str(len(dungeons)),
                                 "precompleted_mask": mask}))


class ResolveTest(unittest.TestCase):
    def test_count_and_seed(self):
        for count in range(9):
            for seed in SEEDS:
                s = resolve(settings.build({"precompleted_dungeons": str(count)}), seed)
                self.assertEqual(len(precompleted.chosen(s)), count)
                self.assertEqual(s, resolve(settings.build({"precompleted_dungeons": str(count)}), seed))
        draws = {tuple(precompleted.chosen(resolve(settings.build({"precompleted_dungeons": "2"}), seed)))
                 for seed in range(30)}
        self.assertGreater(len(draws), 5)  # the seed picks the dungeons

    def test_random_count(self):
        counts = {len(precompleted.chosen(resolve(settings.build({"precompleted_dungeons": "random"}), seed)))
                  for seed in range(60)}
        self.assertTrue(counts <= set(range(9)))
        self.assertGreater(len(counts), 4)

    def test_off(self):
        s = resolve(settings.build({}), 1)
        self.assertEqual(s["precompleted_mask"], 0)
        self.assertEqual(World(settings.build(s)).precompleted, [])
        # a stale mask is cleared when the setting is off
        s = resolve(settings.build({"precompleted_mask": 255}), 1)
        self.assertEqual(s["precompleted_mask"], 0)

    def test_data(self):
        world = World(settings.build({}))
        for name, body in precompleted.data().items():
            self.assertEqual(world.locations[body["boss"]].kind, "reward", name)
            self.assertEqual(world.locations[body["boss"]].dungeon, name)
        self.assertEqual(len(precompleted.dungeons()), 8)


class WorldTest(unittest.TestCase):
    def test_rewards_and_events_at_start(self):
        world = world_with(["Deku Tree", "Water Temple"])
        self.assertIn("Queen Gohma", world.start_location_names())
        self.assertIn("Morpha", world.start_location_names())
        self.assertEqual(world.locations["Morpha"].region, World.ROOT)
        root_events = {e.name for e in world.regions[World.ROOT].events}
        self.assertTrue({"Deku_Tree_Clear", "Water_Temple_Clear"} <= root_events)
        self.assertEqual(sum(e.name == "Deku_Tree_Clear" for e in world.events), 1)
        self.assertIn("Item_Medal_Water", world.start_items())

    def test_given_things_ask_for_no_boss_key(self):
        """The reward and the clear events are given at the start: the dungeon and its vanilla boss key may well be
        out of reach (behind another entrance)."""
        world = world_for({"precompleted_dungeons": "8"})
        state = State(world, [])
        for dungeon in world.precompleted:
            body = precompleted.data()[dungeon]
            self.assertTrue(state.can_reach(world.locations[body["boss"]]), dungeon)
            for event in body.get("events", []):
                self.assertEqual({e.rule_src for e in world.events if e.name == event}, {"True"}, event)

    def test_water_temple_world_changes(self):
        world = world_with(["Water Temple"])
        flags = world.start_flags()
        self.assertEqual(flags[WATER_QUEST], "Complete")
        self.assertIs(flags["HavePlayedEvent.Dm_LakeHrl_0020"], True)
        changes = world.actor_changes()
        for h in precompleted.data()["Water Temple"]["present"]:  # King Zora's ice, Zora's Fountain ice
            self.assertIs(changes[h]["Presence"]["IsNegation"], False)
        steps = world.event_strings()["SageOfWater"]
        self.assertIn((272, "StepName", "Step05", "Complete"), steps)
        self.assertNotIn(WATER_QUEST, World(settings.build({})).start_flags())
        self.assertNotIn("SageOfWater", World(settings.build({})).event_strings())

    def test_deku_tree_opens_the_forest_exit(self):
        world = world_with(["Deku Tree"])
        self.assertIs(world.start_flags()["KokiriForest_Npc_Kokiri_007_Child_Blocker_00"], False)
        self.assertIn(6882168009719929077, world.removed_actors())
        self.assertEqual(world_with(["Deku Tree"], {"open_forest": "open"}).removed_actors().count(6882168009719929077), 1)

    def test_dungeon_items_leave_the_pool(self):
        values = {"small_keys": "any_dungeon", "boss_keys": "any_dungeon", "maps_compasses": "shuffle"}
        plain = [item for item, _ in World(settings.build(values)).pool()]
        world = world_with(["Forest Temple"], values)
        pool = [item for item, _ in world.pool()]
        self.assertEqual(len(pool), len(plain))
        self.assertFalse([i for i in pool if i.endswith("ForestTemple")])
        self.assertTrue([i for i in plain if i.endswith("ForestTemple")])
        self.assertFalse([d for _, d in world.pool() if d == "Forest Temple"])


    def test_shuffled_keys_owned(self):
        world = world_with(["Forest Temple"], {"small_keys": "own_dungeon", "boss_keys": "random"})
        flags = world.start_flags()
        kd = world.key_dungeons["Forest Temple"]
        counters = {k: v for k, v in flags.items() if kd.game in k and ("Key" in k)}
        self.assertTrue(counters, flags)
        self.assertIn(True, counters.values())  # boss key
        self.assertTrue(any(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in counters.values()))
        rules = " ".join(l.rule_src for l in world.locations.values())
        self.assertNotIn("Small_Key_Forest_Temple", rules)
        self.assertNotIn("Boss_Key_Forest_Temple", rules)
        # vanilla keys: nothing given, the key chests keep their keys
        self.assertFalse([k for k in world_with(["Forest Temple"]).start_flags()
                          if "ForestTemple" in k and "Key" in k])


class GenerationTest(unittest.TestCase):
    PRESETS = [
        {},
        {"shuffle_rewards": "shuffled", "small_keys": "own_dungeon", "boss_keys": "any_dungeon",
         "maps_compasses": "shuffle"},
        {"small_keys": "random", "boss_keys": "random", "key_locations": "ground", "shuffle_skulltulas": "all",
         "shuffle_songs": "random"},
        {"starting_age": "adult", "shuffle_dungeon_entrances": True, "open_forest": "open"},
    ]

    def assert_precompleted_seed(self, world: World, result) -> None:
        self.assertTrue(world.precompleted)
        beaten, unreachable = check(world, result.placements)
        self.assertTrue(beaten)
        self.assertEqual(unreachable, [])
        for loc in world.precompleted_locations():
            if not loc.shuffle:
                continue  # vanilla content (e.g. unshuffled Gold Skulltula tokens), not a check of the seed
            item = result.placements[loc.name]
            self.assertFalse(world.is_progression(item), (loc.name, item))
        given = set(world.start_items(result.placements))
        for dungeon in world.precompleted:
            self.assertIn(result.placements[precompleted.data()[dungeon]["boss"]], given)

    def test_all_eight(self):
        for values in self.PRESETS:
            for seed in SEEDS:
                with self.subTest(values=values, seed=seed):
                    world = world_for({**values, "precompleted_dungeons": "8"}, seed)
                    self.assertEqual(len(world.precompleted), 8)
                    self.assert_precompleted_seed(world, generate(world, seed))

    def test_some(self):
        for values in self.PRESETS:
            for seed in SEEDS:
                with self.subTest(values=values, seed=seed):
                    world = world_for({**values, "precompleted_dungeons": "3"}, seed)
                    self.assert_precompleted_seed(world, generate(world, seed))

    def test_foolish_hints_skip_precompleted_dungeons(self):
        for seed in SEEDS:
            world = world_for({"hints": "items_foolish", "precompleted_dungeons": "4"}, seed)
            result = generate(world, seed)
            stones = build_patch(world, result, "X")["hints"]["stones"]
            done = {hints.DUNGEON_AREAS.get(d, d) for d in world.precompleted}
            for h in stones.values():
                self.assertNotIn(h["area"], done, h)

    def test_multiworld_refused(self):
        players = [mw.Player("A", settings.build({"precompleted_dungeons": "2"})), mw.Player("B", settings.build({}))]
        with self.assertRaises(ValueError):
            mw.build_worlds(players)


if __name__ == "__main__":
    unittest.main()
