"""Archipelago support (ootrr/ap_logic.py, apworld/ootrr_remake, tools.build_apworld), without Archipelago.

The generation itself needs Archipelago: set OOTRR_AP_DIR to an Archipelago install (the folder of
ArchipelagoGenerate.exe) to run `GenerateTest`, which installs the built .apworld into its custom_worlds."""

from __future__ import annotations

import json
import os
import random
import subprocess
import tempfile
import unittest
import zipfile
from collections import Counter
from pathlib import Path

from ootrr import ap_logic, fill, settings
from ootrr.rules import AGES
from ootrr.search import State
from ootrr.tools import build_apworld
from ootrr.world import World

SEEDS = range(max(2, int(os.environ.get("OOTRR_TEST_SEEDS", "100")) // 10))


class TableTest(unittest.TestCase):
    def test_every_name_has_an_id(self):
        table = ap_logic.load_table()
        actors, locations = ap_logic.all_names()
        self.assertEqual([loc for loc in locations if loc not in table.location_ids], [])
        self.assertEqual(sorted({table.name(a) for a in actors} - set(table.item_ids)), [])

    def test_ids_are_unique_and_in_range(self):
        table = ap_logic.load_table()
        items, locations = list(table.item_ids.values()), list(table.location_ids.values())
        self.assertEqual(len(set(items)), len(items))
        self.assertEqual(len(set(locations)), len(locations))
        self.assertTrue(all(ap_logic.ITEM_ID_BASE < i < ap_logic.LOCATION_ID_BASE for i in items))
        self.assertTrue(all(ap_logic.LOCATION_ID_BASE < i < 2 ** 53 for i in locations))

    def test_names_lead_back_to_an_actor(self):
        table = ap_logic.load_table()
        for name in table.item_ids:
            self.assertEqual(table.name(table.actor(name)), name)
        self.assertEqual(table.actor("Goron Tunic"), "Armor_Adult_Goron")

    def test_assign_ids_keeps_given_ids(self):
        raw = json.loads((Path(ap_logic.DATA_DIR) / ap_logic.TABLE_FILE).read_text(encoding="utf-8"))
        before = dict(raw["location_ids"])
        del raw["location_ids"]["KF Kokiri Sword Chest"]
        added = ap_logic.assign_ids(raw)
        self.assertEqual(added, ["KF Kokiri Sword Chest"])
        self.assertGreater(raw["location_ids"]["KF Kokiri Sword Chest"], max(before.values()))
        self.assertTrue(all(raw["location_ids"][k] == v for k, v in before.items() if k != "KF Kokiri Sword Chest"))


class OptionsTest(unittest.TestCase):
    def test_yaml_template(self):
        """Every option once, at its default, under the game's section (checked in Archipelago 0.6.8: generates
        unchanged, and with edited values)."""
        text = ap_logic.yaml_template()
        lines = text.splitlines()
        self.assertIn(f"game: {ap_logic.GAME}", lines)
        self.assertIn(f"{ap_logic.GAME}:", lines)
        for spec in ap_logic.option_specs():
            value = spec["default"]
            value = "true" if value is True else "false" if value is False else str(value)
            self.assertEqual(lines.count(f"  {spec['name']}: {value}"), 1, spec["name"])
        self.assertFalse([line for line in lines if "\t" in line])
        try:
            import yaml
        except ImportError:
            return
        data = yaml.safe_load(text)
        self.assertEqual(set(data[ap_logic.GAME]), {s["name"] for s in ap_logic.option_specs()})

    def test_specs(self):
        specs = ap_logic.option_specs()
        names = {s["name"] for s in specs}
        self.assertTrue(set(ap_logic.NOT_OPTIONS) <= set(settings.SETTINGS))
        self.assertFalse(names & set(ap_logic.NOT_OPTIONS))
        for spec in specs:
            with self.subTest(spec["name"]):
                if spec["kind"] == "choice":
                    self.assertIn(spec["default"], spec["choices"])
                    self.assertTrue(all(str(c).isidentifier() or str(c).isdigit() for c in spec["choices"]))
                elif spec["kind"] == "range":
                    lo, hi = spec["range"]
                    self.assertTrue(lo <= spec["default"] <= hi)

    def test_resolve(self):
        resolved = ap_logic.resolve_settings({"starting_age": "random"}, 7, accessibility_full=False)
        self.assertTrue(resolved["free_time_travel"])
        self.assertEqual(resolved["accessibility"], "beatable")
        self.assertIn(resolved["starting_age"], ("child", "adult"))
        with self.assertRaises(settings.SettingsError):
            ap_logic.resolve_settings({"bridge": "stones", "bridge_count": 5}, 1)


class InventoryTest(unittest.TestCase):
    """`ap_logic.apply` keeps the same logic counters as `World.collect`, items taken away included."""

    def test_same_counters_as_world_collect(self):
        world = World(settings.build({"small_keys": "any_dungeon", "bridge": "hearts", "bridge_count": 10}))
        levels = ap_logic.Levels(world)
        names = [item for item, _ in world.pool()] + [ev.name for ev in world.events]
        rng = random.Random(1)
        for _ in range(30):
            items = rng.sample(names, rng.randrange(1, len(names)))
            counter: Counter = Counter()
            for item in items:
                ap_logic.apply(world, levels, counter, item, 1)
            removed = rng.sample(items, len(items) // 3)
            for item in removed:
                ap_logic.apply(world, levels, counter, item, -1)
            expected: Counter = Counter()
            for item in items:
                if item in removed:
                    removed.remove(item)
                    continue
                world.collect(expected, item)
            got = {k[len(ap_logic.FULL):]: v for k, v in counter.items() if k.startswith(ap_logic.FULL)}
            self.assertEqual(got, {k: v for k, v in expected.items() if v})


class RegionModelTest(unittest.TestCase):
    """The APWorld's regions (one per region and age, exits checked with `ap_logic.RuleState`) reach what
    `search.State` reaches, for the same inventory (free time travel: both ages use everything)."""

    def _ap_reached(self, world: World, counter: Counter) -> dict[str, set[str]]:
        inventory = ap_logic.RuleState(counter)
        reached = {}
        for age in AGES:
            seen, stack = {world.ROOT}, [world.ROOT]
            while stack:
                for ex in world.regions[stack.pop()].exits:
                    if ex.target not in seen and ex.rule(inventory, age):
                        seen.add(ex.target)
                        stack.append(ex.target)
            reached[age] = seen
        return reached

    def test_same_reach(self):
        for overrides in ({}, {"shuffle_dungeon_entrances": True, "small_keys": "any_dungeon"}):
            world = World(ap_logic.resolve_settings(overrides, 3))
            for attempt in range(fill.ENTRANCE_ATTEMPTS):  # an entrance draw may fit no reward order: draw again
                try:
                    _, _, pool = fill.prefill(world, random.Random(attempt))
                    break
                except fill.FillError:
                    continue
            levels = ap_logic.Levels(world)
            rng = random.Random(5)
            for seed in SEEDS:
                with self.subTest(overrides=overrides, seed=seed):
                    items = rng.sample(pool, rng.randrange(len(pool)))
                    counter: Counter = Counter()
                    for item in items:
                        ap_logic.apply(world, levels, counter, item, 1)
                    state = State(world, items)
                    state.expand()
                    self.assertEqual(self._ap_reached(world, counter), state.reached)


class BuildTest(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = build_apworld.build(Path(tmp) / "ootrr_remake.apworld")
            with zipfile.ZipFile(out) as zf:
                order = zf.namelist()
                names = set(order)
                manifest = json.loads(zf.read("ootrr_remake/archipelago.json"))
            self.assertIn("ootrr_remake/__init__.py", names)
            self.assertIn("ootrr_remake/ootrr_core/data/archipelago.json", names)
            self.assertIn("ootrr_remake/ootrr_core/data/world/chests.json", names)
            # the client: the mod builder, the bridge, the libraries Archipelago does not ship
            for name in ("client.py", "ootrr_core/modbuild.py", "ootrr_core/ap_play.py", "ootrr_core/formats/zs.py",
                         "ootrr_core/tools/mw_longshot.py", "ootrr_core/tools/events.py",
                         "ootrr_core/assets/archipelago/logo_mesh.bin"):
                self.assertIn(f"ootrr_remake/{name}", names)
            self.assertTrue([n for n in names if n.startswith("ootrr_remake/lib/zstandard-")])
            self.assertFalse([n for n in names if n.endswith(".pyc") or "/tools/" in n and "app" in n.rsplit("/", 1)[1]])
            # Archipelago reads the first archipelago.json: the manifest, not the id table
            self.assertEqual(next(n for n in order if n.endswith("archipelago.json")), "ootrr_remake/archipelago.json")
            self.assertEqual(manifest["game"], ap_logic.GAME)


class ApSlotTest(unittest.TestCase):
    """A `.apootrr` file (as the APWorld writes it) becomes multiworld player data, and its mod patch is built."""

    def _raw(self) -> dict:
        from ootrr import multiworld

        overrides = {"shuffle_skulltulas": "all"}
        world = World(ap_logic.resolve_settings(overrides, 9))
        result = fill.generate(world, 9)
        remote = [name for name in sorted(result.placements)
                  if world.locations[name].shuffle and multiworld.remote_kind(world.locations[name])]
        placements = {}
        for name, actor in result.placements.items():
            if not world.locations[name].shuffle:
                continue
            placements[name] = {"item": actor}
        placements[remote[0]] = {"slot": 2, "player": "Bob", "item": "Grappling Hook%@/x", "game": "Other",
                                 "classification": 1}
        placements[remote[1]] = {"slot": 3, "player": "Carol", "item": "Hookshot", "game": ap_logic.GAME,
                                 "classification": 1, "actor": "Item_Hookshot"}
        return {"format": 1, "game": ap_logic.GAME, "ootrr_version": "test", "seed_name": "123", "slot": 1,
                "player_name": "Alice", "players": {"1": "Alice", "2": "Bob", "3": "Carol"},
                "settings": world.settings, "seed": 9, "entrances": {},
                "placements": placements,
                "fixed": {n: a for n, a in result.placements.items() if not world.locations[n].shuffle},
                "incoming": [[2, "Item_Hookshot"]]}, remote

    def test_slot_data_and_patch(self):
        from ootrr import ap_slot, multiworld

        raw, remote = self._raw()
        slot = ap_slot.from_json(raw)
        data = slot.data
        self.assertEqual(data.names, ["Alice", "Bob", "Carol"])
        self.assertEqual(data.slot, 0)
        self.assertEqual(data.placements[remote[0]], (1, "Grappling Hook x"))
        self.assertEqual(data.placements[remote[1]], (2, "Item_Hookshot"))
        self.assertEqual(list(slot.foreign), [remote[0]])
        self.assertEqual(data.incoming, [(1, "Item_Hookshot")])
        patch = multiworld.slot_patch(data)
        owners = {c["location"]: c["remote"]["owner"] for c in patch["chests"] if c.get("remote")}
        self.assertEqual(owners, {remote[0]: 1, remote[1]: 2})
        self.assertEqual(sorted(patch["multiworld"]["locations"].values()), sorted(remote[:2]))

    def test_refuses_other_formats(self):
        from ootrr import ap_slot

        raw, _ = self._raw()
        with self.assertRaises(ValueError):
            ap_slot.from_json(dict(raw, format=2))
        with self.assertRaises(ValueError):
            ap_slot.from_json(dict(raw, game="Other"))


@unittest.skipUnless(os.environ.get("OOTRR_AP_DIR"), "OOTRR_AP_DIR (an Archipelago install) not set")
class GenerateTest(unittest.TestCase):
    """Generates with Archipelago itself: one OoTRR player with many shuffled locations, one with the defaults, then
    checks both worlds with `multiworld.check`."""

    def test_generate(self):
        from ootrr import multiworld

        ap = Path(os.environ["OOTRR_AP_DIR"])
        build_apworld.build(ap / "custom_worlds" / "ootrr_remake.apworld")
        game = ap_logic.GAME
        heavy = {"shuffle_songs": "shuffle", "shuffle_rewards": "shuffled", "small_keys": "any_dungeon",
                 "boss_keys": "any_dungeon", "shuffle_skulltulas": "all", "shuffle_scrubs": True,
                 "shuffle_ocarinas": True, "maps_compasses": "shuffle", "shuffle_dungeon_entrances": True}
        with tempfile.TemporaryDirectory() as tmp:
            players, out = Path(tmp) / "players", Path(tmp) / "out"
            players.mkdir()
            for name, options in (("Alice", {}), ("Bob", heavy)):
                (players / f"{name}.yaml").write_text(json.dumps({"name": name, "game": game, game: options}),
                                                      encoding="utf-8")
            result = subprocess.run([str(ap / "ArchipelagoGenerate.exe"), "--seed", "1", "--player_files_path",
                                     str(players), "--outputpath", str(out)],
                                    cwd=ap, capture_output=True, text=True, input="\n", timeout=900)
            archives = list(out.glob("*.zip"))
            self.assertTrue(archives, result.stdout[-2000:] + result.stderr[-2000:])
            with zipfile.ZipFile(archives[0]) as zf:
                datas = [json.loads(zf.read(n)) for n in sorted(zf.namelist()) if n.endswith(".apootrr")]
        table = ap_logic.load_table()
        names = [d["player_name"] for d in datas]
        worlds, places = [], []
        for k, data in enumerate(datas):
            world = World(data["settings"])
            if data["entrances"]:
                world.set_entrances(data["entrances"])
            placed = {loc: (k, actor) for loc, actor in data["fixed"].items()}
            for loc, value in data["placements"].items():
                if "player" in value:
                    placed[loc] = (names.index(value["player"]), table.actor(value["item"]))
                    self.assertIsNotNone(multiworld.remote_kind(world.locations[loc]), loc)
                else:
                    placed[loc] = (k, value["item"])
            worlds.append(world)
            places.append(placed)
        beaten, unreachable = multiworld.check(worlds, places)
        self.assertTrue(beaten)
        self.assertEqual(unreachable, [[], []])


if __name__ == "__main__":
    unittest.main()
