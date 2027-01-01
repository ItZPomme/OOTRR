import os
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ootrr import settings as settings_mod  # noqa: E402
from ootrr.fill import Result, generate  # noqa: E402
from ootrr.formats.byml import F64, I64, U32, U64, HashDict, read_byml, write_byml  # noqa: E402
from ootrr.patch import BOMB_ITEM_PREFIX, build_patch, chest_changes, pot_changes, progressive_chains  # noqa: E402
from ootrr.rules import RuleCompiler, RuleError  # noqa: E402
from ootrr.search import State, is_beatable  # noqa: E402
from ootrr.spoiler import build as build_spoiler  # noqa: E402
from ootrr.world import (ADULT_MAP_FLAG, FIELD_BGM_RANGE_END, NIGHT_FLAG, ROLLING_GORON_FLAGS,  # noqa: E402
                         SARIA_HOUSE_STOP_SEEN, World)
from seed_pool import submit_cases  # noqa: E402

N_SEEDS = int(os.environ.get("OOTRR_TEST_SEEDS", "100"))

PRESETS = {
    "jeu d'origine": {},
    "sans monocle": {"logic_lens_required": False},
    "ganon seulement": {"accessibility": "beatable"},
    "forêt ouverte": {"open_forest": "open", "open_door_of_time": True, "bridge": "medallions"},
    "cartes mélangées": {"maps_compasses": "shuffle"},
    "cartes au départ": {"maps_compasses": "start_with"},
    "cartes retirées": {"maps_compasses": "removed"},
    "sans cinématiques": {"skip_cutscenes": "safe", "maps_compasses": "start_with"},
    "quarts de cœur libres": {"shuffle_hearts": "freestanding"},
    "tous les cœurs": {"shuffle_hearts": "all", "maps_compasses": "shuffle"},
    "sans Zelda enfant": {"skip_child_zelda": True, "skip_cutscenes": "safe"},
    "récompenses mélangées": {"shuffle_rewards": "shuffled", "open_forest": "open", "open_door_of_time": True},
    "pont cœurs": {"bridge": "hearts", "bridge_count": 8, "shuffle_hearts": "freestanding"},
    "pont récompenses": {"bridge": "dungeons", "bridge_count": 5, "shuffle_rewards": "shuffled"},
    "Skulltulas extérieur": {"shuffle_skulltulas": "overworld", "shuffle_scrubs": True},
    "Skulltulas donjons": {"shuffle_skulltulas": "dungeons"},
    "boutiques": {"shuffle_shops": "4", "shop_prices": "random", "shuffle_scrubs": True},
    "boutiques et Skulltulas": {"shuffle_shops": "2", "shuffle_skulltulas": "all", "shuffle_hearts": "all"},
    "Skulltulas toutes": {"shuffle_skulltulas": "all", "shuffle_hearts": "freestanding", "open_forest": "open"},
    "pots extérieur": {"shuffle_pots": "overworld", "shuffle_skulltulas": "overworld"},
    "pots donjons": {"shuffle_pots": "dungeons", "small_keys": "own_dungeon"},
    "pots tous": {"shuffle_pots": "all", "shuffle_hearts": "all", "shuffle_scrubs": True},
    "pots caisses herbe roches": {"shuffle_pots": "all", "shuffle_crates": "all", "shuffle_grass": "all",
                                  "shuffle_rocks": "all", "shuffle_pillars": True,
                                  "shuffle_boulders": True, "shuffle_beehives": True, "shuffle_palm_fruits": True,
                                  "shuffle_trees": True, "shuffle_ice": True,
                                  "unchecked_tint": True},
    "ocarinas mélangés": {"shuffle_ocarinas": True, "skip_cutscenes": "safe", "open_door_of_time": True},
    "chants mélangés": {"shuffle_songs": "shuffle", "shuffle_rewards": "shuffled"},
    "chants aléatoires": {"shuffle_songs": "random", "shuffle_hearts": "all", "skip_child_zelda": True},
    "cadeaux mélangés": {"shuffle_gifts": True, "shuffle_ocarinas": True, "shuffle_hearts": "freestanding"},
    "cadeaux, boutiques": {"shuffle_gifts": True, "shuffle_shops": "3", "skip_child_zelda": True, "accessibility": "beatable"},
    "départ adulte": {"starting_age": "adult", "open_door_of_time": True, "spawn_point": 17},
    "adulte, apparition aléatoire": {"starting_age": "adult", "open_door_of_time": True, "spawn_point": 30, "free_time_travel": True},
    "départ enfant ailleurs": {"spawn_point": 12, "start_with_consumables": True},
    "clés retirées": {"small_keys": "removed", "boss_keys": "removed", "maps_compasses": "shuffle"},
}


