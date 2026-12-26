"""Archipelago support: what the APWorld needs from the randomizer, without importing Archipelago itself.

The APWorld (`apworld/ootrr_remake/`, built by `python -m ootrr.tools.build_apworld`) carries a copy of the logic
modules (this one included) and calls them from Archipelago's World hooks. Everything here is plain Python, so the
tests run without Archipelago.

- **Names and ids** (`data/archipelago.json`): Archipelago names every item and location with a fixed number. Items
  are named in English (`item_names`: actor -> name; actors that share a name, such as a tunic's logic alias and its
  pouch actor, give it once, `canonical` says which actor a received item is). Ids are only ever added
  (`tools.build_apworld --ids`): a released id never changes meaning.
- **Inventory** (`apply`, `RuleState`): the randomizer's rules ask `state.has(logic name, n)`. Archipelago keeps one
  inventory per player, a Counter (`CollectionState.prog_items[player]`); the logic counters live in it under
  prefixed keys, so they never meet an item name: `L:<logic>`, and for items with a level (the highest counts) the
  count of each actor, `a:<actor>`, to take one away again.
- **Time travel**: the APWorld always plays with `free_time_travel` (the Master Sword sends Link back to childhood at
  any time, the randomizer's default), so both ages use the whole inventory. Without it, the child may only use
  what he found as child until the Forest Temple (`search.State`); in Archipelago an item from another world arrives
  at any time, so it would count for the adult only. Tried (2026-12-07, Archipelago 0.6.8): counting an item not
  placed yet for the child as well made Archipelago's fill place it where only the adult goes, and the seed was
  unbeatable (1 seed in 3 with many shuffled locations); counting it for the adult only is sound, but the fill then
  ran out of child locations (5 seeds in 6). OoTRR's own multiworld retries a failed fill; Archipelago does not.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

from . import keys as keys_mod
from . import settings as settings_mod
from .world import DATA_DIR, World

GAME = "Ocarina of Time Remake"
TABLE_FILE = "archipelago.json"
ITEM_ID_BASE = 7_315_000_000  # ids: items from here, locations from LOCATION_ID_BASE (both under 2**53)
LOCATION_ID_BASE = 7_316_000_000

FULL = "L:"  # logic counter
RAW = "a:"  # actor count of an item with a level

# settings the APWorld does not offer: Archipelago's own options replace them, or a multiworld does not support them
# yet (multiworld.build_worlds), or they are internal
NOT_OPTIONS = {
    "logic": "glitchless",  # logic = none is not supported in a multiworld
    "accessibility": None,  # Archipelago's accessibility option (full -> all, minimal -> beatable)
    "open_kakariko": False,  # settings.GAME_LOCKED
    "spawn_point": 0,  # internal, drawn by starting.resolve
    "start_with": "",  # Archipelago's own start_inventory option
    "precompleted_mask": 0,  # internal, drawn by starting.resolve from precompleted_dungeons
    "free_time_travel": True,  # see "Time travel" above
    "shuffle_master_sword": False,  # not supported yet: the APWorld has its own region search
    "swordless_adult": False,
    "key_locations": "ground",  # not a choice any more (settings_ui.FORCED)
    "skip_cutscenes": "safe",  # not a choice any more (settings_ui.FORCED)
}
# integer settings without a fixed range: the count of a condition (its upper limit depends on the condition)
COUNT_RANGE = (0, max(settings_mod.COUNT_LIMITS.values()))
PLAYER_NAME_MAX = 16  # Archipelago's limit for a slot name
# our choices Archipelago would take for one of its own words: `random` in a YAML (and in the Launcher's template) is
# Archipelago's draw among all the choices, never a choice of that name
AP_CHOICE_NAMES = {"random": "randomized"}


# ---- names and ids --------------------------------------------------------------------------------------------------

class Table:
    """`data/archipelago.json`: English item names, ids of items and locations."""

    def __init__(self, raw: Mapping[str, Any]) -> None:
        self.item_names: dict[str, str] = dict(raw["item_names"])  # actor -> name
        self.canonical: dict[str, str] = dict(raw.get("canonical", {}))  # name -> actor, for names given twice
        self.item_ids: dict[str, int] = {k: int(v) for k, v in raw.get("item_ids", {}).items()}
        self.location_ids: dict[str, int] = {k: int(v) for k, v in raw.get("location_ids", {}).items()}
        self.actors: dict[str, str] = {}  # name -> actor
        for actor, name in self.item_names.items():
            self.actors.setdefault(name, actor)
        self.actors.update(self.canonical)

    def name(self, actor: str) -> str:
        try:
            return self.item_names[actor]
        except KeyError:
            raise KeyError(f"{TABLE_FILE}: no English name for the item {actor!r}") from None

    def actor(self, name: str) -> str:
        return self.actors[name]


def load_table(data_dir: Path | str = DATA_DIR) -> Table:
    with (Path(data_dir) / TABLE_FILE).open(encoding="utf-8") as fh:
        return Table(json.load(fh))


# settings that reach every location and item name (union, `all_names`)
NAME_PROBES: tuple[dict[str, Any], ...] = (
    {},
    {"shuffle_hearts": "all", "shuffle_scrubs": True, "shuffle_shops": "4", "shuffle_skulltulas": "all",
     "shuffle_rewards": "shuffled", "shuffle_songs": "shuffle", "shuffle_ocarinas": True, "shuffle_gifts": True,
     "adult_trade_sequence": True, "small_keys": "any_dungeon", "boss_keys": "any_dungeon",
     "ganon_boss_key": "boss_keys", "key_locations": "ground", "maps_compasses": "shuffle",
     "shuffle_pots": "all", "shuffle_crates": "all", "shuffle_grass": "all", "shuffle_rocks": "all",
     "shuffle_pillars": True, "shuffle_boulders": True, "shuffle_beehives": True,
     "shuffle_palm_fruits": True, "shuffle_trees": True, "shuffle_ice": True},
    {"small_keys": "own_dungeon", "boss_keys": "own_dungeon", "key_locations": "chests", "shuffle_songs": "random",
     "gerudo_fortress": "fast", "ganon_boss_key": "stones", "ganon_boss_key_count": 3,
     "skip_child_zelda": True},
    {"small_keys": "removed", "boss_keys": "removed", "maps_compasses": "removed", "shuffle_gifts": False,
     "gerudo_card": "vanilla", "shuffle_hearts": "none", "start_with_consumables": True},
    {"starting_age": "adult", "open_door_of_time": True},
)


def all_names(data_dir: Path | str = DATA_DIR) -> tuple[list[str], list[str]]:
    """(item actors, location names) over `NAME_PROBES`: every item that may be placed and every shuffled location."""
    actors: dict[str, None] = {}
    locations: dict[str, None] = {}
    for probe in NAME_PROBES:
        world = World(settings_mod.build(probe), data_dir)
        for item, _ in world.pool():
            actors[item] = None
        for loc in world.locations.values():
            actors[loc.vanilla] = None
            if loc.shuffle:
                locations[loc.name] = None
        for kd in world.key_dungeons.values():
            actors[keys_mod.item_name(keys_mod.SMALL, kd.game)] = None
            if kd.boss_key:
                actors[keys_mod.item_name(keys_mod.BOSS, kd.game)] = None
    return list(actors), list(locations)


def assign_ids(raw: dict[str, Any], data_dir: Path | str = DATA_DIR) -> list[str]:
    """Gives an id to every item name and shuffled location that has none (never changes a given id). Returns what was
    added. Raises KeyError for an item without an English name."""
    table = Table(raw)
    actors, locations = all_names(data_dir)
    added = []
    item_ids = raw.setdefault("item_ids", {})
    for name in sorted({table.name(a) for a in actors}):
        if name not in item_ids:
            item_ids[name] = ITEM_ID_BASE + 1 + max([v - ITEM_ID_BASE for v in item_ids.values()] or [0])
            added.append(name)
    location_ids = raw.setdefault("location_ids", {})
    for name in locations:
        if name not in location_ids:
            location_ids[name] = LOCATION_ID_BASE + 1 + max([v - LOCATION_ID_BASE for v in location_ids.values()]
                                                            or [0])
            added.append(name)
    return added


# ---- options --------------------------------------------------------------------------------------------------------

def option_specs() -> list[dict[str, Any]]:
    """The randomizer settings offered as Archipelago options, in `settings.SETTINGS` order:
    {"name", "kind": "toggle" | "choice" | "range", "default", "choices" | "range", "title", "doc", "labels"}:
    title, description and value labels as the app shows them (`settings_ui`, English)."""
    from . import settings_ui
    specs = []
    for name, (default, allowed, doc) in settings_mod.SETTINGS.items():
        if name in NOT_OPTIONS:
            continue
        try:
            title, doc = settings_ui.title(name), settings_ui.caption(name)
        except KeyError:
            title = name.replace("_", " ").title()
        spec: dict[str, Any] = {"name": name, "default": default, "title": title, "doc": doc}
        if name == "tricks":  # a set of the names of data/tricks.json
            spec["kind"] = "set"
            spec["doc"] = "Tricks the logic may require. List the ones you accept, e.g. tricks: [lensless_wasteland]. See docs/TRICKS.md"
            spec["default"] = []
            spec["choices"] = list(settings_mod.tricks())
            spec["labels"] = {k: t["title"] + ": " + t["description"] for k, t in settings_mod.tricks().items()}
        elif allowed is bool:
            spec["kind"] = "toggle"
        elif allowed is int:
            spec["kind"] = "range"
            spec["range"] = settings_mod.INT_RANGES.get(name, COUNT_RANGE)
        else:
            spec["kind"] = "choice"
            spec["choices"] = list(allowed)
            spec["labels"] = {str(v): settings_ui.value_label(name, v) for v in allowed}
        specs.append(spec)
    return specs


def ap_choice(value: Any) -> str:
    """A setting's choice as the Archipelago option names it."""
    return AP_CHOICE_NAMES.get(str(value), str(value))


