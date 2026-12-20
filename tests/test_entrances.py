"""shuffle_dungeon_entrances: dungeon doors swapped, without ever sending an age where its rules cannot follow."""

import json
import os
import random
import struct
import unittest

from ootrr import entrances, multiworld, settings
from ootrr.fill import check, generate
from ootrr.formats import bphsc
from ootrr.patch import build_patch
from ootrr.rules import AGES
from ootrr.search import State
from ootrr.spoiler import build as build_spoiler, to_text
from ootrr.starting import resolve
from ootrr.world import World

DATA = entrances.dungeons()
CHILD_ONLY = ("Jabu Jabus Belly", "Bottom of the Well")  # doors
CHILD_DUNGEONS = CHILD_ONLY + ("Deku Tree",)
ADULT_ONLY = ("Forest Temple", "Fire Temple", "Water Temple", "Shadow Temple", "Ice Cavern",
              "Gerudo Proving Grounds")
# the child gets through the Shadow Temple's door (Nocturne of Shadow)
ADULT_DOORS = tuple(d for d in ADULT_ONLY if d != "Shadow Temple")
SEEDS = int(os.environ.get("OOTRR_TEST_SEEDS", "100")) // 5 or 1


def make_world(**values) -> World:
    return World(settings.build({"shuffle_dungeon_entrances": True, **values}))


class DataTest(unittest.TestCase):
    def test_entrance_rules_against_the_original_exits(self):
        # a door never asks for more than the original exit, and door + inside never for less: with random
        # inventories, (door and inside) => original => door
        world = World(settings.build())
        rng = random.Random(1)
        names = sorted({l.vanilla for l in world.locations.values()})
        events = sorted({e.name for e in world.events})
        for name, d in DATA.items():
            vanilla = next(x for x in world.regions[d["outside"]].exits if x.target == d["lobby"]).rule
            door = world.compiler.compile(d["door"])
            both = world.compiler.compile(entrances.exit_rule(name, name))
            for i in range(300):
                items = [x for x in names + events for _ in range(3) if rng.random() < (i % 10) / 9]
                state = State(world, items)
                for age in AGES:
                    original = state._check(vanilla, age)
                    # the Deku Tree's mouth, shut to adults in the original game, is opened by the shuffle
                    opened = age == "adult" and "adult_blockers" in d
                    self.assertTrue(opened or original or not state._check(both, age), (name, age))
                    self.assertTrue(not original or state._check(door, age), (name, age))

    def test_doors_only_let_their_ages_in(self):
        world = World(settings.build({"open_forest": "open"}))
        everything = [l.vanilla for l in world.locations.values()] * 4 + [e.name for e in world.events]
        state = State(world, everything)
        for name, d in DATA.items():
            rule = world.compiler.compile(d["door"])
            self.assertEqual({a for a in AGES if state._check(rule, a)}, entrances.door_ages(name), name)

    def test_draw_follows_ages(self):
        rng = random.Random(2)
        seen: dict[str, set[str]] = {name: set() for name in DATA}
        for _ in range(500):
            mapping = entrances.draw(rng)
            entrances.check_mapping(mapping)
            for entrance, dungeon in mapping.items():
                seen[entrance].add(dungeon)
            for entrance in CHILD_ONLY:
                self.assertNotIn(mapping[entrance], ADULT_ONLY)
                self.assertNotEqual(mapping[entrance], "Spirit Temple")
            for entrance in ADULT_DOORS:
                self.assertNotIn(mapping[entrance], CHILD_DUNGEONS + ("Spirit Temple",))
        # Jabu-Jabu: never an adult dungeon, but not always itself either
        self.assertEqual(seen["Jabu Jabus Belly"], {*CHILD_DUNGEONS, "Dodongos Cavern"})
        # its rocks go when an adult dungeon is behind
        self.assertEqual(seen["Deku Tree"], set(DATA) - {"Ice Cavern"})
        self.assertEqual(seen["Spirit Temple"], set(DATA) - {"Ice Cavern"})  # open to both ages
        # the Ice Cavern is useless to the child: only behind a door for adults
        self.assertEqual({e for e, dungeons in seen.items() if "Ice Cavern" in dungeons}, set(ADULT_DOORS))

    def test_deku_tree_rocks(self):
        rocks = DATA["Deku Tree"]["adult_blockers"]
        mapping = {name: name for name in DATA}
        for guest, removed in (("Deku Tree", False), ("Jabu Jabus Belly", False), ("Forest Temple", True),
                               ("Dodongos Cavern", True), ("Spirit Temple", True)):
            m = dict(mapping)
            m["Deku Tree"], m[guest] = guest, "Deku Tree"
            changes = entrances.actor_changes(m)
            for h in rocks:
                self.assertEqual(changes.get(h) == {"__delete": True}, removed, guest)
            for h in DATA["Deku Tree"]["adult_actors"]:
                self.assertEqual(int(h) in changes, removed, guest)
            self.assertEqual("Land_Kokiri_DekuTree_A_04" in entrances.pack_changes(m), removed, guest)
            self.assertEqual(bool(entrances.collision_removals(m)), removed, guest)
            if removed:  # every blocker loses its baked collision too
                (actors,) = entrances.collision_removals(m).values()
                self.assertLessEqual(set(rocks), set(actors))
            world = World(settings.build({"open_forest": "open"}))
            if all(entrances.compatible(e, d) for e, d in m.items()):
                world.set_entrances(m)
                self.assertEqual("Land_Kokiri_DekuTree_A_04" in world.pack_changes(), removed, guest)

    def test_mouth_flag_is_set_at_the_new_game(self):
        files = DATA["Deku Tree"]["adult_packs"]["Land_Kokiri_DekuTree_A_04"]
        (fields,) = files.values()
        flag = fields["OpendMouth_Adult"].split("?")[1]
        self.assertIs(World(settings.build()).start_flags()[flag], True)

    def test_wrong_mapping_refused(self):
        mapping = {name: name for name in DATA}
        mapping["Jabu Jabus Belly"], mapping["Shadow Temple"] = "Shadow Temple", "Jabu Jabus Belly"
        with self.assertRaises(ValueError):
            World(settings.build()).set_entrances(mapping)


