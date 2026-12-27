"""Grotto swap (ootrr/grottos.py): rooms rotate and each room leads back to the mouth it was entered from."""

import json
import random
import unittest

from ootrr import grottos, multiworld, settings
from ootrr.fill import generate, prefill
from ootrr.search import State
from ootrr.world import BREAKABLE_SETTINGS, World


def _hole(n: int) -> list[dict]:
    """A grotto's actors, hashes n*10+i."""
    def anchor(i: int, name: str) -> dict:
        return {"Hash": n * 10 + i, "Gyaml": "DestinationAnchor", "Name": name}

    def actor(i: int, event: str, links: tuple[int, ...]) -> dict:
        return {"Hash": n * 10 + i, "Gyaml": "EventRequestActor", "Translate": [0, 0, -n],
                "Dynamic": {"RequestEventName": event}, "Links": [{"Dst": n * 10 + j} for j in links]}

    return [anchor(1, "HidingHole_FieldEntranceGo"), anchor(2, "HidingHole_HoleEntrance"),
            {"Hash": n * 10 + 3, "Gyaml": grottos.LEAF}, anchor(4, "HidingHole_FieldExitGo"),
            anchor(5, "HidingHole_HoleExit"), actor(8, grottos.ENTRY, (1, 2, 3)), actor(9, "HidingHole_Exit_01", (4, 5, 3))]


class GrottoSwapTest(unittest.TestCase):
    def test_rooms_rotate_and_lead_back(self):
        changes = grottos.rotate(_hole(1) + _hole(2) + _hole(3))
        links = {h: [l["Dst"] for l in c["__links"]] for h, c in changes.items()}
        self.assertEqual(links[18], [11, 22, 23])  # mouth 1: its camera, room and leaf of hole 2
        self.assertEqual(links[29], [24, 15, 23])  # way out of room 2: its camera and leaf, mouth 1
        self.assertEqual(links[38], [31, 12, 13])
        self.assertEqual(links[19], [14, 35, 13])

    def test_entry_without_leaf_takes_the_nearest_way_out(self):
        actors = _hole(1) + _hole(2)
        for actor in actors:
            if actor["Hash"] == 28:
                actor["Links"] = [l for l in actor["Links"] if l["Dst"] != 23]
            if actor["Hash"] == 29:
                actor["Dynamic"]["RequestEventName"] = "HidingHole_Exit_02"
        self.assertEqual([(e["Hash"], x["Hash"]) for e, x, _ in grottos._holes(actors)], [(18, 19), (28, 29)])
        links = {h: [l["Dst"] for l in c["__links"]] for h, c in grottos.rotate(actors).items()}
        self.assertEqual(links[18], [11, 22, 13])  # no leaf to take over: hole 1's stays
        self.assertEqual(links[28], [21, 12])

    def test_pair_spec(self):
        self.assertEqual(grottos.parse_pair("LostWood:1=KokiriForest:2"), [("LostWood", 1), ("KokiriForest", 2)])
        for bad in ("LostWood=KokiriForest", "LostWood:0=KokiriForest:1", "LostWood:1"):
            with self.assertRaises(ValueError):
                grottos.parse_pair(bad)

    def test_one_grotto_stays(self):
        self.assertEqual(grottos.rotate(_hole(1)), {})


class GrottoShuffleTest(unittest.TestCase):
    """The grotto regions (data/grottos.json) and the shuffle_grottos setting."""

    @classmethod
    def setUpClass(cls):
        everything = {s: True if settings.SETTINGS[s][1] is bool else "all" for s in BREAKABLE_SETTINGS.values()}
        cls.values = {"shuffle_grottos": True, "shuffle_skulltulas": "all", "shuffle_scrubs": True, **everything}

    def checks(self, world):
        return [l for l in world.locations.values() if l.region.startswith("Grotto: ")]

    def test_data(self):
        world = World(settings.build(self.values))
        self.assertEqual(len(self.checks(world)), 65)
        for name, hole in grottos.holes().items():
            targets = [e.target for e in world.regions[hole["region"]].exits]
            self.assertEqual(targets.count(grottos.room_region(name)), 1)

    def test_draw_keeps_ages(self):
        for seed in range(20):
            grottos.check_mapping(grottos.draw(random.Random(seed)))

    def test_every_room_reachable_at_home_and_restored(self):
        world = World(settings.build(self.values))
        graph = lambda: {n: [(e.target, e.rule_src) for e in r.exits] for n, r in world.regions.items()}
        before = graph()
        state = State(world, [item for item, _ in world.pool()])
        state.sweep({l.name: l.vanilla for l in world.locations.values()})
        self.assertEqual([l.name for l in self.checks(world) if not state.can_reach(l)], [])
        mapping = grottos.draw(random.Random(2))
        world.set_grottos(mapping)
        swapped = graph()
        self.assertNotEqual(swapped, before)
        world.set_entrances(None)  # must keep the swap
        self.assertEqual(graph(), swapped)
        world.set_grottos(None)
        self.assertEqual(graph(), before)

    def test_seeds(self):
        for seed in range(3):
            result = generate(World(settings.build(self.values)), seed)
            grottos.check_mapping(result.grottos)
            self.assertEqual(result.unreachable, [])
        self.assertEqual(generate(World(settings.build()), 1).grottos, {})

    def test_replay_with_the_drawn_rooms(self):
        """Archipelago's Universal Tracker: prefill takes the mapping instead of drawing one."""
        world = World(settings.build(self.values))
        mapping = grottos.draw(random.Random(5))
        prefill(world, random.Random(1), grottos=mapping)
        self.assertEqual(world.grottos, mapping)

    def test_multiworld(self):
        players = [multiworld.Player("A", settings.build({"shuffle_grottos": True})),
                   multiworld.Player("B", settings.build())]
        result = multiworld.generate(players, 3)
        grottos.check_mapping(result.grottos[0])
        self.assertEqual(result.grottos[1], {})
        loaded = multiworld.from_json(json.loads(json.dumps(multiworld.to_json(result))))
        self.assertEqual(loaded.grottos, result.grottos)
        self.assertEqual(multiworld.room_hash(loaded), multiworld.room_hash(result))
        data = multiworld.slot_from_json(json.loads(json.dumps(multiworld.slot_to_json(
            multiworld.slot_data(loaded, 0, hints=False)))))
        self.assertEqual(data.grottos, result.grottos[0])
        self.assertEqual(multiworld.slot_patch(data)["grottos"], result.grottos[0])
        self.assertEqual(multiworld.slot_patch(loaded, 1)["grottos"], {})


if __name__ == "__main__":
    unittest.main()
