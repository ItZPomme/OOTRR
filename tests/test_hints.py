"""Hints (ootrr.hints): gossip stones and Ganondorf, solo and multiworld."""

import unittest
from collections import Counter

from ootrr import hints, multiworld as mw, settings
from ootrr.fill import generate
from ootrr.patch import build_patch
from ootrr.spoiler import hint_lines, required_items, playthrough
from ootrr.world import World

SEEDS = range(1, 6)


class SoloHintsTest(unittest.TestCase):
    def setUp(self):
        self.world = World(settings.build({"hints": "items"}))

    def test_off_by_default(self):
        world = World(settings.build({}))
        self.assertNotIn("hints", build_patch(world, generate(world, 1), "X"))

    def test_stones_and_ganon(self):
        for seed in SEEDS:
            result = generate(self.world, seed)
            patch = build_patch(self.world, result, "X")
            stones = patch["hints"]["stones"]
            self.assertEqual(set(stones), set(hints.STONES))
            counts = Counter(repr(h) for h in stones.values())
            self.assertEqual(len(counts), hints.HINT_COUNT)
            self.assertTrue(all(n >= hints.STONES_PER_HINT for n in counts.values()), counts)
            areas = {}
            for stone, h in stones.items():
                areas.setdefault(repr(h), []).append(hints.stone_area(stone))
            self.assertTrue(all(len(set(a)) == len(a) for a in areas.values()), areas)
            spots = {(hints.area_of(self.world.locations[l]), i) for l, i in result.placements.items()}
            for h in stones.values():
                self.assertIsNone(h["player"])
                self.assertIn((h["area"], h["item"]), spots)
                self.assertTrue(hints.is_major(self.world, h["item"]), h)
                self.assertNotEqual(h["item"], hints.LIGHT_ARROWS)
                self.assertIn(h["area"], hints.AREAS)
            arrows = [l for l, i in result.placements.items() if i == hints.LIGHT_ARROWS]
            ganon = patch["hints"]["ganon"]
            self.assertEqual(ganon["area"], hints.area_of(self.world.locations[arrows[0]]))

    def test_way_of_the_hero_first(self):
        for seed in SEEDS:
            result = generate(self.world, seed)
            hinted = {(h["area"], h["item"]) for h in hints.solo(self.world, result)["stones"].values()}
            required = [(hints.area_of(self.world.locations[l]), i)
                        for l, i in required_items(self.world, result, playthrough(self.world, result))
                        if hints.is_major(self.world, i) and i != hints.LIGHT_ARROWS
                        and hints._hintable(self.world, l)]
            if len(set(required)) <= hints.HINT_COUNT:
                self.assertLessEqual(set(required), hinted, seed)

    def test_same_seed_same_hints(self):
        result = generate(self.world, 3)
        self.assertEqual(hints.solo(self.world, result), hints.solo(self.world, result))

    def test_spoiler_lines(self):
        result = generate(self.world, 2)
        lines = hint_lines(hints.solo(self.world, result))
        self.assertEqual(lines[0]["where"], "Ganondorf")
        self.assertEqual(len(lines), 1 + len(hints.STONES))


