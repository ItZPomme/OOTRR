"""Patch JSON (lieu -> objet, avec les hash des coffres) et conversion en modifications du jeu."""

from __future__ import annotations

from collections import Counter
from typing import Any

from . import __version__
from . import chests as chests_mod
from . import bosses as bosses_mod
from .fill import Result
from . import keys as keys_mod
from .world import BOMB_ITEM_PREFIX, ICE_TRAP, OCARINA_OF_TIME_LOCATION, SONG_OF_TIME_LOCATION, Location, World

PATCH_FORMAT = "ootrr-patch"
PATCH_VERSION = 4


def _merge_events(*parts: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for part in parts:
        for flow, mapping in part.items():
            out.setdefault(flow, {}).update(mapping)
    return out


def _start_warp(world: World) -> list[str] | None:
    from .starting import spawn
    sp = spawn(world.settings)
    return [sp["banc"], sp["pos"]] if sp else None


SKULLTULA_REWARDS = (10, 20, 30, 40, 50, 100)
SKULLTULA_REWARD_LOCATION = "Kak {} Gold Skulltula Reward"


def build_patch(world: World, result: Result, seed_hash: str, remote_chains: bool = False,
                hints: dict[str, Any] | None = None, bosses: dict[str, str] | None = None) -> dict[str, Any]:
    """remote_chains (multiworld): copies of the progressive chains may come from other worlds.
    hints: the player's hints (`ootrr.hints`), computed by the multiworld host; None: a solo seed's own, if the
    setting asks for them. bosses: --test-boss, instead of the seed's own (shuffle_bosses)."""
    bosses = bosses or result.bosses
    world.moved_bosses = any(door != guest for door, guest in bosses.items())
    event_skips = world.event_skips()
    hc_fairy = world.locations["HC Great Fairy Reward"]
    if hc_fairy.shuffle and result.placements[hc_fairy.name] != hc_fairy.vanilla:
        guide = "OpenActionGuideSceenForce"
        skips = event_skips.setdefault("Dm_FairyFountain_Power", [])
        if guide not in skips:
            skips.append(guide)

    # moved bosses: the heart lies in the boss's own room, and is the one of the dungeon whose door leads there
    heart_hashes = {bosses_mod.bosses()[door]["locations"][0]:
                    world.locations[bosses_mod.bosses()[guest]["locations"][0]].hashes
                    for door, guest in bosses.items() if door != guest}
    chests = []
    rank = {name: i for i, name in enumerate(world.locations)}  # same order as the native kLocations
    start_names = set(world.start_location_names())
    for loc in sorted(world.shuffled_locations(), key=lambda l: l.name):
        item = result.placements[loc.name]
        chests.append({
            "location": loc.name,
            "index": rank[loc.name],
            "hashes": heart_hashes.get(loc.name, loc.hashes),
            "vanilla": loc.vanilla,
            "item": item,
            "event": loc.event,
            "conditional": loc.conditional,
            "trap": loc.trap,
            "fixed_actor": loc.fixed_actor,
            "pickup": loc.pickup,
            "scrub": loc.scrub,
            "skulltula": loc.skulltula,
            "pot": loc.pot,
            "breakable": loc.breakable,
            "shop": loc.shop,  # read by __main__._shop_changes (PC-built shops) and progressive chains
            "shop_actor": loc.shop_actor,
            "price": loc.price,
            "ocarina": loc.ocarina,
            "gift": loc.gift,
            "song": loc.kind == "song",
            "start": loc.name in start_names,  # given by the intro (skip_child_zelda, Link's pocket...)
            "key_dungeon": world.location_game_dungeon(loc),
        })
        if world.settings.get("breakable_appearance") == "contents" and loc.breakable:
            key = keys_mod.parse_item(item)
            chests[-1]["pot_look"] = chests_mod.look_of(item, world.is_progression(item), key and key[0])
        if world.settings.get("chest_appearance") == "contents":
            key = keys_mod.parse_item(item)
            chests[-1]["look"] = chests_mod.look_of(item, world.is_progression(item), key and key[0])
    key_events = keys_mod.foreign_events(chests)
    rsdb = world.rsdb_changes()
    for table, rows in keys_mod.rsdb_rows(key_events).items():
        rsdb.setdefault(table, {}).update(rows)
    patch = {
        "format": PATCH_FORMAT,
        "format_version": PATCH_VERSION,
        "generator_version": __version__,
        "target": "zelda-oot-remake-switch2",
        "seed": result.seed,
        "hash": seed_hash,
        "settings": world.settings,
        "start_flags": world.start_flags(),
        "event_skips": event_skips,
        "timeline_skips": world.timeline_skips()[0],
        "timeline_fade_in": world.timeline_skips()[1],
        "scene_stubs": world.scene_stubs(),
        "rsdb_changes": rsdb,
        "key_events": {event: list(key) for event, key in key_events.items()},
        "pack_changes": world.pack_changes(),
        "collision_removals": world.collision_removals(),
        "entrance_scripts": world.script_changes(),
        "bosses": dict(bosses),  # {door dungeon: boss's dungeon} (boss_rooms)
        "grottos": dict(result.grottos),  # {mouth: room behind it} (grottos)
        "start_items": world.start_items(result.placements) + result.starting_items,
        "start_with": world.starting_with,  # those of start_items that left the pool (progressive_chains)
        "reward_skip": world.settings.get("skip_cutscenes") == "safe",
        "rewards": {l.name: result.placements[l.name] for l in world.reward_locations()},
        "event_changes": _merge_events(world.reward_event_changes(result.placements),
                                       world.ocarina_event_changes(result.placements),
                                       world.trial_event_changes()),
        "gift_changes": {f: [list(e) for e in v] for f, v in world.gift_event_changes(result.placements).items()},
        "gift_progressive": {},  # filled below (needs the chests)
        "moat_items": list(world.moat_items(result.placements)),
        "song_gives": world.song_gives(result.placements),
        "fast_songs": world.fast_songs(result.placements),
        "ocarina_guard": not world.settings.get("shuffle_ocarinas"),
        # shuffle_master_sword: None = the game gives it; "required" = the pedestal waits for it; "swordless"
        "master_sword": (None if not world.master_sword_shuffled()
                         else "swordless" if world.swordless_adult() else "required"),
        "saria_quiet": world.settings.get("skip_cutscenes") == "safe",
        "start_warp": _start_warp(world),
        "logic_patches": world.logic_patches(),
        "logic_graph_edits": world.logic_graph_edits(),
        "schedule_flags": world.schedule_flags(),
        "event_entry_gates": world.event_entry_gates(),
        "logic_ints": {m: [list(e) for e in v] for m, v in world.logic_ints().items()},
        "event_ints": {f: [list(e) for e in v] for f, v in world.event_ints().items()},
        "event_bools": {f: [list(e) for e in v] for f, v in world.event_bools().items()},
        "event_strings": {f: [list(e) for e in v] for f, v in world.event_strings().items()},
        "bool_exps": {k: [list(x) for x in v] for k, v in world.bool_exps().items()},
        "ainb_edits": world.ainb_edits(),
        "actor_changes": {str(h): c for h, c in world.actor_changes().items()},
        "extra_pickups": world.extra_pickups(),
        "ocarina_moat_gate": bool(world.settings.get("open_door_of_time")),
        "removed_actors": world.removed_actors(),
        "skip_tower_collapse": bool(world.settings.get("skip_tower_collapse")),
        "free_scarecrow": bool(world.settings.get("free_scarecrow")),
        "short_memory_game": bool(world.settings.get("short_memory_game")),
        "dampe_single_race": bool(world.settings.get("dampe_single_race")),
        "ignore_b_on_choices": bool(world.settings.get("ignore_b_on_choices")),
        "ground_native": world.ground_native,
        "progressive": world.progressive,
        "progressive_pouch": world.progressive_pouch,
        "progressive_kept": world.progressive_kept,
        "progressive_logic": world.progressive_logic,
        "progressive_whole": world.progressive_whole,
        "ground_chains": ground_chains(chests, world),
        "progressive_remote": remote_chains,
        "chests": chests,
        "chest_looks": _key_chest_looks(world) if world.settings.get("chest_appearance") == "contents" else {},
    }
    if world.settings.get("hints", "none") != "none":
        if hints is None and not remote_chains:
            from . import hints as hints_mod
            hints = hints_mod.solo(world, result)
        patch["hints"] = hints or {"stones": {}, "ganon": None}
    # House of Skulltula: the father names each shuffled reward (ModBuilder._skulltula_texts), {count: item}
    patch["skulltula_rewards"] = {str(n): c["item"] for n in SKULLTULA_REWARDS for c in chests
                                  if c["location"] == SKULLTULA_REWARD_LOCATION.format(n)}
    # chain items given at the start: the first steps, in order (Link owns nothing else yet)
    patch["start_items"] = progressive_start(patch["start_items"], progressive_chains(patch))
    # progressive gifts (PC-built mod): their events get questions instead of a plain text change
    patch["gift_progressive"] = progressive_gifts(patch, world.gift_edits)
    for flow, entries in patch["gift_progressive"].items():
        events = {e[0] for e in entries}
        kept = [e for e in patch["gift_changes"].get(flow, []) if e[0] not in events]
        if kept:
            patch["gift_changes"][flow] = kept
        else:
            patch["gift_changes"].pop(flow, None)
    return patch


# Ground items (pickups, Gold Skulltula drops) of a PC-built mod: a chain item always gives the last step of its chain,
# and the pickup script (Dm_SY_Get) brings it back to the step Link has reached (ModBuilder._progressive_ground).
# If the script did nothing, Link would have more than the logic counts, never less.
def ground_chain(item: str, chains: list[list[str]], ground: set[str] | list[str]) -> list[str] | None:
    return next((c for c in chains if item in c and c[-1] in ground), None)


def ground_chains(chests: list[dict], world: World) -> list[list[list[str]]]:
    """[[[step, pouch name], ...]] of the chains with a copy on the ground."""
    items = {c["item"] for c in chests if c.get("pickup") or c.get("skulltula") or c.get("pot")}
    return [[[s, world.progressive_pouch.get(s, s)] for s in c] for c in world.progressive
            if c[-1] in world.ground and items & set(c)]


# Progressive items in a PC-built mod (chests only): the chest becomes an Obj_TBox_A_06 ("if Link owns
# Drop__CheckActor, give Drop__DropActor_Substitute"; a plain A_01 chest ignores the condition, validated in game
# 2026-11-15). The builder picks Obj_TBox_A_06 or Obj_TBox_A_06_NoBake from the chest's own type.
PROGRESSIVE_CHEST = "__progressive_chest"
OCARINA_FAIRY, OCARINA_TIME = "Item_Ocarina_Fairy", "Item_Ocarina_Time"


def progressive_chest(item: str, chains: list[list[str]], pouch: dict[str, str] | None = None) -> dict[str, Any] | None:
    """Chest fields for an item of a progressive chain, or None: every copy gives the step after the best one Link
    owns, and the chest shows that step (model, get window).
    - 2 steps: Obj_TBox_A_06 ("if Link owns CheckActor, give Substitute, else DropActor"; PROGRESSIVE_CHEST = True).
    - 3 steps: a copy of that chest per chain whose AI has a third holder with step 3 (ainb_graph.three_step_chest;
      PROGRESSIVE_CHEST = the chain as [[step, pouch name]], see progressive_chest_gyaml). To validate in game.
    pouch = name of a step in Link's pouch when it differs (Weapon_Range_Bow for Item_Range_Bow)."""
    pouch = pouch or {}
    for chain in chains:
        if item not in chain:
            continue
        marker: Any = True if len(chain) == 2 else [[s, pouch.get(s, s)] for s in chain]
        return {"Drop__DropActor": chain[0], "Drop__CheckActor": pouch.get(chain[0], chain[0]),
                "Drop__DropActor_Substitute": chain[1], PROGRESSIVE_CHEST: marker}
    return None


# Bombs or bombchus in a chest without a bomb bag: the game gives the small bag with them (RSDB PouchActorInfo
# Item_Bomb / Item_Bombchu: SmallBagActor = Item_BombBag_Small; reported in game 2026-11-29, a chest's 5 bombs gave
# the bag). The chest becomes conditional, as the native menu does at the source: "Link owns bombs (Item_Bomb in the
# pouch)? the bombs : a blue rupee". The pouch only counts the biggest bomb bag, so the bag cannot be the test; with a
# bag and no bomb left the chest gives the rupee [files].
BOMB_CHEST_TEST, BOMB_CHEST_FALLBACK = "Item_Bomb", "TBox_Rupee_Blue"


def bomb_chest(item: str) -> dict[str, Any]:
    return {"Drop__DropActor": BOMB_CHEST_FALLBACK, "Drop__CheckActor": BOMB_CHEST_TEST,
            "Drop__DropActor_Substitute": item, PROGRESSIVE_CHEST: True}


THREE_STEP_CHEST_PREFIX = "Obj_OoTRR_TBox3_"
# Big chests (A_02, and A_03: the boss key chests) keep their own actor: a conditional copy of their pack with the
# A_06 AI (ModBuilder._write_conditional_chests). Turned into an A_06 they became small chests, and the Forest Temple
# boss key chest no longer turned with its room (reported 2026-12-07).
BIG_CHESTS = ("Obj_TBox_A_02", "Obj_TBox_A_02_NoBake", "Obj_TBox_A_03", "Obj_TBox_A_03_NoBake")
BIG_CONDITIONAL_PREFIX = "Obj_OoTRR_TBoxC"


def progressive_chest_gyaml(marker: Any, old: str) -> str:
    """Actor type of a progressive chest (PROGRESSIVE_CHEST value): Obj_TBox_A_06 for 2 steps, the chain's own copy
    of it for 3 steps (named after step 1); `_NoBake` kept from the chest's own type. A big chest gets its own
    conditional copy: Obj_OoTRR_TBoxC_A_03_NoBake (2 steps), Obj_OoTRR_TBox3_<step 1>_A_03_NoBake (3 steps).
    Idempotent (tools.verify passes the built type back as `old`)."""
    if old.startswith((BIG_CONDITIONAL_PREFIX, THREE_STEP_CHEST_PREFIX)):
        old = next((b for b in BIG_CHESTS if old.endswith(b.removeprefix("Obj_TBox"))), old)
    if old in BIG_CHESTS:
        suffix = old.removeprefix("Obj_TBox")
        if marker is True:
            return BIG_CONDITIONAL_PREFIX + suffix
        return THREE_STEP_CHEST_PREFIX + marker[0][0].removeprefix("Item_") + suffix
    base = "Obj_TBox_A_06" if marker is True else THREE_STEP_CHEST_PREFIX + marker[0][0].removeprefix("Item_")
    return base + "_NoBake" if old.endswith("NoBake") else base


# An ice trap chest (Obj_TBox_A_04) has no item holder and never reads Drop__DropActor: its location becomes a plain
# chest, whatever item it gets. A progressive or bomb item turns it into a conditional chest instead.
TRAP_CHEST_ACTOR = "Obj_TBox_A_01"
# A chest that gets an ice trap (world.ICE_TRAP) and is not a trap already: ModBuilder turns it into one
ICE_TRAP_CHEST = "__ice_trap"


def _source(chest: dict) -> str | None:
    """How a PC-built mod makes this location progressive: "start", "gift", "song", "chest", "ground", "scrub",
    "moat", or None. The Song of Time's location is also given directly at the moat (World.moat_items): not progressive.
    A location given by the intro (World.start_location_names) gives the chain's first steps (progressive_start)."""
    if chest.get("start"):
        return "start"
    # the Ocarina of Time's location (ModBuilder.moat_progressive); not the ocarinas, which its scenes give as placed
    if chest.get("location") == OCARINA_OF_TIME_LOCATION and not chest["item"].startswith("Item_Ocarina_"):
        return "moat"
    if chest.get("gift"):
        return "gift"
    if chest.get("song"):
        return "song" if chest["location"] != SONG_OF_TIME_LOCATION else None
    if chest.get("scrub"):
        return "scrub"
    if chest.get("shop"):
        return "shop"  # sells the chain's last step, put right after the purchase (ModBuilder._progressive_shop)
    if chest.get("hashes") and not any(chest.get(k) for k in ("pickup", "scrub", "skulltula", "pot", "shop", "ocarina")):
        return "chest"
    if chest.get("pickup") or chest.get("skulltula") or chest.get("pot"):
        return "ground"
    return None


def progressive_location(loc: Location) -> bool:
    """`_source` of a Location is not None: a chain item placed there is given as the next step."""
    return (loc.gift or bool(loc.pickup) or loc.scrub or loc.skulltula or loc.pot or bool(loc.shop)
            or (loc.is_chest and not loc.ocarina)
            or (loc.kind == "song" and loc.name != SONG_OF_TIME_LOCATION))


def progressive_start(items: list[str], chains: list[list[str]]) -> list[str]:
    """Items added by the intro: the copies of a progressive chain become its first steps, in order."""
    out = list(items)
    for chain in chains:
        at = [i for i, item in enumerate(out) if item in chain]
        for k, i in enumerate(at):
            out[i] = chain[min(k, len(chain) - 1)]
    return out


def progressive_songs(patch: dict[str, Any]) -> dict[str, list[list[str]]]:
    """{vanilla song: [[step, pouch name], ...]}: song locations holding an item of a progressive chain
    (ModBuilder.song_progressive), given as the next step like the gifts."""
    pouch = patch.get("progressive_pouch") or {}
    chains = {item: chain for chain in progressive_chains(patch) for item in chain}
    return {c["vanilla"]: [[s, pouch.get(s, s)] for s in chains[c["item"]]] for c in patch["chests"]
            if _source(c) == "song" and c["item"] in chains}


def progressive_moat(patch: dict[str, Any]) -> list[list[str]]:
    """[[step, pouch name], ...] if the Ocarina of Time's location holds an item of a progressive chain, else []."""
    pouch = patch.get("progressive_pouch") or {}
    chains = {item: chain for chain in progressive_chains(patch) for item in chain}
    return next(([[s, pouch.get(s, s)] for s in chains[c["item"]]] for c in patch["chests"]
                 if _source(c) == "moat" and c["item"] in chains), [])


def _sources(patch: dict[str, Any], chain: list[str]) -> list[str | None]:
    return [_source(c) for c in patch["chests"] if c["item"] in chain]


def progressive_chains(patch: dict[str, Any]) -> list[list[str]]:
    """Chains made progressive in a PC-built mod. A chain whose level the logic needs (`progressive_logic`:
    Hookshot, strength) only when every copy is in a chest, a gift or on the ground: others give it as placed,
    and a chest opened first would give step 1 again before such a location's step 1 (Hookshot twice, the logic
    counting a Longshot). With fixed items the logic's count never exceeds the real level.
    Multiworld (`progressive_remote`): the copies found in other worlds are given as the next step by the bridge
    (`mw_items.ItemGiver`), so only the copies of this world matter (`multiworld.fixed_chains`: the same rule)."""
    logic = set(patch.get("progressive_logic") or ()) | set(patch.get("progressive_whole") or ())
    out = []
    for chain in patch.get("progressive") or []:
        if chain[0] in logic:
            where = _sources(patch, chain)
            started = sum(item in chain for item in patch.get("start_with") or [])  # copies taken out of the pool
            if not all(where) or (len(where) + started != len(chain) and not patch.get("progressive_remote")):
                continue
        out.append(chain)
    return out


def progressive_scrubs(patch: dict[str, Any]) -> dict[str, list[list[str]]]:
    """Progressive chain steps sold by PC-built scrub shops, with their pouch names."""
    pouch = patch.get("progressive_pouch") or {}
    chains = {step: chain for chain in progressive_chains(patch) for step in chain}
    out = {}
    for chest in patch["chests"]:
        chain = chains.get(chest["item"])
        if chest.get("scrub") and chain:
            out[chest["item"]] = [[step, pouch.get(step, step)] for step in chain]
    return out


def progressive_gifts(patch: dict[str, Any], gift_edits: dict[str, list]) -> dict[str, list]:
    """{flow: [[event, parameter, vanilla text, [[item, pouch name], ...]]]}: gift steps of a PC-built mod that
    become questions ("does Link own the last step? ... the first one?") leading to copies of the step that give
    the next step (ModBuilder._progressive_gift). gift_edits = World.gift_edits ({location: [(flow, event,
    parameter, vanilla text)]}); every variant of the gift gets its questions, whatever its vanilla item."""
    pouch = patch.get("progressive_pouch") or {}
    # bow / slingshot with a copy given as placed (scrub): the gifts too. Link may own the big quiver without the bow,
    # and the questions (from the last step down) would never give it
    kept = set(patch.get("progressive_kept") or ())
    chains = {item: chain for chain in progressive_chains(patch) for item in chain
              if chain[0] not in kept or all(_sources(patch, chain))}
    out: dict[str, list] = {}
    for chest in patch["chests"]:
        if _source(chest) != "gift":
            continue
        chain = chains.get(chest["item"])
        if not chain and chest.get("remote"):
            continue
        for flow, event, param, old in gift_edits.get(chest["location"], []):
            # any other item: the scene only loads the actors of its own gift (naming another one crashed the game),
            # so it is a one-step chain that ModBuilder._progressive_gift gives silently
            steps = chain or ([chest["item"]] if chest["item"] != old else None)
            if steps:
                out.setdefault(flow, []).append([event, param, old, [[s, pouch.get(s, s)] for s in steps]])
    return out


def chest_changes(patch: dict[str, Any]) -> dict[int, dict]:
    """Modifications d'acteurs pour le ModBuilder : {hash: {champ: valeur ou None}}.

    Un coffre qui garde son objet d'origine n'est pas touché. Sinon on change
    Drop__DropActor, et on retire l'événement s'il appartenait à l'objet
    d'origine (sinon l'animation de l'ancien objet se joue, ex. l'épée dans le dos)."""
    changes: dict[int, dict] = {}
    chains = progressive_chains(patch)
    for chest in patch["chests"]:
        if chest.get("pickup") or chest.get("scrub") or chest.get("skulltula") or chest.get("pot") or chest.get("shop"):
            continue
        if chest["item"] == ICE_TRAP:
            if not chest.get("trap"):  # a vanilla trap chest keeps its trap: left as it is
                for h in chest["hashes"]:
                    changes[int(h)] = {ICE_TRAP_CHEST: True}
            continue
        if chest.get("remote"):  # multiworld: another player's item (multiworld.slot_patch)
            for h in chest["hashes"]:
                changes[int(h)] = {"Drop__DropActor": chest["remote"].get("actor", chest["item"]),
                                   "GetEventName": chest["remote"]["event"]}
                if chest.get("trap"):
                    changes[int(h)]["Gyaml"] = TRAP_CHEST_ACTOR
            continue
        chain = next((c for c in chains if chest["item"] in c), None)
        progressive = chain and progressive_chest(chest["item"], chains, patch.get("progressive_pouch"))
        if not progressive and chest["item"].startswith(BOMB_ITEM_PREFIX):
            progressive = bomb_chest(chest["item"])
        if chest["item"] == chest["vanilla"] and not progressive and not chest.get("trap"):
            if chest.get("own_event"):  # Archipelago: reported (multiworld._report_own)
                for h in chest["hashes"]:
                    changes[int(h)] = {"GetEventName": chest["own_event"]}
            continue
        change = {"Drop__DropActor": chest["item"]}
        if chest.get("fixed_actor"):
            change["DropViewActor"] = None  # the Lens of Truth would still show the vanilla item
        # a progressive chest may give another item than the placed one: no item event (drop) either way
        if chest["event"] == "drop" and (chest["item"] != chest["vanilla"] or progressive):
            change["GetEventName"] = None
        key = keys_mod.chest_change(chest["item"], chest.get("key_dungeon"), chest["event"], chest.get("location"))
        if key:  # dungeon key: the game's key in its own dungeon, otherwise a "door key" + the chest event
            change.update(key)
        if chest.get("conditional"):
            # The A_06 AI runs its test whatever the fields: with Drop__CheckActor empty it falls back to a default
            # actor and may take the substitute branch, so both branches give the item and the vanilla test stays.
            change["Drop__DropActor_Substitute"] = change["Drop__DropActor"]
        if progressive:
            change.update(progressive)
        elif chest["item"] == OCARINA_FAIRY:  # never back from the Ocarina of Time to the Fairy Ocarina
            change.update({"Drop__DropActor": OCARINA_FAIRY, "Drop__CheckActor": OCARINA_TIME,
                           "Drop__DropActor_Substitute": OCARINA_TIME, PROGRESSIVE_CHEST: True})
        if chest.get("own_event"):  # Archipelago: the player's own item, reported (multiworld._report_own); a key
            change["GetEventName"] = chest["own_event"]  # of another dungeon is counted by that event too
        if chest.get("trap") and PROGRESSIVE_CHEST not in change:
            change["Gyaml"] = TRAP_CHEST_ACTOR
        for h in chest["hashes"]:
            changes[int(h)] = change
    _chest_looks(patch, changes)
    return changes


def _chest_looks(patch: dict[str, Any], changes: dict[int, dict]) -> None:
    """Setting chest_appearance: the look of every chest (chests.LOOK), another player's item having its own. A trap
    chest is left alone; the builder ignores the hashes that are not chest actors."""
    for chest in patch["chests"]:
        look = chest.get("look")
        if not look or chest["item"] == ICE_TRAP or any(chest.get(k) for k in ("pickup", "scrub", "skulltula", "pot",
                                                                              "shop")):
            continue
        for h in chest["hashes"]:
            change = changes.setdefault(int(h), {})
            change[chests_mod.LOOK] = chests_mod.AP if chest.get("remote") else look
            if change.get("Gyaml") == TRAP_CHEST_ACTOR:  # the look sets the chest's type
                del change["Gyaml"]
    for h, look in (patch.get("chest_looks") or {}).items():
        changes.setdefault(int(h), {})[chests_mod.LOOK] = look


def _key_chest_looks(world: World) -> dict[str, str]:
    """The key chests that are not locations (vanilla keys): {hash: look}."""
    looks = {}
    taken = {int(h) for loc in world.shuffled_locations() for h in loc.hashes}
    for kd in world._all_key_dungeons.values():
        for look, entries in ((chests_mod.KEY, kd.small), (chests_mod.BOSS, [kd.boss_key] if kd.boss_key else [])):
            looks.update({str(e["hash"]): look for e in entries if int(e["hash"]) not in taken})
    return looks


SCRUB_FIELDS = ("ScrubBusiness_ShopItemActorName0", "ScrubBusiness_ShopItemActorName1",
                "ScrubBusiness_ShopItemActorName2")


def scrub_changes(patch: dict[str, Any], price: int | None = None) -> tuple[dict[int, dict], dict[str, int]]:
    """Peste Mojo mélangées : ({hash: champs de l'acteur}, {objet vendu: prix}). L'acteur garde son
    script (TalkEventName) ; le premier article devient l'objet placé, les autres disparaissent."""
    from .world import SCRUB_PRICE, shop_price

    changes: dict[int, dict] = {}
    sales: dict[str, int] = {}
    settings = patch.get("settings") or {}
    for loc in patch["chests"]:
        if not loc.get("scrub"):
            continue
        # scrub_prices: same price as the native module would compute for this seed and location
        item = (loc.get("remote") or {}).get("actor", loc["item"])  # multiworld: that location's key
        sales[item] = price or (shop_price(settings, int(patch.get("seed", 0)), loc["index"], SCRUB_PRICE,
                                                  "scrub_prices") if "index" in loc else SCRUB_PRICE)
        for h in loc["hashes"]:
            changes[int(h)] = {SCRUB_FIELDS[0]: item, SCRUB_FIELDS[1]: None, SCRUB_FIELDS[2]: None}
    return changes, sales


def skulltula_changes(patch: dict[str, Any], pickups: dict[str, str]) -> dict[int, dict]:
    """Skulltulas d'or : {hash: {"Drop__DropActor": acteur lâché}}. Objet qui a sa version au sol
    (cœur, rubis, jeton) : cette version ; sinon un objet ramassable sur mesure, ajouté à `pickups`
    (même numérotation que pickup_changes)."""
    native = patch.get("ground_native", {})
    changes: dict[int, dict] = {}
    # pickups of their own (not shared with the freestanding items), copies of the Gold Skulltula token (TOKEN_BASE:
    # its AI, physics and attention; ModBuilder adds DefaultAutoGet): a Heart Container's copy fell like a recovery
    # heart and needed a button, and the token's physics alone made it fall through the floor; the token copy floats
    # and is taken on contact [game, Longshot v4.0.0, 2026-12-07: HC GS 1, HC GS 2]
    made: dict[str, str] = {}
    for loc in patch["chests"]:
        if loc.get("skulltula") and loc.get("own_pickup"):  # Archipelago: reported (multiworld._report_own)
            actor = own_pickup(patch, pickups, loc, TOKEN_BASE)
            for h in loc["hashes"]:
                changes[int(h)] = {"Drop__DropActor": actor}
            continue
        if not loc.get("skulltula") or loc["item"] == loc["vanilla"]:
            continue
        if loc.get("remote"):
            actor = remote_pickup(patch, pickups, loc, TOKEN_BASE)
            for h in loc["hashes"]:
                changes[int(h)] = {"Drop__DropActor": actor}
            continue
        item = ground_item(loc, patch)
        if item in native:
            actor = native[item]
        elif item in made:
            actor = made[item]
        else:
            actor = f"{PICKUP_PREFIX}{len(pickups):03d}"
            pickups[actor] = f"{item}@{TOKEN_BASE}"
            made[item] = actor
        for h in loc["hashes"]:
            changes[int(h)] = {"Drop__DropActor": actor}
    return changes


OWN_PICKUP = "OWN%"  # pickup spec: an item that carries its pickup's own name (ModBuilder._write_pickups)


def pot_flag(actor: str) -> str:
    """Saved flag set when the pot holding the pickup `actor` has its item taken."""
    return "OoTRR_Pot_" + actor.rsplit("_", 1)[1]


def silent_item(item: str) -> bool:
    """Rupees from a shuffled object are picked up without the get event, so Link does not stop: the game adds them
    itself and sets IsGet.<pickup> (ModBuilder.silent_pickups)."""
    return item.startswith("TBox_Rupee_")


def pickup_flag(actor: str, item: str) -> str:
    """Saved flag saying the item of the pot holding the pickup `actor` was taken."""
    return f"IsGet.{actor}" if silent_item(item) else pot_flag(actor)


def pot_own_pickups(pickups: dict[str, str]) -> dict[str, tuple[str, str]]:
    """{pickup actor: (item, saved flag)} of the pickups tracked one by one (pots, and the multiworld's remote
    pickups, whose spec is OWN%PLACEHOLDER%MODEL: `remote_pickup`)."""
    return {a: (s.split("@", 1)[0][len(OWN_PICKUP):].split("%", 1)[0], pot_flag(a))
            for a, s in pickups.items() if s.startswith(OWN_PICKUP)}


TOKEN_BASE = "Obj_Token_Gold"  # Gold Skulltula drops are copies of the token (skulltula_changes)


def remote_pickup(patch: dict[str, Any], pickups: dict[str, str], loc: dict[str, Any], base: str = "") -> str:
    """Multiworld: a ground location holding another player's item (`loc["remote"]`, multiworld.slot_patch) drops a
    pickup of its own: the placeholder's pouch row (nothing goes to the pouch) with the owner's item's look. Its
    pickup script sets its own saved flag (as a pot's: a pot then shows as emptied), raises the location's saved Int
    for the bridge and says "You found Bob's X!" (ModBuilder.mw_pickups, `_ground_pre_add`)."""
    from .multiworld import REMOTE_PLACEHOLDER, remote_pickup_actor
    # named to sort after every vanilla PouchActorInfo row, as the remote chest items (multiworld.remote_actor)
    actor = remote_pickup_actor(loc["index"])
    pickups[actor] = f"{OWN_PICKUP}{REMOTE_PLACEHOLDER}%{loc['remote']['item']}" + (f"@{base}" if base else "")
    patch.setdefault("mw_pickups", {})[actor] = loc["remote"]["actor"]
    return actor


def own_pickup(patch: dict[str, Any], pickups: dict[str, str], loc: dict[str, Any], base: str = "") -> str:
    """Archipelago: a ground location holding the player's own item (`loc["own_pickup"]`, multiworld._report_own)
    drops a pickup of its own, named as a remote one (`remote_pickup_actor`): its pickup script sets its saved flag
    (`pot_flag`, watched by the bridge), then gives the item as the pots tracked one by one do (a step of a
    progressive chain by Link's level, ModBuilder._ground_pre_add)."""
    from .multiworld import remote_pickup_actor

    actor = remote_pickup_actor(loc["index"])
    pickups[actor] = f"{OWN_PICKUP}{ground_item(loc, patch)}" + (f"@{base}" if base else "")
    return actor


def pot_changes(patch: dict[str, Any], pickups: dict[str, str]) -> dict[int, dict]:
    """Shuffled pots, crates, grass and rocks: {hash: {"Drop__DropActor": dropped actor}}, like skulltula_changes.
    Always written, even for the vanilla item: a vanilla one drops from its table."""
    changes: dict[int, dict] = {}
    made: dict[str, str] = {v: k for k, v in pickups.items()}
    generic = patch["pot_generic"] = {}  # {pickup actor: item} of the pots' pickups that are not tracked one by one
    tint = bool((patch.get("settings") or {}).get("unchecked_tint"))
    once = Counter(c["item"] for c in patch["chests"])
    chained = {step for chain in patch.get("ground_chains") or [] for step, _ in chain}
    # the steps of the chains without a weapon (a weapon chain's pickup has its own small bag, see WEAPON_DROPS)
    tracked_chain = {step for chain in patch.get("ground_chains") or []
                     if not chain[0][1].startswith("Weapon_") for step, _ in chain}
    def pot(loc: dict[str, Any], flag: str) -> dict:
        # respawn: the pot comes back, holding its item, until the flag says it was taken; then it is gone.
        value = {"tint": tint, "respawn": True, "flag": flag}
        look = loc.get("pot_look")
        if look:  # setting breakable_appearance; junk keeps its look (yellow with unchecked_tint)
            look = chests_mod.AP if loc.get("remote") else look
            if look != chests_mod.JUNK:
                value["look"] = look
        return value

    for loc in patch["chests"]:
        if not loc.get("pot"):
            continue
        if loc.get("remote") or loc.get("own_pickup"):  # its own pickup and flag, as a pot tracked one by one
            actor = (remote_pickup if loc.get("remote") else own_pickup)(patch, pickups, loc)
            flag = pot_flag(actor) if loc.get("remote") else pickup_flag(actor, ground_item(loc, patch))
            for h in loc["hashes"]:
                changes[int(h)] = {"Drop__DropActor": actor, "__pot": pot(loc, flag)}
            continue
        item = ground_item(loc, patch)
        # A unique item (or a weapon chain): its IsGet flag tells it was taken (a weapon chain: the last step's, so the
        # pot keeps the item until that step is owned). Everything else (rupees, hearts, keys, several copies, a step of
        # a progressive chain, whose copies cannot be told apart) gets a pickup of its own, whose name the pickup script
        # reads to set this pot's saved flag (ModBuilder.pot_own, OWN_PICKUP). Only rupees have the rupee physics
        # natively; the other items are custom pickups, which get it (ModBuilder.PICKUP_PHYSICS) so a pot's drop
        # cannot stay stuck in a wall
        by_flag = item.startswith("Item_") and item not in tracked_chain and (
            loc["item"] in chained or (loc["item"] == item and once.get(item) == 1))
        if not by_flag:
            actor = f"{PICKUP_PREFIX}{len(pickups):03d}"
            pickups[actor] = f"{OWN_PICKUP}{item}"
            flag = pickup_flag(actor, item)
        else:  # a pickup shared by every pot holding this item: ModBuilder.pot_generic
            actor = made.get(item)
            if actor is None:
                actor = made[item] = f"{PICKUP_PREFIX}{len(pickups):03d}"
                pickups[actor] = item
            generic[actor] = item
            flag = f"IsGet.{item}"
        for h in loc["hashes"]:
            changes[int(h)] = {"Drop__DropActor": actor, "__pot": pot(loc, flag)}
    return changes


DROP_TABLE_PREFIX = "OoTRR_Drop_"
# a weapon step dropped by a Skulltula: a pickup of its small bag with the weapon's look ("ITEM%MODEL",
# ModBuilder._write_pickups); the pickup script gives the weapon and the bag, the window naming the weapon
# (ModBuilder._ground_pre_add). A pickup of the bow itself froze Link in the get animation [game] (2026-11-28)
WEAPON_DROPS = {"Item_Range_Bow": "Item_Quiver_Small", "Item_Range_SlingShot": "Item_BulletBag_Small"}


def progressive_drops(patch: dict[str, Any], pickups: dict[str, str]) -> tuple[list[dict], dict[int, dict]]:
    """Gold Skulltulas holding a copy of a chain: the item on the ground and in Link's hands is the step he gets.
    Returns ([{"marker": table, "steps": [[pickup actor, pouch name, table], ...]}], map changes {hash: fields}).
    - a pickup for every step (added to `pickups`, as skulltula_changes does) and a drop table per step, plus the
      chain's "marker" table (its last step): ModBuilder._write_progressive_drops adds them to the Skulltula;
    - on the map, the Skulltula loses Drop__DropActor (it beats any table) and gets Drop__DropTable = the marker;
    - its AI writes Drop__DropTableOverWrite = the table of the step Link gets next (ainb_graph.progressive_drop_ai).
    The pickup script still corrects a last step (ModBuilder.GROUND_FLOWS)."""
    made: dict[str, str] = {v: k for k, v in pickups.items()}
    drops, changes = [], {}
    for chain in patch.get("ground_chains") or []:
        items = {s[0] for s in chain}
        spots = [c for c in patch["chests"] if c.get("skulltula") and c["item"] != c["vanilla"] and c["item"] in items
                 and not c.get("own_pickup")]
        if not spots:
            continue
        marker = f"{DROP_TABLE_PREFIX}{len(drops)}"
        steps = []
        for k, (item, pouch) in enumerate(chain):
            spec = f"{WEAPON_DROPS[item]}%{item}" if item in WEAPON_DROPS else item
            if spec not in made:
                made[spec] = f"{PICKUP_PREFIX}{len(pickups):03d}"
                pickups[made[spec]] = spec
            steps.append([made[spec], pouch, f"{marker}_{k}"])
        drops.append({"marker": marker, "steps": steps})
        for c in spots:
            for h in c["hashes"]:
                changes[int(h)] = {"Drop__DropActor": None, "Drop__DropTable": marker}
    return drops, changes


PICKUP_PREFIX = "ZZ_OoTRR_Pickup_"


def ground_item(loc: dict[str, Any], patch: dict[str, Any] | None = None) -> str:
    """Item given by a ground item (pickup, Gold Skulltula drop): a small key is the game's key item, added by the
    game to the dungeon of the current map (World.ground_key only puts a key in its own dungeon) [game]. An item of
    a progressive chain: the chain's last step (`ground_chains`)."""
    key = keys_mod.parse_item(loc["item"])
    if key is None:
        for chain in (patch or {}).get("ground_chains") or []:
            if loc["item"] in [step for step, _ in chain]:
                return chain[-1][0]
        return loc["item"]
    if key[0] != keys_mod.SMALL or loc.get("key_dungeon") != key[1]:
        raise ValueError(f"{loc['location']}: {loc['item']} cannot be given by a ground item")
    return keys_mod.GAME_ITEM[keys_mod.SMALL]


def pickup_changes(patch: dict[str, Any]) -> tuple[dict[int, dict], dict[str, str]]:
    """Cœurs posés au sol : (changements de type d'acteur {hash: {"Gyaml": ...}}, objets sur mesure {nom: objet}).

    Cœur, réceptacle ou rubis : on remet le vrai objet au sol du jeu. Autre objet : un objet
    ramassable sur mesure (copie du réceptacle) qui porte le nom de l'objet à donner."""
    native = patch.get("ground_native", {})
    changes: dict[int, dict] = {}
    pickups: dict[str, str] = {}
    for loc in patch["chests"]:
        if loc.get("pickup") and loc.get("own_pickup"):  # Archipelago: reported (multiworld._report_own)
            actor = own_pickup(patch, pickups, loc)
            for h in loc["hashes"]:
                changes[int(h)] = {"Gyaml": actor}
            continue
        if not loc.get("pickup") or loc["item"] == loc["vanilla"]:
            continue
        if loc.get("remote"):
            actor = remote_pickup(patch, pickups, loc)
            for h in loc["hashes"]:
                changes[int(h)] = {"Gyaml": actor}
            continue
        item = ground_item(loc, patch)
        if item in native:
            actor = native[item]
        else:
            actor = f"{PICKUP_PREFIX}{len(pickups):03d}"
            pickups[actor] = item
        for h in loc["hashes"]:
            changes[int(h)] = {"Gyaml": actor}
    return changes, pickups