class _FakeState:
    def __init__(self, **items):
        self.items = Counter(items)

    def has(self, item, n=1):
        return self.items[item] >= n


class RuleTests(unittest.TestCase):
    def setUp(self):
        self.c = RuleCompiler(
            ["Bow", "Magic_Meter", "Progressive_Hookshot", "Ocarina", "Zeldas_Lullaby"],
            ["Ev"],
            {"h": "Bow or Ev"},
            {"flag": True, "mode": "a", "n": 2},
            {"Bow": {"age": "adult", "needs": ["Magic_Meter"]}},
        )

    def test_basics(self):
        s = _FakeState(Bow=1, Progressive_Hookshot=2)
        self.assertTrue(self.c.compile("Bow and has(Progressive_Hookshot, 2)")(s, "child"))
        self.assertFalse(self.c.compile("has(Progressive_Hookshot, 3)")(s, "child"))
        self.assertTrue(self.c.compile("h")(s, "child"))
        self.assertTrue(self.c.compile("flag and setting_is(mode, 'a')")(s, "child"))
        self.assertTrue(self.c.compile("count(Bow, Progressive_Hookshot, Ocarina) >= setting_value(n)")(s, "child"))

    def test_can_use_checks_age_and_needs(self):
        rule = self.c.compile("can_use(Bow)")
        self.assertFalse(rule(_FakeState(Bow=1), "adult"))
        self.assertFalse(rule(_FakeState(Bow=1, Magic_Meter=1), "child"))
        self.assertTrue(rule(_FakeState(Bow=1, Magic_Meter=1), "adult"))

    def test_errors(self):
        for bad in ("Bow and", "Unknown_Thing", "__import__('os')", "Bow.x", "mode", "has(Bow)"):
            with self.assertRaises(RuleError, msg=bad):
                self.c.compile(bad)