def setting_choice(name: str) -> str:
    """The setting's choice an Archipelago option name stands for."""
    return next((value for value, other in AP_CHOICE_NAMES.items() if other == name), name)


def yaml_value(spec: Mapping[str, Any], value: Any) -> str:
    """An option's value as a YAML scalar Archipelago reads back as it is: choices under their Archipelago names,
    those that are numbers quoted (a bare number is a choice's index: `skulltula_max_reward: '50'`)."""
    if value is True or value is False:
        return "true" if value else "false"
    if spec["kind"] == "set":  # the setting is one comma-separated string
        names = value.split(",") if isinstance(value, str) else list(value)
        return "[" + ", ".join(n.strip() for n in names if n.strip()) + "]"
    if spec["kind"] == "choice":
        value = ap_choice(value)
        if value.isdigit():
            return f"'{value}'"
    return str(value)


def _player_file(player: str, header: list[str], values: Mapping[str, Any], accessibility: str | None,
                 start_inventory: Mapping[str, int], death_link: bool) -> str:
    """A YAML: every option with its description and values, set to `values` (else its default). `player` is
    written as it is (already a YAML scalar)."""
    lines = header + [
        "",
        f"name: {player}  # your slot name (16 characters max)",
        f"game: {GAME}",
        "description: OoTRR (Ocarina of Time Remake randomizer)",
        "",
        f"{GAME}:",
        "  # Archipelago's own options: progression_balancing, accessibility (full: all locations reachable;",
        "  # minimal: only the goal), local_items, non_local_items, start_inventory, exclude_locations, ...",
    ]
    if accessibility:
        lines.append(f"  accessibility: {accessibility}")
    if start_inventory:
        lines.append("  start_inventory:")
        lines += [f"    {json.dumps(item)}: {count}" for item, count in sorted(start_inventory.items())]
    for spec in option_specs():
        lines.append("")
        lines.append(f"  # {spec['title']}: {spec['doc']}")
        if spec["kind"] == "set":
            lines.append("  #   a list of: " + ", ".join(spec["choices"]))
            for value in spec["choices"]:
                lines.append(f"  #   {value}: {spec['labels'][value]}")
        elif spec["kind"] == "choice":
            for value in spec["choices"]:
                lines.append(f"  #   {yaml_value(spec, value)}: {spec['labels'][str(value)]}")
        elif spec["kind"] == "range":
            lo, hi = spec["range"]
            lines.append(f"  #   {lo} to {hi}")
        else:
            lines.append("  #   true / false")
        lines.append(f"  {spec['name']}: {yaml_value(spec, values.get(spec['name'], spec['default']))}")
    lines += ["", "  # DeathLink: when another DeathLink player dies, Link dies too (a fairy in a bottle saves him), and",
              "  # Link's deaths kill them. A received death waits until Link is on a map where Navi",
              "  # offers the way back (outside, the dungeons).", "  #   true / false",
              f"  death_link: {'true' if death_link else 'false'}"]
    return "\n".join(lines) + "\n"