class FoolishHintsTest(unittest.TestCase):
    def setUp(self):
        self.world = World(settings.build({"hints": "items_foolish"}))

    def test_foolish_areas_hide_nothing_useful(self):
        from ootrr.multiworld import MultiState

        seen = 0
        for seed in SEEDS:
            result = generate(self.world, seed)
            stones = hints.solo(self.world, result)["stones"]
            foolish = {h["area"] for h in stones.values() if h.get("foolish")}
            self.assertLessEqual(len(foolish), hints.FOOLISH_COUNT)
            self.assertLessEqual(len({repr(h) for h in stones.values()}), hints.HINT_COUNT)
            self.assertEqual(set(stones), set(hints.STONES))
            places = dict(result.placements)
            for key in foolish:
                names = [n for n in places if n in self.world.locations
                         and hints.area_of(self.world.locations[n]) == key]
                for n in names:
                    self.assertFalse(places[n] == hints.LIGHT_ARROWS or hints.is_major(self.world, places[n]), (key, n))
                rest = [{n: (0, i) for n, i in places.items() if n not in names}]
                state = MultiState([self.world], [(0, i) for i in result.starting_items]).sweep(rest)
                self.assertTrue(state.beaten(), (seed, key))
                seen += 1
            for h in stones.values():  # the item hints are still true
                if not h.get("foolish"):
                    self.assertTrue(hints.is_major(self.world, h["item"]))
        self.assertGreater(seen, 0)

    def test_texts(self):
        h = {"item": None, "area": "water_temple", "player": None, "foolish": True}
        self.assertEqual(hints.plain_text(h, ""), "They say that plundering the Water Temple is a foolish choice.")
        self.assertIn("Temple de l'Eau", "".join(t for t, _ in hints.segments(h, "", True)))
        self.assertEqual("".join(t for t, _ in hints.wrap(hints.segments(h, ""))).replace("\n", " "),
                         hints.plain_text(h, ""))

    def test_items_mode_has_none(self):
        world = World(settings.build({"hints": "items"}))
        stones = hints.solo(world, generate(world, 1))["stones"]
        self.assertFalse(any(h.get("foolish") for h in stones.values()))


class DealTest(unittest.TestCase):
    def test_small_pools(self):
        import random
        for n in range(1, hints.HINT_COUNT + 1):
            out = hints.deal(list(range(n)), random.Random(n))
            self.assertEqual(set(out), set(hints.STONES))
            counts = Counter(out.values())
            self.assertEqual(set(counts), set(range(n)))
            self.assertLessEqual(max(counts.values()) - min(counts.values()), 1)


class MultiworldHintsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.players = [mw.Player("Pomme", settings.build({"hints": "items"})), mw.Player("Bot", settings.build({}))]
        cls.result = mw.generate(cls.players, 7)

    def test_own_items_only(self):
        data = mw.slot_data(self.result, 0)
        where = {}
        for k, places in enumerate(self.result.placements):
            for loc, (owner, item) in places.items():
                if owner == 0:
                    world = World(self.players[k].settings)
                    where.setdefault((item, hints.area_of(world.locations[loc]), k), True)
        names = [p.name for p in self.players]
        for h in list(data.hints["stones"].values()) + [data.hints["ganon"]]:
            k = names.index(h["player"]) if h["player"] else 0
            self.assertIn((h["item"], h["area"], k), where, h)
        self.assertTrue(any(h["player"] == "Bot" for h in data.hints["stones"].values()))

    def test_no_hints_asked(self):
        self.assertIsNone(mw.slot_data(self.result, 1).hints)
        self.assertNotIn("hints", mw.slot_patch(self.result, 1))

    def test_slot_file_keeps_hints(self):
        data = mw.slot_data(self.result, 0)
        back = mw.slot_from_json(mw.slot_to_json(data))
        self.assertEqual(back.hints, data.hints)
        self.assertEqual(mw.slot_patch(back)["hints"], data.hints)


class TextTest(unittest.TestCase):
    def test_wrap(self):
        hint = {"item": "Item_Hookshot", "area": "gerudo_training_ground", "player": "Bartholomew"}
        for french in (False, True):
            for ganon in (False, True):
                pieces = hints.segments(hint, "Lance-pierre des fées", french, ganon)
                wrapped = hints.wrap(pieces)
                text = "".join(t for t, _ in wrapped)
                self.assertEqual(text.replace("\n", " "), "".join(t for t, _ in pieces))
                self.assertTrue(all(len(line) <= 56 for line in text.split("\n")), text)
                self.assertTrue(all(not t.startswith((" ", "\n")) for t, high in wrapped if high), wrapped)
                self.assertIn(("Bartholomew's" if not french else "Bartholomew", True), wrapped)

    def test_article(self):
        hint = {"item": "x", "area": "fire_temple", "player": None}
        self.assertEqual(hints.plain_text(hint, "Hookshot"), "They say that the Hookshot can be found in the Fire Temple.")
        self.assertTrue(hints.plain_text(hint, "Din's Fire").startswith("They say that Din's Fire "))


if __name__ == "__main__":
    unittest.main()