class WorldTests(unittest.TestCase):
    def setUp(self):
        self.world = World(settings_mod.build())

    def test_crack_walls_disappear_with_glass_truth(self):
        self.assertNotIn("GameActorInfo", self.world.rsdb_changes())
        rows = World(settings_mod.build({"lens_of_truth_walls": True})).rsdb_changes()["GameActorInfo"]
        actors = (
            "Obj_CrumblingGanonCastle_CrackWall_A_01",
            "Obj_DesertColossus_CrackWall_A_01",
            "Obj_DodongoCave_CrackWall_A_01",
            "Obj_DodongoCave_CrackWall_A_02",
            "Obj_FireTemple_CrackWall_A_01",
            "Obj_GerudoTrainingGround_CrackWall_A_01",
            "Obj_ShadowTemple_CrackWall_A_01",
            "Obj_ShadowTemple_CrackWall_A_02",
            "Obj_ShadowTemple_CrackWall_A_03",
            "Obj_SpiritTemple_CrackWall_A_01",
            "Obj_SpiritTemple_CrackWall_A_02",
            "Obj_WaterTemple_CrackWall_A_01",
            "WallCrack",
        )
        for actor in actors:
            self.assertEqual(rows.get(actor), {"IsDisappearWithGlassTruth": True}, actor)

    def test_levels_never_go_down(self):
        inv = Counter()
        self.world.collect(inv, "Item_Longshot")
        self.world.collect(inv, "Item_Hookshot")
        self.assertEqual(inv["Progressive_Hookshot"], 2)
        self.world.collect(inv, "Item_Gauntlet_Silver")
        self.world.collect(inv, "Item_Gauntlet_Goron")
        self.assertEqual(inv["Progressive_Strength"], 2)
        self.world.collect(inv, "TBox_Rupee_Red")
        self.assertNotIn("TBox_Rupee_Red", inv)

    def test_progressive_hookshot_counts_copies(self):
        # progressive in game: the first one found is the Hookshot, whichever of the two it is
        inv = Counter()
        self.world.collect(inv, "Item_Longshot")
        self.assertEqual(inv["Progressive_Hookshot"], 1)

    def test_empty_inventory_cannot_win(self):
        self.assertFalse(is_beatable(self.world, {}))

    def test_vanilla_game_is_beatable(self):
        vanilla = {name: loc.vanilla for name, loc in self.world.locations.items()}
        # the original game has a small key in this chest; the randomizer unlocks one door of the Fire Temple instead
        # and makes the chest a normal location, so give it back its key here
        vanilla["Fire Temple Small Key Chest 2"] = "Vanilla_Small_Key_Fire_Temple_7"
        state = State(self.world).sweep(vanilla)
        self.assertTrue(state.beaten())
        self.assertEqual(sorted(set(self.world.locations) - state.collected), [])

    def test_skip_child_zelda_gives_items_at_start(self):
        world = World(settings_mod.build({"skip_child_zelda": True}))
        self.assertEqual(world.start_items(), ["Item_ZeldaLetter", "Item_Melody_ZeldaLullaby"])
        state = State(world)
        state.expand()
        for name in ("HC Zeldas Letter", "Song from Impa"):
            self.assertTrue(state.can_reach(world.locations[name]), name)
        self.assertEqual(self.world.start_items(), [])
        door = World(settings_mod.build({"open_door_of_time": True}))
        self.assertEqual(door.start_items(), ["Item_ZeldaLetter", "Item_Melody_ZeldaLullaby"])
        self.assertIn("HyruleField_Child_Prefab_91f9", door.logic_graph_edits())
        self.assertEqual(door.locations["Song from Ocarina of Time"].region,
                         self.world.locations["Song from Ocarina of Time"].region)
        self.assertEqual(door.start_flags()["#931730378"], "Step06")

    def test_game_skippable_cutscenes(self):
        """skip_cutscenes=safe: the timelines the game lets the player skip are replaced, never the others."""
        import json
        data = json.loads((Path(__file__).resolve().parent.parent / "ootrr" / "data" / "cutscenes.json").read_text(encoding="utf-8"))
        self.assertEqual(self.world.timeline_skips(), ({}, []))
        world = World(settings_mod.build({"skip_cutscenes": "safe"}))
        skips, fade_in = world.timeline_skips()
        replaced = {s for scenes in skips.values() for s in scenes}
        self.assertGreater(len(replaced), 50)
        self.assertLessEqual(set(fade_in), replaced)
        # exception: the field-entrance owl's scenes (world.FIELD_OWL_SCENES) were marked as seen at the start before;
        # they are replaced instead so the owl event itself (field music, quest Step02) still runs
        from ootrr.world import FIELD_OWL_SCENES
        owl = set(FIELD_OWL_SCENES[1])
        self.assertLessEqual(owl, set(skips[FIELD_OWL_SCENES[0]]))
        # and Kaepora's zone introductions played through a parent's transition (world.ZONE_INTRO_PARENTS), which are
        # logic-played scenes too: their flag is set when the replaced step runs, as after watching
        from ootrr.world import ZONE_INTRO_PARENTS
        zones = {s for scenes in ZONE_INTRO_PARENTS.values() for s in scenes}
        self.assertLessEqual(zones, replaced)
        from ootrr.world import TEMPLE_SCENES
        temples = {s for scenes in TEMPLE_SCENES.values() for s in scenes}  # asked for, not skippable in game
        self.assertLessEqual(temples, replaced)
        others = replaced - owl - zones - temples
        self.assertLessEqual(others, set(data["game_skippable"]) | set(data["timeline_gated"]))
        # the Deku Tree arrival event (Navi's tutorial, which unlocks the D-pad guide) must still run
        self.assertIn("Dm_Deku_0000", replaced)
        self.assertFalse(others & set(data["game_no_skip"]))
        self.assertFalse(others & set(data["timeline_kept"]))
        seen = {k for k, v in world.start_flags().items() if k.startswith("HavePlayedEvent.") and v is True}
        # (except the owl's first scene: seen at the start for the field music, world.FIELD_BGM_RANGE_END)
        self.assertEqual({f"HavePlayedEvent.{s}" for s in replaced} & seen, 
                         {FIELD_BGM_RANGE_END, "HavePlayedEvent.Dm_LostWood_0025"})
        self.assertIn(FIELD_BGM_RANGE_END, self.world.start_flags())
        # a scene a logic module names is never marked as seen at the start (Dm_FireTemple_BossIn: no floor to
        # Volvagia's arena) nor replaced
        self.assertIn("Dm_FireTemple_BossIn", data["logic_played"])
        self.assertFalse({f"HavePlayedEvent.{s}" for s in data["logic_played"]} & (seen - {ADULT_MAP_FLAG, NIGHT_FLAG,
                                                                                    SARIA_HOUSE_STOP_SEEN}))
        self.assertFalse((replaced - zones) & set(data["logic_played"]))
        # every skippable timeline is either replaced, marked as seen at the start, played by a logic module or
        # deliberately kept
        covered = (replaced | set(data["timeline_kept"]) | set(data["logic_played"])
                   | {k[len("HavePlayedEvent."):] for k in seen})
        self.assertEqual(set(data["game_skippable"]) - covered, set(data["timeline_unplayed"]))

    def test_no_logic(self):
        """logic = none: always generated in one attempt, every shuffled location filled, constraints kept."""
        world = World(settings_mod.build({"logic": "none", "shuffle_hearts": "all", "maps_compasses": "shuffle"}))
        for seed in range(10):
            result = generate(world, seed)
            self.assertEqual(result.attempts, 1)
            for loc in world.shuffled_locations():
                self.assertTrue(world.can_place(result.placements[loc.name], loc), loc.name)
            spoiler = build_spoiler(world, result)
            if not spoiler["beatable"]:
                self.assertEqual(spoiler["required"], [])
        self.assertTrue(build_spoiler(self.world, generate(self.world, 1))["beatable"])

    def test_closed_forest_child_stays_in_forest_at_start(self):
        """Sans épée ni Arbre Mojo, l'enfant ne doit pas pouvoir sortir de la forêt."""
        fixed_only = {l.name: l.vanilla for l in self.world.fixed_locations()}
        state = State(self.world)
        state.expand()
        self.assertNotIn("Hyrule Field", state.reached["child"])
        self.assertNotIn("Hyrule Field", State(self.world).sweep(fixed_only).reached["child"])