def yaml_template(player: str = "Player{number}") -> str:
    """A player's YAML for Archipelago, every option at its default with its description and values (the
    `.apworld`'s companion in each release: `tools.build_apworld --template`)."""
    header = [
        f"# {GAME}: a player's options for Archipelago. Rename the file, set your name, change what you want,",
        "# then put it in Archipelago's Players folder. Values: the default is written; the others are listed above",
        "# each option. Time travel is always free in Archipelago. Guide: docs/GUIDE.md, section 6b.",
    ]
    return _player_file(player, header, {}, None, {}, False)


def player_name(name: str) -> str:
    """The slot name, trimmed. Raises ValueError for one Archipelago would refuse or rewrite."""
    name = name.strip()
    if not name:
        raise ValueError("Enter your name.")
    if len(name) > PLAYER_NAME_MAX:
        raise ValueError(f"The name is too long ({PLAYER_NAME_MAX} characters max).")
    if "{" in name or "}" in name:  # Archipelago's placeholders ({number}, {player})
        raise ValueError("The name cannot contain { or }.")
    if name.lower() == "archipelago":
        raise ValueError("This name is Archipelago's own.")
    return name


def player_yaml(name: str, values: Mapping[str, Any], death_link: bool = False) -> str:
    """The YAML of a player called `name` who plays with the randomizer settings `values` (the app's): its starting
    items become Archipelago's `start_inventory`; what Archipelago does not offer is left out (`yaml_notes`).
    Raises ValueError (settings.SettingsError included)."""
    name = player_name(name)
    built = settings_mod.build(dict(values))
    table = load_table()
    inventory = Counter(table.name(actor) for actor in built["start_with"].split(",") if actor)
    header = [
        f"# {GAME}: {name}'s options for Archipelago, exported by OoTRR. Put this file in Archipelago's",
        "# Players folder. Guide: docs/GUIDE.md, section 6b.",
    ]
    accessibility = "full" if built["accessibility"] == "all" else "minimal"
    # quoted: a name may hold YAML punctuation
    return _player_file(json.dumps(name, ensure_ascii=False), header, built, accessibility, inventory, death_link)


