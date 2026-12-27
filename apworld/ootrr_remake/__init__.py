"""Archipelago world for OoTRR, the Ocarina of Time (Switch 2 remake) randomizer.

Built by `python -m ootrr.tools.build_apworld` (from the OoTRR repository), which puts a copy of the randomizer's
logic next to this file (`ootrr_core/`, the `ootrr` package's logic modules and data). Everything game-specific
comes from there: regions, rules, items, settings (see `ootrr_core/ap_logic.py`).

How the randomizer's logic maps onto Archipelago:
- each region R of the randomizer is three Archipelago regions: "R (child)" and "R (adult)", connected by the exits
  of that age, and "R", reached from either, which holds R's locations; a location's rule checks, for each age,
  that this age reached R and that the rule holds for it;
- the randomizer's logic counters live in Archipelago's inventory (`ap_logic`, `collect`); time travel is always
  free (`ap_logic`, "Time travel"), so both ages use the whole inventory;
- locations that are not shuffled keep their vanilla item (events, when the logic uses the item; the songs and
  ocarinas are real checks with their item locked, `multiworld.reported_fixed`); the randomizer's
  own pre-fill (`fill.prefill`: boss rewards, songs, dungeon keys, maps and compasses) places locked items;
- ice traps (option `ice_traps`) are placed by the pre-fill too, and their chests are not checks: a trap chest has no
  event to report, so it is an event of this world (no id);
- another game's item may only go where the game can give it away (`multiworld.remote_kind`).
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.util
import json
import os
import random
import shutil
import sys
import tempfile
import threading
import zipfile
from typing import Any, ClassVar

from BaseClasses import CollectionState, Item, ItemClassification, Location, LocationProgressType, Region
from Options import Choice, DeathLink, DefaultOnToggle, OptionError, OptionSet, PerGameCommonOptions, Range, Toggle
from worlds.AutoWorld import WebWorld, World

CORE = "ootrr_core"


# ---- the randomizer's logic ----------------------------------------------------------------------------------------

def _cache_root() -> str:
    try:
        import Utils
        return Utils.cache_path("ootrr_remake")
    except Exception:  # noqa: BLE001 (older Archipelago or a test harness)
        return os.path.join(tempfile.gettempdir(), "ootrr_remake")


def _core_dir() -> str:
    """Folder that holds `ootrr_core`. The logic reads its data files from disk, so a zipped .apworld has them
    extracted once to Archipelago's cache (one folder per content, so two versions never mix)."""
    here = os.path.dirname(os.path.abspath(__file__))
    if os.path.isfile(os.path.join(here, CORE, "__init__.py")):
        return here  # unpacked world (development)
    archive = getattr(globals().get("__loader__"), "archive", None)
    if not archive:
        raise ImportError(f"OoTRR: {CORE} not found next to {__file__}")
    inner = os.path.relpath(here, archive).replace(os.sep, "/").strip("/")
    prefix = f"{inner}/{CORE}/" if inner and inner != "." else f"{CORE}/"
    with zipfile.ZipFile(archive) as zf:
        members = [i for i in zf.infolist() if i.filename.startswith(prefix) and not i.is_dir()]
        key = hashlib.sha256("".join(f"{i.filename}:{i.CRC}:{i.file_size};" for i in members).encode()).hexdigest()
        base = os.path.join(_cache_root(), key[:16])
        if os.path.isfile(os.path.join(base, CORE, "__init__.py")):
            return base
        tmp = f"{base}.{os.getpid()}.tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        for info in members:
            target = os.path.join(tmp, CORE, *info.filename[len(prefix):].split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
    try:
        os.replace(tmp, base)
    except OSError:  # another process extracted it first
        shutil.rmtree(tmp, ignore_errors=True)
    return base


def _import_core():
    if CORE in sys.modules:
        return sys.modules[CORE]
    root = os.path.join(_core_dir(), CORE)
    spec = importlib.util.spec_from_file_location(CORE, os.path.join(root, "__init__.py"),
                                                  submodule_search_locations=[root])
    module = importlib.util.module_from_spec(spec)
    sys.modules[CORE] = module
    spec.loader.exec_module(module)
    return module


_core = _import_core()
from ootrr_core import ap_logic, bosses as core_bosses, fill as core_fill, multiworld as core_mw, mw_navi as core_navi  # noqa: E402
from ootrr_core.patch import progressive_location  # noqa: E402
from ootrr_core import settings as core_settings  # noqa: E402
from ootrr_core.rules import AGES  # noqa: E402
from ootrr_core.search import State  # noqa: E402
from ootrr_core.world import DATA_DIR, ICE_TRAP, World as CoreWorld  # noqa: E402

TABLE = ap_logic.load_table(DATA_DIR)
GAME = ap_logic.GAME
OUTPUT_FORMAT = 1  # .apootrr format: ootrr_core/ap_slot.FORMAT must match


# ---- options ---------------------------------------------------------------------------------------------------------

def _option_class(spec: dict[str, Any]) -> type:
    name = "".join(part.capitalize() for part in spec["name"].split("_"))
    attrs: dict[str, Any] = {"__doc__": spec["doc"], "display_name": spec.get("title") or spec["name"]}
    if spec["kind"] == "toggle":
        return type(name, (DefaultOnToggle if spec["default"] else Toggle,), attrs)
    if spec["kind"] == "set":
        attrs.update(valid_keys=frozenset(spec["choices"]), default=frozenset())
        return type(name, (OptionSet,), attrs)
    if spec["kind"] == "range":
        lo, hi = spec["range"]
        attrs.update(range_start=lo, range_end=hi, default=spec["default"])
        return type(name, (Range,), attrs)
    for i, value in enumerate(spec["choices"]):
        attrs[f"option_{ap_logic.ap_choice(value)}"] = i
    attrs["default"] = spec["choices"].index(spec["default"])
    return type(name, (Choice,), attrs)


OPTION_SPECS = ap_logic.option_specs()
OoTRROptions = dataclasses.make_dataclass(
    "OoTRROptions", [(spec["name"], _option_class(spec)) for spec in OPTION_SPECS] + [("death_link", DeathLink)],
    bases=(PerGameCommonOptions,))


# ---- items and locations -------------------------------------------------------------------------------------------

class OoTRRItem(Item):
    game = GAME
    actor: str  # the randomizer's item (actor name) or event

    def __init__(self, name: str, classification: ItemClassification, code: int | None, player: int,
                 actor: str) -> None:
        super().__init__(name, classification, code, player)
        self.actor = actor


class OoTRRLocation(Location):
    game = GAME


class OoTRRWeb(WebWorld):
    theme = "grassFlowers"


class OoTRRWorld(World):
    """The Legend of Zelda: Ocarina of Time (Nintendo Switch 2 remake), randomized by OoTRR."""

    game = GAME
    web = OoTRRWeb()
    options_dataclass = OoTRROptions
    topology_present = True
    item_name_to_id: ClassVar[dict[str, int]] = dict(TABLE.item_ids)
    location_name_to_id: ClassVar[dict[str, int]] = dict(TABLE.location_ids)

    core: CoreWorld
    levels: ap_logic.Levels
    core_settings: dict[str, Any]
    core_seed: int
    locked: dict[str, str]  # location -> actor placed before Archipelago's fill (fixed and pre-filled)
    free_pool: list[str]

    # ---- settings and the randomizer's pre-fill
    def generate_early(self) -> None:
        replay = getattr(self.multiworld, "re_gen_passthrough", {}).get(GAME)
        if replay is not None:
            self._replay(replay)
            return
        values = {}
        for spec in OPTION_SPECS:
            option = getattr(self.options, spec["name"])
            if spec["kind"] == "set":
                values[spec["name"]] = ",".join(sorted(option.value))
            else:
                values[spec["name"]] = ap_logic.setting_choice(option.current_key) if spec["kind"] == "choice" else (
                    bool(option.value) if spec["kind"] == "toggle" else int(option.value))
        self.core_seed = self.random.getrandbits(32)
        full = self.options.accessibility.current_key == "full"
        try:
            self.core_settings = ap_logic.resolve_settings(values, self.core_seed, full)
        except core_settings.SettingsError as exc:
            raise OptionError(f"{self.player_name}: {exc}") from None
        last: Exception | None = None
        for _ in range(core_fill.ENTRANCE_ATTEMPTS):
            self.core = CoreWorld(self.core_settings, DATA_DIR)
            try:
                placements, _shuffled, self.free_pool = core_fill.prefill(
                    self.core, random.Random(self.random.getrandbits(64)))
            except core_fill.FillError as exc:
                last = exc
                continue
            if full and not core_fill.prefill_fits(self.core, placements, self.free_pool):
                last = core_fill.FillError("some locations are out of reach")
                continue
            self.locked = dict(placements)
            self.levels = ap_logic.Levels(self.core)
            return
        raise OptionError(f"{self.player_name}: OoTRR could not pre-fill this world ({last})")

    @staticmethod
    def interpret_slot_data(slot_data: dict[str, Any]) -> dict[str, Any]:
        """Universal Tracker: the slot data comes back in `multiworld.re_gen_passthrough[GAME]` when it generates
        this world again, so that `_replay` rebuilds the real seed rather than a new one from the YAML."""
        return slot_data

    def _replay(self, slot_data: dict[str, Any]) -> None:
        """Universal Tracker's world: the real seed's settings (random ones already drawn), dungeon entrances,
        bosses and fixed locations (songs, rewards, ocarinas...: some are events the tracker counts as found once reached).
        The prefill's other placements (keys, maps...) are real checks: the tracker only counts their items when
        the server sends them, so redrawing them does not matter."""
        self.core_settings = dict(slot_data["settings"])
        self.core_seed = slot_data["seed"]
        rng = random.Random(self.core_seed)
        last: Exception | None = None
        for _ in range(core_fill.ENTRANCE_ATTEMPTS):
            self.core = CoreWorld(self.core_settings, DATA_DIR)
            try:
                placements, _shuffled, self.free_pool = core_fill.prefill(
                    self.core, rng, entrances=dict(slot_data.get("entrances") or {}),
                    bosses=dict(slot_data.get("bosses") or {}),
                    grottos=dict(slot_data.get("grottos") or {}))
                break
            except core_fill.FillError as exc:
                last = exc
        else:
            raise OptionError(f"{self.player_name}: OoTRR could not rebuild this world ({last})")
        fixed = slot_data["apootrr"]["fixed"]
        placements.update({name: actor for name, actor in fixed.items() if name in placements})
        # the real seed's trap chests (not checks), in place of the ones drawn again here
        placements = {name: actor for name, actor in placements.items() if actor != ICE_TRAP}
        placements.update({name: ICE_TRAP for name, entry in slot_data["apootrr"]["placements"].items()
                           if "player" not in entry and entry["item"] == ICE_TRAP})
        self.locked = dict(placements)
        self.levels = ap_logic.Levels(self.core)

    # ---- regions, locations and rules
    def _entrance_rule(self, rule, age: str):
        if getattr(rule, "constant", None) is True:
            return None
        p = self.player
        return lambda state: rule(ap_logic.RuleState(state.prog_items[p]), age)

    def _location_rule(self, region: str, rule):
        p = self.player
        child, adult = f"{region} (child)", f"{region} (adult)"

        def access(state: CollectionState) -> bool:
            inventory = ap_logic.RuleState(state.prog_items[p])
            return ((state.can_reach_region(adult, p) and rule(inventory, "adult"))
                    or (state.can_reach_region(child, p) and rule(inventory, "child")))
        return access

    def _add_location(self, hub: Region, name: str, address: int | None, rule) -> OoTRRLocation:
        loc = OoTRRLocation(self.player, name, address, hub)
        loc.access_rule = self._location_rule(hub.name, rule)
        hub.locations.append(loc)
        return loc

    def create_regions(self) -> None:
        p = self.player
        menu = Region("Menu", p, self.multiworld)
        regions = {"Menu": menu}
        for name in self.core.regions:
            for label in (name, f"{name} (child)", f"{name} (adult)"):
                regions[label] = Region(label, p, self.multiworld)
            regions[f"{name} (child)"].connect(regions[name], f"{name} (child) -> {name}")
            regions[f"{name} (adult)"].connect(regions[name], f"{name} (adult) -> {name}")
        root = self.core.ROOT
        menu.connect(regions[f"{root} (child)"], "Start as child")
        menu.connect(regions[f"{root} (adult)"], "Start as adult")
        for name, region in self.core.regions.items():
            for ex in region.exits:
                for age in AGES:
                    regions[f"{name} ({age})"].connect(regions[f"{ex.target} ({age})"],
                                                       f"{name} -> {ex.target} ({age})",
                                                       self._entrance_rule(ex.rule, age))
        self.multiworld.regions += regions.values()

        # Archipelago wants every location of a "full" accessibility player reachable, events included: events and
        # fixed locations out of reach even with every item (e.g. the trade quest without adult_trade_sequence) are
        # left out; they could never count in the logic
        everything = State(self.core, list(self.free_pool) + list(self.locked.values())).sweep(self.locked)
        start = set(self.core.start_location_names())  # given by the intro: never checked in game
        done = {l.name for l in self.core.precompleted_locations()}  # pre-completed dungeons: junk, never logic
        for loc in self.core.locations.values():
            hub = regions[loc.region]
            if loc.shuffle and self.locked.get(loc.name) == ICE_TRAP:  # a trap chest: no check (no id)
                ap_loc = self._add_location(hub, loc.name, None, lambda inventory, age: True)
                ap_loc.place_locked_item(self._create(ICE_TRAP, event=True))
                continue
            if loc.shuffle:
                if loc.name not in self.location_name_to_id:
                    raise KeyError(f"OoTRR: {loc.name!r} has no Archipelago id (tools.build_apworld --ids)")
                if loc.name in done:
                    # always reachable: the dungeon may be unreachable in the logic (no keys), and "full"
                    # accessibility wants every location; these hold locked junk, so nothing depends on them
                    ap_loc = OoTRRLocation(self.player, loc.name, self.location_name_to_id[loc.name], menu)
                    menu.locations.append(ap_loc)
                    ap_loc.item_rule = self._item_rule(loc)
                    continue
                ap_loc = self._add_location(hub, loc.name, self.location_name_to_id[loc.name], loc.rule)
                ap_loc.item_rule = self._item_rule(loc)
                if loc.no_progression:
                    ap_loc.progress_type = LocationProgressType.EXCLUDED
            elif self.core.is_progression(self.locked[loc.name]) and loc.name in everything.collected:
                # a song or an ocarina left in place (or shuffled among the songs): a real check holding its item, so
                # that the room shows it ("Pomme found their Zelda's Lullaby"); the game reports it as a shuffled one
                # (multiworld._report_own); the others stay events
                real = (core_mw.reported_fixed(loc) and loc.name not in start
                        and loc.name in self.location_name_to_id)
                ap_loc = self._add_location(hub, loc.name, self.location_name_to_id[loc.name] if real else None,
                                            loc.rule)
                ap_loc.place_locked_item(self._create(self.locked[loc.name], event=not real))
        seen: dict[str, int] = {}
        for ev in self.core.events:
            if not everything._event_ready(ev):
                continue
            label = f"{ev.name} ({ev.region})"
            seen[label] = seen.get(label, 0) + 1
            if seen[label] > 1:
                label = f"{label} #{seen[label]}"
            ap_loc = self._add_location(regions[ev.region], label, None, ev.rule)
            ap_loc.place_locked_item(self._event(ev.name))

    def _item_rule(self, loc):
        core, p = self.core, self.player
        remote = core_mw.remote_kind(loc) is not None
        # a chain the logic uses shares one item name ("Progressive Hookshot"): only where the mod gives the next
        # step, as in OoTRR's multiworld (multiworld._accepts)
        strict = () if progressive_location(loc) else {i for chain in core_mw.strict_chains(core) for i in chain}

        def rule(item: Item) -> bool:
            if item.player == p and isinstance(item, OoTRRItem):
                return item.actor not in strict and core.can_place(item.actor, loc)
            return remote and not (loc.no_progression and item.advancement)
        return rule

    # ---- items
    def _classification(self, actor: str) -> ItemClassification:
        return ItemClassification.progression if self.core.is_progression(actor) else ItemClassification.filler

    def _create(self, actor: str, event: bool = False) -> OoTRRItem:
        name = TABLE.name(actor)
        return OoTRRItem(name, self._classification(actor), None if event else self.item_name_to_id[name],
                         self.player, actor)

    def _event(self, name: str) -> OoTRRItem:
        return OoTRRItem(name, ItemClassification.progression, None, self.player, name)

    def create_item(self, name: str) -> OoTRRItem:
        return self._create(TABLE.actor(name))

    def get_filler_item_name(self) -> str:
        return TABLE.name("TBox_Rupee_Green")

    def create_items(self) -> None:
        for loc in self.core.shuffled_locations():
            if loc.name in self.locked and self.locked[loc.name] != ICE_TRAP:  # traps: create_regions
                self.multiworld.get_location(loc.name, self.player).place_locked_item(
                    self._create(self.locked[loc.name]))
        empty = sum(1 for loc in self.core.shuffled_locations() if loc.name not in self.locked)
        if empty != len(self.free_pool):
            raise RuntimeError(f"OoTRR: {len(self.free_pool)} items for {empty} locations")
        self.multiworld.itempool += [self._create(actor) for actor in self.free_pool]

    def set_rules(self) -> None:
        goal = CoreWorld.GOAL_EVENT
        self.multiworld.completion_condition[self.player] = lambda state: state.has(goal, self.player)

    # ---- inventory (see ootrr_core/ap_logic.py)
    def collect(self, state: CollectionState, item: Item) -> bool:
        if not super().collect(state, item):
            return False
        ap_logic.apply(self.core, self.levels, state.prog_items[self.player], item.actor, 1)
        return True

    def remove(self, state: CollectionState, item: Item) -> bool:
        if not super().remove(state, item):
            return False
        ap_logic.apply(self.core, self.levels, state.prog_items[self.player], item.actor, -1)
        return True

    # ---- output
    def fill_slot_data(self) -> dict[str, Any]:
        """`apootrr`: the seed data the client builds the player's mod from (an `.apootrr` file's content)."""
        return {"ootrr_version": _core.__version__, "settings": self.core_settings, "seed": self.core_seed,
                "entrances": dict(self.core.entrances), "bosses": dict(self.core.bosses),
                "grottos": dict(self.core.grottos), "apootrr": self.output_data()}

    def generate_output(self, output_directory: str) -> None:
        """`<name>.apootrr` (read by `ootrr_core/ap_slot.py`): the same data as the client gets in its slot data,
        for building the mod by hand (`tools.mw_mod`)."""
        path = os.path.join(output_directory, f"{self.multiworld.get_out_file_name_base(self.player)}.apootrr")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.output_data(), fh, indent=1, ensure_ascii=False)

    def write_spoiler(self, spoiler_handle) -> None:
        """The rooms behind this player's grotto holes (option `shuffle_grottos`) and the bosses behind their boss
        doors (option `shuffle_bosses`)."""
        if self.core.grottos:
            spoiler_handle.write(f"\n\nGrottos ({self.player_name}):\n\n")
            for mouth, room in self.core.grottos.items():
                spoiler_handle.write(f"{mouth}: {room}\n")
        if self.core.bosses:
            spoiler_handle.write(f"\n\nBosses ({self.player_name}):\n\n")
            for door, guest in self.core.bosses.items():
                spoiler_handle.write(f"{door}: {core_bosses.bosses()[guest]['boss']}\n")

    _output: dict[str, Any] | None = None
    # generate_output and fill_slot_data may run in different threads: the data (hints are slow) is made once
    _output_lock: ClassVar[threading.Lock] = threading.Lock()

    def output_data(self) -> dict[str, Any]:
        """What OoTRR needs to build this player's mod. Own items by actor; another player's item by slot, name,
        game and classification (plus its actor when it is an OoTRR item); `incoming`: [sender slot, actor] of this
        player's items in other worlds (Navi's balloons); `hints`: this player's hints (`hints`)."""
        with self._output_lock:
            if self._output is None:
                self._output = self._make_output()
            return self._output

    def _make_output(self) -> dict[str, Any]:
        mw, me = self.multiworld, self.player
        placements: dict[str, Any] = {}
        for loc in mw.get_locations(me):
            item = loc.item
            if item is None or (loc.address is None and getattr(item, "actor", None) != ICE_TRAP):
                continue  # events; the trap chests have no id, but the mod needs them
            if item.player == me and isinstance(item, OoTRRItem):
                placements[loc.name] = {"item": item.actor}
                continue
            entry = {"slot": item.player, "player": mw.get_player_name(item.player), "item": item.name,
                     "game": item.game, "classification": int(item.classification)}
            if isinstance(item, OoTRRItem):
                entry["actor"] = item.actor
            placements[loc.name] = entry
        senders: list[dict[str, tuple[int, str]]] = [{} for _ in range(mw.players)]
        for loc in mw.get_locations():
            item = loc.item
            if (loc.player != me and item is not None and item.player == me and item.code is not None
                    and isinstance(item, OoTRRItem)):
                senders[loc.player - 1][loc.name] = (me - 1, item.actor)
        incoming = [[sender + 1, actor] for sender, actor in core_navi.incoming(senders, me - 1)]
        data = {
            "format": OUTPUT_FORMAT,
            "game": GAME,
            "ootrr_version": _core.__version__,
            "seed_name": mw.seed_name,
            "slot": me,
            "player_name": self.player_name,
            "players": {str(p): mw.get_player_name(p) for p in mw.player_ids},
            "settings": self.core_settings,
            "seed": self.core_seed,
            "entrances": dict(self.core.entrances),
            "bosses": dict(self.core.bosses),
            "grottos": dict(self.core.grottos),
            "placements": placements,
            "fixed": {name: actor for name, actor in self.locked.items()
                      if not self.core.locations[name].shuffle},
            "incoming": incoming,
            "death_link": bool(self.options.death_link.value),  # the client's DeathLink tag (ap_client.death_link)
            "hints": self.hints(),
        }
        return data

    # ---- hints (setting `hints`, ootrr_core/hints.py)
    def _beaten(self, filled: list[Location], skip: set[Location], players) -> bool:
        """Whether `players` all finish their game with every placed item but those of `skip`."""
        state = CollectionState(self.multiworld)
        sweep = getattr(state, "sweep_for_advancements", None) or state.sweep_for_events
        sweep(locations=[loc for loc in filled if loc not in skip])
        return all(self.multiworld.completion_condition[p](state) for p in players)

    def hints(self) -> dict[str, Any] | None:
        """This player's hints, as `hints.for_player` gives them in OoTRR's own multiworld, over Archipelago's
        placements: the player's own major items wherever they are (in another game's world, the area is that
        game's location name), the Light Arrows for Ganondorf, and with `items_foolish` the areas of this world
        that hide nothing any player needs. None when the settings ask for none."""
        mode = self.core_settings.get("hints", "none")
        if mode == "none":
            return None
        from ootrr_core import ap_slot as core_slot, hints as core_hints

        mw, me = self.multiworld, self.player
        rng = random.Random(f"OoTRR-hints-{mw.seed_name}-{me}")

        def core_location(loc: Location):
            world = mw.worlds.get(loc.player)
            return world.core.locations.get(loc.name) if isinstance(world, OoTRRWorld) else None

        def hint(loc: Location) -> dict[str, Any]:
            core_loc = core_location(loc)
            area = core_hints.area_of(core_loc) if core_loc is not None else core_slot.clean_name(loc.name)
            return {"item": loc.item.actor, "area": area,
                    "player": None if loc.player == me else mw.get_player_name(loc.player)}

        def hintable(loc: Location) -> bool:
            """A real check of the room (not an event), not given by an OoTRR intro."""
            if loc.item is None or loc.item.code is None:
                return False
            world = mw.worlds.get(loc.player)
            if isinstance(world, OoTRRWorld):
                return core_hints._hintable(world.core, loc.name)
            return loc.address is not None

        filled = list(mw.get_filled_locations())
        mine = sorted((loc for loc in filled if loc.item.player == me and isinstance(loc.item, OoTRRItem)
                       and hintable(loc)), key=lambda loc: (loc.player, loc.name))
        ganon = next((hint(loc) for loc in mine if loc.item.actor == core_hints.LIGHT_ARROWS), None)
        candidates = [loc for loc in mine if loc.item.actor != core_hints.LIGHT_ARROWS
                      and core_hints.is_major(self.core, loc.item.actor)]
        beatable = self._beaten(filled, set(), [me])
        required, others = [], []
        for loc in candidates:
            (required if beatable and not self._beaten(filled, {loc}, [me]) else others).append(loc)
        rng.shuffle(required)
        rng.shuffle(others)
        foolish = self._foolish_hints(filled, rng) if mode == "items_foolish" and beatable else []
        return core_hints.pick([hint(loc) for loc in required + others], foolish, ganon, rng)

    def _foolish_hints(self, filled: list[Location], rng: random.Random) -> list[dict[str, Any]]:
        """`hints._foolish_areas` over Archipelago's placements: areas of this world without a major item (an OoTRR
        player's, by `hints.is_major`; another game's: any progression item) that every player finishes without."""
        from ootrr_core import hints as core_hints

        mw, me = self.multiworld, self.player
        start = set(self.core.start_location_names())
        areas: dict[str, list[Location]] = {}
        shuffled: dict[str, int] = {}
        for loc in mw.get_locations(me):
            core_loc = self.core.locations.get(loc.name)
            if core_loc is None or loc.item is None or loc.name in start:
                continue
            key = core_hints.area_of(core_loc)
            if key not in core_hints.AREAS or key == "links_pocket":
                continue
            areas.setdefault(key, []).append(loc)
            if core_hints._hintable(self.core, loc.name):
                shuffled[key] = shuffled.get(key, 0) + 1

        def major(item: Item) -> bool:
            world = mw.worlds.get(item.player)
            if isinstance(item, OoTRRItem) and isinstance(world, OoTRRWorld):
                return item.actor == core_hints.LIGHT_ARROWS or core_hints.is_major(world.core, item.actor)
            return bool(item.advancement)

        found = [key for key, locs in sorted(areas.items())
                 if shuffled.get(key) and not any(major(loc.item) for loc in locs)
                 and self._beaten(filled, set(locs), mw.player_ids)]
        keyed = sorted(found, key=lambda k: rng.random() ** (1 / shuffled[k]), reverse=True)
        return [{"item": None, "area": k, "player": None, "foolish": True}
                for k in keyed[:core_hints.FOOLISH_COUNT]]


# ---- the client, in Archipelago's Launcher ---------------------------------------------------------------------------

def launch_client(*args: str) -> None:
    from .client import launch
    try:
        from worlds.LauncherComponents import launch as launch_component
    except ImportError:  # older Archipelago
        from worlds.LauncherComponents import launch_subprocess as launch_component
    launch_component(launch, name="OoTRRClient", args=args)


try:
    from worlds.LauncherComponents import Component, Type, components
    try:
        _component = Component(f"{GAME} Client", func=launch_client, component_type=Type.CLIENT, game_name=GAME,
                               supports_uri=True, description="Builds your mod, starts Longshot and plays OoTRR "
                                                              "in the room.")
    except TypeError:  # older Component
        _component = Component(f"{GAME} Client", func=launch_client, component_type=Type.CLIENT)
    components.append(_component)
except ImportError:  # a test harness without the Launcher
    pass