class GenerationTests(unittest.TestCase):
    def _check(self, overrides, results):
        world = World(settings_mod.build(overrides))
        pool = Counter(item for item, _ in world.pool())
        mode = world.settings["maps_compasses"]
        for seed, result in results:
            self.assertEqual(set(result.placements), set(world.locations), f"seed {seed}")
            self.assertTrue(is_beatable(world, result.placements), f"seed {seed}")
            if world.settings["accessibility"] == "all":
                self.assertEqual(result.unreachable, [], f"seed {seed}")
            # le contenu des coffres est une permutation du contenu d'origine
            placed = Counter(result.placements[l.name] for l in world.shuffled_locations())
            self.assertEqual(placed, pool, f"seed {seed}")
            # les lieux fixes gardent leur objet (sauf les récompenses de boss mélangées entre elles)
            rewards = {l.name for l in world.reward_locations()}
            songs = {l.name for l in world.song_locations()}
            songs_shuffled = world.settings.get("shuffle_songs") == "shuffle"
            for loc in world.fixed_locations():
                if world.settings["shuffle_rewards"] == "shuffled" and loc.name in rewards:
                    continue
                if songs_shuffled and loc.name in songs:
                    continue
                self.assertEqual(result.placements[loc.name], loc.vanilla)
            if songs_shuffled:  # chants mélangés entre eux : permutation des chants d'origine
                self.assertEqual(sorted(result.placements[n] for n in songs),
                                 sorted(world.locations[n].vanilla for n in songs))
            self.assertEqual(sorted(result.placements[n] for n in rewards),
                             sorted(world.locations[n].vanilla for n in rewards))
            # cœurs au sol : seulement des objets autorisés ; lieux incertains sans progression
            for loc in world.shuffled_locations():
                item = result.placements[loc.name]
                self.assertTrue(world.can_place(item, loc), f"{item} interdit à {loc.name}, seed {seed}")
            # cartes et boussoles : dans leur donjon, ou absentes
            for loc in world.locations.values():
                item = result.placements[loc.name]
                if item in ("Item_Dungeon_Map", "Item_Dungeon_Compass"):
                    self.assertIn(mode, ("vanilla", "shuffle"))
                    owners = [l for l in world.locations.values() if l.vanilla == item and l.dungeon == loc.dungeon]
                    self.assertTrue(owners, f"{item} hors de son donjon : {loc.name}")
            if mode in ("removed", "start_with"):
                self.assertNotIn("Item_Dungeon_Map", result.placements.values())
            flags = world.start_flags()
            self.assertEqual(any(k.startswith("DungeonInfo.") and k.endswith(("IsGetMap", "IsGetCompass"))
                                 for k in flags), mode == "start_with")
            # porte du temps ouverte / scène de Rauru sautée : leurs scènes sont « déjà vues »
            door = {"HavePlayedEvent.Dm_TimeTemple_0010", "HavePlayedEvent.Dm_TimeTemple_0040",
                    "HavePlayedEvent.Dm_Kokiri_0045", "HavePlayedEvent.Dm_Kokiri_0060"}
            door |= {ADULT_MAP_FLAG, NIGHT_FLAG, FIELD_BGM_RANGE_END, *ROLLING_GORON_FLAGS}
            self.assertEqual(any(k.startswith("HavePlayedEvent.") and k not in door for k in flags),
                             world.settings["skip_cutscenes"] == "safe")
            self.assertEqual(flags.get("Market_Child_TimeTempleDoor_Opened", False),
                             world.settings["open_door_of_time"])

    def test_presets(self):
        results = submit_cases(PRESETS, range(1, N_SEEDS + 1))
        for name, overrides in PRESETS.items():
            with self.subTest(preset=name):
                self._check(overrides, results[name])

    def test_gifts(self):
        """shuffle_gifts: the 43 gifts are shuffled (the House of Skulltula's 100-token reward only with
        skulltula_reward_100), without bombs or rupees; the scene edits name the placed item (mod without the
        menu) and every targeted event exists in gifts.json. The 5 vanilla bottles (4 gifts + Ruto's letter on
        the ground) are shuffled too."""
        off = World(settings_mod.build({"shuffle_gifts": False}))
        self.assertFalse([l for l in off.locations.values() if l.gift and l.shuffle])
        world = World(settings_mod.build())  # shuffled by default
        self.assertTrue(settings_mod.defaults()["shuffle_gifts"])
        self.assertEqual(settings_mod.defaults()["shuffle_hearts"], "all")
        gifts = [l for l in world.locations.values() if l.gift]
        self.assertEqual(len(gifts), 44)
        self.assertEqual([l.name for l in gifts if not l.shuffle], ["Kak 100 Gold Skulltula Reward"])
        world = World(settings_mod.build({"skulltula_reward_100": True}))
        gifts = [l for l in world.locations.values() if l.gift]
        self.assertTrue(all(l.shuffle for l in gifts))
        bottles = [l for l in world.locations.values() if l.vanilla.startswith("Item_Bottle")]
        self.assertEqual(sorted(l.name for l in bottles),
                         ["Kak Anju as Child", "LH Underwater Item", "LLR Talons Chickens",
                          "Market 5 Big Poes", "Market Potion Shop Bottle"])
        self.assertTrue(all(l.shuffle for l in bottles))
        self.assertFalse([l for l in off.locations.values() if l.vanilla.startswith("Item_Bottle") and l.shuffle])
        for seed in range(1, 6):
            result = generate(world, seed)
            changes = world.gift_event_changes(result.placements)
            for loc in gifts:
                item = result.placements[loc.name]
                self.assertFalse(item.startswith(("Item_BombBundle", "Item_BombchuBundle", "TBox_Rupee_")), loc.name)
                for flow, event, param, old in world.gift_edits[loc.name]:
                    got = [e for e in changes.get(flow, []) if e[:3] == (event, param, old)]
                    self.assertEqual(bool(got), item != old, (loc.name, item))
                    if got:
                        self.assertEqual(got[0][3], item)

    def test_shuffled_pots(self):
        """shuffle_pots: pots are loaded only when on, shuffled by area, hold ground items only, and the patch
        writes their drop actor."""
        self.assertFalse([l for l in World(settings_mod.build({})).locations.values() if l.pot])
        counts = {}
        for mode in ("overworld", "dungeons", "all"):
            world = World(settings_mod.build({"shuffle_pots": mode}))
            pots = [l for l in world.locations.values() if l.pot]
            self.assertTrue(all(not l.is_chest for l in pots))
            counts[mode] = sum(l.shuffle for l in pots)
        self.assertEqual(counts["overworld"] + counts["dungeons"], counts["all"])
        self.assertTrue(counts["overworld"] and counts["dungeons"])
        world = World(settings_mod.build({"shuffle_pots": "all"}))
        pot = next(l for l in world.locations.values() if l.pot and l.shuffle)
        self.assertFalse(world.can_place("Item_Sword_Master", pot))
        self.assertTrue(world.can_place("TBox_Rupee_Red", pot))
        result = generate(world, 3)
        patch = build_patch(world, result, "test")
        changes = pot_changes(patch, {})
        every = World(settings_mod.build({"shuffle_pots": "all"})).locations.values()
        # one check may stand for a child and an adult actor
        self.assertEqual(len(changes), sum(len(l.hashes) for l in every if l.pot))

    def test_merged_breakables_take_the_nearest_copy(self):
        """Two objects closer than SAME_PLACE: each takes the other map's copy at its own spot, not the first one."""
        from ootrr.tools import breakables
        where = {1: ("KokiriForest", "Child", [0.0, 0, 0]), 2: ("KokiriForest", "Child", [0.45, 0, 0]),
                 3: ("KokiriForest", "Adult", [0.45, 0, 0]), 4: ("KokiriForest", "Adult", [0.0, 0, 0])}
        locations = {f"KF Rock {h}": {"hashes": [h], "rule": "True"} for h in where}
        merged = breakables.merge_ages(locations, where)
        self.assertEqual([b["hashes"] for b in merged.values()], [[1, 4], [2, 3]])

    def test_shuffled_crates_grass_rocks(self):
        """shuffle_crates / grass / rocks: each loads its own file only when on, and its locations are written to the
        patch like the pots (tinted too)."""
        for setting, kind in (("shuffle_crates", "crate"), ("shuffle_grass", "grass"), ("shuffle_rocks", "rock")):
            self.assertFalse([l for l in World(settings_mod.build({})).locations.values() if l.breakable == kind])
            world = World(settings_mod.build({setting: "all", "unchecked_tint": True}))
            spots = [l for l in world.locations.values() if l.pot]
            self.assertTrue(spots and all(l.breakable == kind and l.shuffle for l in spots), setting)
            result = generate(world, 3)
            patch = build_patch(world, result, "test")
            changes = pot_changes(patch, {})
            self.assertEqual(len(changes), sum(len(l.hashes) for l in spots))
            self.assertTrue(any(c["__pot"]["tint"] for c in changes.values()))
            # every object has a flag saying its item was taken, hearts included: without one it would come back full
            self.assertTrue(all(c["__pot"]["flag"] for c in changes.values()), setting)

    def test_shuffled_pillars(self):
        """shuffle_pillars: the 18 pillars of the Iron Knuckle rooms, broken with the hammer or bombs."""
        self.assertFalse([l for l in World(settings_mod.build({})).locations.values() if l.breakable == "pillar"])
        world = World(settings_mod.build({"shuffle_pillars": True, "unchecked_tint": True}))
        spots = [l for l in world.locations.values() if l.pot]
        self.assertEqual(len(spots), 18)
        self.assertTrue(all(l.breakable == "pillar" and l.shuffle for l in spots))
        patch = build_patch(world, generate(world, 3), "test")
        changes = pot_changes(patch, {})
        self.assertEqual(len(changes), 18)
        self.assertTrue(all(c["__pot"]["flag"] and c["__pot"]["respawn"] for c in changes.values()))

    def test_shuffled_nature(self):
        """shuffle_boulders, beehives, palm_fruits, trees, ice: each loads its own file only when on
        and is written to the patch like the pots; a tree comes back as the vanilla one, linked as before."""
        from ootrr import modbuild, pot_tint
        for setting, kind, count in (("shuffle_boulders", "boulder", 56), ("shuffle_beehives", "hive", 7),
                                     ("shuffle_palm_fruits", "palm", 20), ("shuffle_trees", "tree", 31),
                                     ("shuffle_ice", "ice", 173)):
            self.assertFalse([l for l in World(settings_mod.build({})).locations.values() if l.breakable == kind])
            world = World(settings_mod.build({setting: True}))
            spots = [l for l in world.locations.values() if l.pot]
            self.assertEqual(len(spots), count, setting)
            self.assertTrue(all(l.breakable == kind and l.shuffle for l in spots))
            changes = pot_changes(build_patch(world, generate(world, 3), "test"), {})
            self.assertEqual(len(changes), sum(len(l.hashes) for l in spots))
            self.assertTrue(all(c["__pot"]["flag"] and c["__pot"]["respawn"] for c in changes.values()))
            actor = pot_tint.OBJECTS[kind][1]
            self.assertTrue(pot_tint.BREAKABLE_ACTOR.match(actor) and pot_tint.can_tint(actor))
            self.assertEqual(pot_tint.object_of(actor), kind)

        tree = {"Hash": 13643357828974324733, "Links": [{"Src": 13643357828974324733, "Dst": 5}]}
        clone = modbuild.taken_tree(tree, "Obj_Gerudo_PalmTree_A_01", None, {"FlagName": "f"})
        self.assertNotEqual(clone["Hash"], tree["Hash"])
        self.assertEqual(clone["Links"], [{"Src": clone["Hash"], "Dst": 5}])

    def test_skulltula_rewards(self):
        """House of Skulltula: each reward asks its number of Gold Skulltula tokens (one logic item per token,
        fixed in the Skulltulas or shuffled with them); a reward is never collected before its tokens."""
        from ootrr.search import State
        for opts in ({}, {"shuffle_skulltulas": "all", "skulltula_reward_100": True}):
            world = World(settings_mod.build(opts))
            self.assertEqual(world.items["Obj_Token_Gold"].logic, "Gold_Skulltula_Token")
            names = {n: f"Kak {n} Gold Skulltula Reward" for n in (10, 20, 30, 40, 50, 100)}
            for seed in range(1, 4):
                result = generate(world, seed)
                state = State(world)
                while True:
                    before = state.items["Gold_Skulltula_Token"]  # tokens owned when the sphere starts
                    got = {where for where, _ in state.step(result.placements)}
                    if not got:
                        break
                    for n, name in names.items():
                        if name in got:
                            self.assertGreaterEqual(before, n, (opts, seed, name))
                self.assertTrue(set(names.values()) <= state.collected, (opts, seed))
                # the father names every shuffled reward (ModBuilder._skulltula_texts)
                rewards = build_patch(world, result, "test")["skulltula_rewards"]
                shown = [10, 20, 30, 40, 50] + ([100] if opts.get("skulltula_reward_100") else [])
                self.assertEqual(rewards, {str(n): result.placements[names[n]] for n in shown})

    def test_skulltula_max_reward(self):
        """skulltula_max_reward: only the rewards up to that count are shuffled; the others stay vanilla."""
        for top, shuffled in (("none", []), ("10", [10]), ("30", [10, 20, 30]), ("50", [10, 20, 30, 40, 50])):
            world = World(settings_mod.build({"skulltula_max_reward": top}))
            for n in (10, 20, 30, 40, 50):
                self.assertEqual(world.locations[f"Kak {n} Gold Skulltula Reward"].shuffle, n in shuffled, (top, n))
            result = generate(world, 1)
            rewards = build_patch(world, result, "test")["skulltula_rewards"]
            self.assertEqual(sorted(map(int, rewards)), shuffled, top)

    def test_shuffled_hc_fairy_skips_magic_guide(self):
        world = World(settings_mod.build())
        placements = {name: loc.vanilla for name, loc in world.locations.items()}
        guide = "OpenActionGuideSceenForce"

        placements["HC Great Fairy Reward"] = "Obj_Heart_Container"
        patch = build_patch(world, Result(1, 1, placements), "test")
        self.assertIn(guide, patch["event_skips"]["Dm_FairyFountain_Power"])

        placements["HC Great Fairy Reward"] = world.locations["HC Great Fairy Reward"].vanilla
        patch = build_patch(world, Result(1, 1, placements), "test")
        self.assertNotIn(guide, patch["event_skips"].get("Dm_FairyFountain_Power", []))

    def test_deterministic(self):
        a = generate(World(settings_mod.build()), 42).placements
        b = generate(World(settings_mod.build()), 42).placements
        self.assertEqual(a, b)

    def test_spoiler_and_patch(self):
        world = World(settings_mod.build())
        result = generate(world, 7)
        spoiler = build_spoiler(world, result)
        self.assertIn("Triforce", [e["item"] for e in spoiler["playthrough"][-1]])
        patch = build_patch(world, result, spoiler["hash"])
        changes = chest_changes(patch)
        chain_items = {i for chain in progressive_chains(patch) for i in chain}
        for loc in world.shuffled_locations():
            item = result.placements[loc.name]
            if loc.pickup or loc.scrub or loc.skulltula or loc.shop:
                continue
            for h in loc.hashes:
                if item == "Ice_Trap":  # tests/test_ice_traps.py
                    self.assertEqual(changes.get(h), None if loc.trap else {"__ice_trap": True})
                elif item in chain_items:  # conditional chest (tests/test_progressive.py)
                    self.assertIn("__progressive_chest", changes[h])
                elif item.startswith(BOMB_ITEM_PREFIX):  # bombs only with bombs owned
                    self.assertEqual(changes[h]["Drop__DropActor_Substitute"], item)
                    self.assertEqual(changes[h]["Drop__CheckActor"], "Item_Bomb")
                elif item == loc.vanilla and not loc.trap:
                    self.assertNotIn(h, changes)
                else:
                    self.assertEqual(changes[h]["Drop__DropActor"], item)
                    self.assertEqual("GetEventName" in changes[h], loc.event == "drop")
                    self.assertNotIn("Drop__CheckActor", changes[h])  # the vanilla test stays
                    # conditional chest: the same item whichever branch the chest takes
                    self.assertEqual(changes[h].get("Drop__DropActor_Substitute"), item if loc.conditional else None)
                    self.assertEqual(changes[h].get("Gyaml"), "Obj_TBox_A_01" if loc.trap else None)