class StaticCompoundTest(unittest.TestCase):
    """formats/bphsc on a small made-up file: two actors, three instances."""

    @staticmethod
    def sample() -> bytes:
        data = bytearray(0x200)
        data[:5] = b"Phive"
        struct.pack_into("<II", data, 0x10, 0x40, 0x80)
        struct.pack_into("<IIQ", data, 0x40, 0, 1, 111)
        struct.pack_into("<IIQ", data, 0x60, 2, 2, 222)
        for i in range(3):
            struct.pack_into("<4f3fI3fII12x", data, 0x100 + 64 * i, 0.0, 0.0, 0.0, 1.0, 1.0, 100.0 + i, 2.0, 0,
                             1.0, 1.0, 1.0, 0xFFFF0000 | i, 0x1234)
        return bytes(data)

    def test_remove_actors(self):
        data = self.sample()
        self.assertEqual(bphsc.links(data), {111: (0, 1), 222: (2, 2)})
        out = bphsc.remove_actors(data, [111])
        self.assertEqual(len(out), len(data))
        heights = [bphsc.translation(out, 0x100 + 64 * i)[1] for i in range(3)]
        self.assertEqual(heights, [100.0 - bphsc.SINK, 101.0 - bphsc.SINK, 102.0])
        changed = {i for i in range(len(data)) if data[i] != out[i]}
        self.assertLessEqual(changed, {0x114 + 64 * i + k for i in range(2) for k in range(4)})

    def test_unknown_actor_refused(self):
        with self.assertRaises(KeyError):
            bphsc.remove_actors(self.sample(), [333])