def yaml_notes(values: Mapping[str, Any]) -> list[str]:
    """What `player_yaml` cannot keep of these settings."""
    notes = []
    if not values.get("free_time_travel", True):
        notes.append("Time travel is always free in Archipelago: Free Time Travel = Off is not exported.")
    if values.get("logic", "glitchless") != "glitchless":
        notes.append("Archipelago always uses the glitchless logic: your Logic setting is not exported.")
    return notes


def resolve_settings(values: Mapping[str, Any], seed: int, accessibility_full: bool = True) -> dict[str, Any]:
    """Randomizer settings from the options' values (setting name -> value as `settings.build` takes it), with what
    the seed draws (starting age, spawn point) as `ootrr.__main__` does. Raises settings.SettingsError."""
    from .starting import resolve

    overrides = {k: v for k, v in NOT_OPTIONS.items() if v is not None}
    overrides.update(values)
    overrides["accessibility"] = "all" if accessibility_full else "beatable"
    return settings_mod.build(resolve(settings_mod.build(overrides), seed))


# ---- boss rewards ---------------------------------------------------------------------------------------------------
# The boss rewards are not Archipelago locations (the pre-fill puts them on the bosses), so the server never sees
# them. The bridge reads the game's `IsGet.<actor>` and publishes the owned ones in the room's data storage, under
# `rewards_key(team, slot)`: {actor: true}, for the trackers (PopTracker pack of OOTRR-Tracker).
REWARD_ACTORS = ("Item_Stone_Forest", "Item_Stone_Fire", "Item_Stone_Water", "Item_Medal_Forest", "Item_Medal_Fire",
                 "Item_Medal_Water", "Item_Medal_Shadow", "Item_Medal_Spirit", "Item_Medal_Light")
REWARD_FLAG = "IsGet.{}"


def rewards_key(team: int, slot: int) -> str:
    return f"ootrr_rewards_{team}_{slot}"


def reward_packet(team: int, slot: int, actor: str) -> dict[str, Any]:
    """Archipelago `Set`: adds `actor` to the player's owned rewards."""
    return {"cmd": "Set", "key": rewards_key(team, slot), "default": {}, "want_reply": False,
            "operations": [{"operation": "update", "value": {actor: True}}]}


# ---- inventory ------------------------------------------------------------------------------------------------------

class Levels:
    """Levelled items of a world: logic name -> [(actor, level)] (`World.collect` keeps the highest level)."""

    def __init__(self, world: World) -> None:
        self.by_logic: dict[str, list[tuple[str, int]]] = {}
        for item in world.items.values():
            if item.logic is not None and item.level is not None:
                self.by_logic.setdefault(item.logic, []).append((item.name, item.level))


def apply(world: World, levels: Levels, counter: Counter, item: str, delta: int) -> None:
    """Adds (delta = 1) or takes away (delta = -1) one item or event in an Archipelago inventory, as `World.collect`
    does in `search.State`."""
    info = world.items.get(item)
    if info is None:
        logic, level = item, None  # event
    elif info.logic is None:
        return
    else:
        logic, level = info.logic, info.level
    if level is None:
        _add(counter, FULL + logic, delta)
        return
    _add(counter, RAW + item, delta)
    best = max((lv for actor, lv in levels.by_logic[logic] if counter[RAW + actor] > 0), default=0)
    if best:
        counter[FULL + logic] = best
    else:
        counter.pop(FULL + logic, None)


def _add(counter: Counter, key: str, delta: int) -> None:
    value = counter[key] + delta
    if value > 0:
        counter[key] = value
    else:
        counter.pop(key, None)


class RuleState:
    """What a compiled rule (`rules.py`) asks of its state, over an Archipelago inventory Counter."""

    __slots__ = ("counter",)

    def __init__(self, counter: Mapping[str, int]) -> None:
        self.counter = counter

    def has(self, item: str, n: int = 1) -> bool:
        return self.counter.get(FULL + item, 0) >= n