class BridgeExpTests(unittest.TestCase):
    """Les expressions du pont (notation postfixe du jeu) valent bien « au moins N »."""

    @staticmethod
    def _eval(exps, name, flags, ints):
        stack = []
        for step in exps[name]:
            op = step[0]
            if op == "Bool":
                stack.append(step[1] in flags)
            elif op == "Exp":
                stack.append(BridgeExpTests._eval(exps, step[1], flags, ints))
            elif op == "IntEq":
                stack.append(ints.get(step[1], 0) == step[2])
            elif op == "NOT":
                stack.append(not stack.pop())
            else:
                b, a = stack.pop(), stack.pop()
                stack.append(a and b if op == "AND" else a or b)
        assert len(stack) == 1
        return stack[0]

    def test_counts(self):
        import itertools
        from ootrr.world import BRIDGE_EXP, MEDAL_FLAGS, STONE_FLAGS, bridge_exps
        for mode, flags in (("stones", STONE_FLAGS), ("medallions", MEDAL_FLAGS), ("dungeons", STONE_FLAGS + MEDAL_FLAGS)):
            for n in range(1, len(flags) + 1):
                exps = bridge_exps(mode, n)
                for owned in itertools.product([False, True], repeat=len(flags)):
                    have = {f for f, o in zip(flags, owned) if o}
                    for name in BRIDGE_EXP.values():
                        self.assertEqual(self._eval(exps, name, have, {}), len(have) >= n, (mode, n, have))
        exps = bridge_exps("hearts", 5)
        name = next(iter(BRIDGE_EXP.values()))
        self.assertFalse(self._eval(exps, name, set(), {"PlayerStatus.MaxLife": 19}))
        self.assertTrue(self._eval(exps, name, set(), {"PlayerStatus.MaxLife": 20}))
        self.assertTrue(self._eval(exps, name, set(), {"PlayerStatus.MaxLife": 23}))
        self.assertTrue(self._eval(bridge_exps("open", 0), name, set(), {}))


class BymlTests(unittest.TestCase):
    def test_roundtrip_types(self):
        tree = {"a": [1, U32(2), I64(-3), U64(2**64 - 1), 1.5, F64(2.25), True, None, "texte"],
                "b": {"z": "x", "y": [{"k": "texte"}]}, "h": HashDict({5: "v"}, hash_size=4)}
        back = read_byml(write_byml(tree))
        self.assertEqual(back, tree)
        self.assertIs(type(back["a"][3]), U64)
        self.assertIs(type(back["a"][5]), F64)


if __name__ == "__main__":
    unittest.main()