class GenerationTest(unittest.TestCase):
    def test_off_changes_nothing(self):
        result = generate(World(settings.build()), 1)
        self.assertEqual(result.entrances, {})

    def test_seeds(self):
        for values in ({}, {"open_forest": "open"}, {"starting_age": "adult"},
                       {"small_keys": "any_dungeon", "boss_keys": "random", "open_forest": "open"}):
            with self.subTest(values=values):
                moved = 0
                for seed in range(SEEDS):
                    # as the command line: adult start forces the open Door of Time and picks the spawn point
                    world = World(settings.build(resolve(settings.build(
                        {"shuffle_dungeon_entrances": True, **values}), seed)))
                    result = generate(world, seed)
                    self.assertEqual(check(world, result.placements), (True, []))
                    moved += sum(e != d for e, d in result.entrances.items())
                    state = State(world).sweep(result.placements)
                    for d in DATA.values():  # no age ever enters a dungeon whose rules are not made for it
                        reached = {a for a in AGES if d["lobby"] in state.reached[a]}
                        self.assertLessEqual(reached, set(d["ages"]), (seed, d["lobby"]))
                self.assertGreater(moved, 0)

    def test_fixed_rewards_stay_obtainable(self):
        # the Door of Time needs the Goron Ruby and Zora Sapphire: with fixed rewards, their dungeons (Dodongo's
        # Cavern, Jabu-Jabu) never go behind an adult door
        world = make_world()
        for seed in range(SEEDS):
            mapping = generate(world, seed).entrances
            for entrance in ADULT_ONLY:
                self.assertNotIn(mapping[entrance], ("Dodongos Cavern", "Jabu Jabus Belly"), seed)

    def test_same_seed_same_entrances(self):
        a = generate(make_world(open_forest="open"), 7)
        b = generate(make_world(open_forest="open"), 7)
        self.assertEqual((a.entrances, a.placements), (b.entrances, b.placements))

    def test_set_entrances_restores(self):
        world = make_world(open_forest="open")
        before = {n: [(x.target, x.rule_src) for x in r.exits] for n, r in world.regions.items()}
        generate(world, 3)
        world.set_entrances(None)
        self.assertEqual(before, {n: [(x.target, x.rule_src) for x in r.exits] for n, r in world.regions.items()})

    def test_blue_warps_go_back_to_the_entrance_used(self):
        names = list(DATA)
        vanilla = {n: n for n in names}
        self.assertEqual(entrances.script_changes(vanilla), {})
        swapped = {**vanilla, "Bottom of the Well": "Jabu Jabus Belly", "Jabu Jabus Belly": "Bottom of the Well"}
        changes = entrances.script_changes(swapped)
        [warp] = changes["returns"]  # Bottom of the Well has no blue warp
        self.assertEqual(warp["arrival"], DATA["Jabu Jabus Belly"]["warp"]["arrival"])
        self.assertEqual(warp["child"][:2], ["KakarikoVillage_Child", "Kakariko_WellSide"])
        self.assertNotIn("flags", warp)  # Jabu-Jabu still has to be fed, wherever Barinade was beaten
        [swallow] = changes["swallows"]
        self.assertEqual(swallow["to"][:2], [DATA["Bottom of the Well"]["to"]["NextBancParamNameChild"],
                                             DATA["Bottom of the Well"]["to"]["NextStartPosName"]])

    def test_patch_and_spoiler(self):
        world = make_world(open_forest="open")
        result = generate(world, 5)
        patch = build_patch(world, result, "0000000000")
        changes = patch["actor_changes"]
        moved = {e: d for e, d in result.entrances.items() if e != d}
        self.assertTrue(moved)
        for entrance, dungeon in moved.items():
            for h in DATA[entrance]["enter"]:
                self.assertEqual(changes[str(h)]["NextStartPosName"], DATA[dungeon]["to"]["NextStartPosName"])
                self.assertNotIn("FirstEventName", changes[str(h)])
            for h in DATA[dungeon]["leave"]:
                self.assertEqual(changes[str(h)]["NextStartPosName"], DATA[entrance]["back"]["NextStartPosName"])
        for entrance in set(DATA) - set(moved):
            for h in DATA[entrance]["enter"]:
                self.assertNotIn(str(h), changes)
        text = to_text(build_spoiler(world, result))
        self.assertIn("== Dungeon entrances", text)


class MultiworldTest(unittest.TestCase):
    def test_entrances_follow_the_file_and_the_player_data(self):
        values = settings.build({"shuffle_dungeon_entrances": True, "open_forest": "open"})
        players = [multiworld.Player("A", values), multiworld.Player("B", settings.build())]
        result = multiworld.generate(players, 11)
        self.assertTrue(result.entrances[0])
        self.assertEqual(result.entrances[1], {})
        loaded = multiworld.from_json(json.loads(json.dumps(multiworld.to_json(result))))
        self.assertEqual(loaded.entrances, result.entrances)
        self.assertEqual(multiworld.room_hash(loaded), multiworld.room_hash(result))
        data = multiworld.slot_from_json(json.loads(json.dumps(multiworld.slot_to_json(
            multiworld.slot_data(loaded, 0)))))
        self.assertEqual(data.entrances, result.entrances[0])
        changes = multiworld.slot_patch(data)["actor_changes"]
        for h, change in entrances.actor_changes(result.entrances[0]).items():
            self.assertEqual(changes[str(h)], change)


if __name__ == "__main__":
    unittest.main()
