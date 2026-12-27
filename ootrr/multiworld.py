"""Multiworld generation: one world per player, one shared fill.

Each player has their own World (their own settings) and their own seed in the game; an item placed in a location
of world A may belong to player B: when A finds it, the server sends it to B (see docs/MULTIWORLD.md). Placements
are therefore (owner, item) pairs, `owner` = index of the player who receives the item.

    python -m ootrr.multiworld --players 2 --seed 1234 -o output/mw.json
    python -m ootrr.multiworld --config players.json --seed 1234 -o output/mw.json

Fill: same method as `ootrr.fill` (assumed fill), over every world at once.
- Per world first (`fill.prefill`): fixed locations, shuffled rewards and songs, dungeon keys, maps and compasses.
  These stay in their own world.
- Progression items of every world: assumed fill over the locations of every world. The reachability check sweeps
  all worlds together (`MultiState`): an item found in world A for player B is added to B's inventory.
- The rest: anywhere that accepts it.

Child / adult (`search.State`): until Link can go back in time, the child only uses the items found as child. An item
received from another world comes whenever the other player finds it, whatever the receiver's age: it only counts
for the receiver's adult (and for both once he can go back). This is conservative (never a seed that needs a child
to use an item he may receive too late).

Not supported yet: plando and `logic = none` (refused by `generate`).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

from . import __version__, bosses as bosses_mod, mw_navi, starting, settings as settings_mod
from .fill import ENTRANCE_ATTEMPTS, FillError, prefill
from .patch import progressive_location
from .search import EVENT_PREFIX, State
from .world import DATA_DIR, ICE_TRAP, Location, World

FORMAT = 1  # multiworld file format; bump it when the file changes
MAX_PLAYERS = 16

Placed = tuple[int, str]  # (owner = index of the receiving player, item)

# ---- game side (PC-built mod, see docs/MULTIWORLD.md) ----
# A chest holding another player's item gives this placeholder (not put in the pouch, "door key" text) and runs its
# own chest event (copy of the boss key chest script, like a key of another dungeon) that adds 1 to a saved Int per
# location: the bridge sees the Int change and tells the server.
REMOTE_PLACEHOLDER = "Obj_MiniGame_SmallKey"
RECEIVED_COUNTER = "OoTRR.MW.Received"  # saved Int: received items applied by the bridge (protocol SYNC)


def location_counter(rank: int) -> str:
    """Saved Int raised when the location of rank `rank` (index in World.locations) holding a remote item is found."""
    return f"OoTRR.MW.L{rank:04d}"


def remote_event(rank: int) -> str:
    """Chest event (RSDB EventSetting row and script name) of that location."""
    return f"OoTRR_MW_L{rank:04d}"


REMOTE_ACTOR_PREFIX = "ZZ_OoTRR_MW_A"


def remote_actor(rank: int) -> str:
    """Item dropped by that location's chest: a copy of the placeholder with its own get texts
    ("You found Pomme's Hookshot!", `ModBuilder._write_mw_actors`).

    The name must sort after every vanilla PouchActorInfo row (the last is Weapon_Sword_Master): the table is sorted
    by name, and rows inserted before Weapon_Range_Bow move its index. With 48 rows ahead of it, the Items tab showed
    an Ice Arrow as soon as the bow was in the pouch (`IsGet.Item_Arrow_Ice` false; Longshot v3.2.0, 2026-12-05: 24 rows
    ahead were fine, 36 were not, the same rows named to sort last were fine)."""
    return f"{REMOTE_ACTOR_PREFIX}{rank:04d}"


def remote_kind(loc: Location) -> str | None:
    """How a location gives another player's item (None: it cannot hold one):
    - "chest": a plain chest whose event can be replaced, as for a key of another dungeon (`World._can_hold_key`),
      not conditional (their AI picks the item);
    - "gift": a scene or NPC gift, given silently (`ModBuilder._progressive_gift`): the gift raises the location's
      saved Int instead of adding an item, then the "You found Bob's X!" text;
    - "ground": a freestanding item, a Gold Skulltula drop or a shuffled pot / crate / grass / rock: a pickup of its
      own (`patch.remote_pickup`) whose pickup script raises the saved Int instead of adding an item;
    - "shop": a shop article selling the location's key (`remote_actor`, never put in the pouch), the place's "sold"
      flag telling the bridge (`shop_levels.SOLD_FLAG`);
    - "scrub": a Deku Scrub selling that key, each scrub its own, the location's saved Int raised by the purchase.
    Never the ocarina scenes."""
    if loc.kind != "general" or loc.ocarina:
        return None
    if loc.shop:
        return "shop"
    if loc.scrub:
        return "scrub"
    if loc.gift:
        return "gift"
    if loc.is_chest:
        return "chest" if not loc.conditional and loc.event != "keep" else None
    if loc.pickup or loc.skulltula or loc.pot:
        return "ground"
    return None


REMOTE_PICKUP_PREFIX = "ZZ_OoTRR_MW_P"


def remote_pickup_actor(rank: int) -> str:
    """Pickup dropped by the ground location of rank `rank` holding another player's item (`patch.remote_pickup`).
    Sorts after every vanilla PouchActorInfo row, as `remote_actor`; its pot flag (`patch.pot_flag`) is
    `OoTRR_Pot_P<rank>`, apart from the pots' numbered ones."""
    return f"{REMOTE_PICKUP_PREFIX}{rank:04d}"


def can_hold_remote(loc: Location) -> bool:
    """Locations that may hold another player's item (`remote_kind`)."""
    return remote_kind(loc) is not None


@dataclass
class Player:
    name: str
    settings: dict[str, Any]


@dataclass
class MultiResult:
    seed: int
    attempts: int
    players: list[Player]
    placements: list[dict[str, Placed]]  # per world: location -> (owner, item)
    unreachable: list[list[str]] = field(default_factory=list)
    version: str = __version__  # version that made it (part of the hash: a running game survives an update)
    entrances: list[dict[str, str]] = field(default_factory=list)  # per world (shuffle_dungeon_entrances), or empty
    bosses: list[dict[str, str]] = field(default_factory=list)  # per world (shuffle_bosses), or empty
    grottos: list[dict[str, str]] = field(default_factory=list)  # per world (shuffle_grottos), or empty

    def own_items(self, world: int) -> dict[str, str]:
        """Locations of `world` whose item stays in it (the rest goes to other players)."""
        return {loc: item for loc, (owner, item) in self.placements[world].items() if owner == world}

    def sent(self, world: int) -> dict[str, Placed]:
        """Locations of `world` whose item goes to another player."""
        return {loc: p for loc, p in self.placements[world].items() if p[0] != world}

    def received(self, world: int) -> list[tuple[int, str, str]]:
        """Items of player `world` placed in other worlds: (finder, location, item)."""
        return [(k, loc, item) for k, places in enumerate(self.placements) if k != world
                for loc, (owner, item) in places.items() if owner == world]


class MultiState:
    """One `search.State` per world, swept together: an item found anywhere goes to its owner."""

    def __init__(self, worlds: list[World], assumed: Iterable[Placed] = ()) -> None:
        self.worlds = worlds
        self.states = [State(w) for w in worlds]
        for owner, item in assumed:
            self.states[owner].receive(item, True)  # assumed owned from the start, as in State(world, items)

    def step(self, placements: list[Mapping[str, Placed]]) -> list[tuple[int, str, Placed]]:
        """One sphere over every world: (world where it was found, location or event, (owner, item))."""
        found: list[tuple[int, str, Placed]] = []
        taken: list[tuple[int, str, Placed, bool]] = []
        for k, state in enumerate(self.states):
            for where, placed, child in state.reachable(placements[k]):
                if where.startswith(EVENT_PREFIX):
                    placed = (k, placed)  # events stay in their world
                taken.append((k, where, placed, child))
        for k, where, (owner, item), child in taken:
            self.states[k].mark(where, item)
            self.states[owner].receive(item, child and owner == k)
            found.append((k, where, (owner, item)))
        for state in self.states:
            state.update_return()
        return found

    def sweep(self, placements: list[Mapping[str, Placed]]) -> "MultiState":
        while self.step(placements):
            pass
        return self

    def can_reach(self, world: int, loc: Location) -> bool:
        return self.states[world].can_reach(loc)

    def beaten(self) -> bool:
        return all(s.beaten() for s in self.states)


def _candidates(worlds: list[World], item: Placed, locations: list[tuple[int, Location]],
                placements: list[dict[str, Placed]], assumed: list[Placed]) -> list[tuple[int, Location]]:
    without = list(assumed)
    without.remove(item)
    state = MultiState(worlds, without).sweep(placements)
    return [(k, l) for k, l in locations
            if l.name not in placements[k] and _accepts(worlds, k, l, item) and state.can_reach(k, l)]


def _accepts(worlds: list[World], k: int, loc: Location, item: Placed) -> bool:
    """Location `loc` of world `k` may hold `item`: the world's own rules, and another player's item only in a
    location that can hold one (`can_hold_remote`: plain chests, gifts, ground items). Progressive chain items may use chests, gifts, ground pickups, and
    scrub sales, whose PC-built mod paths now all grant the next step."""
    if item[0] != k:
        # another player's item is never given here (the location only tells the server): the ground and gift
        # limits of world k do not apply, only "no progression here"
        if not can_hold_remote(loc) or (loc.no_progression and worlds[item[0]].is_progression(item[1])):
            return False
    elif not worlds[k].can_place(item[1], loc):
        return False
    return progressive_location(loc) or not any(item[1] in chain for chain in strict_chains(worlds[k]))


def strict_chains(world: World) -> list[list[str]]:
    """Progressive chains with an item the logic uses."""
    return [c for c in world.progressive if any(world.is_progression(i) for i in c)]


def _assumed_fill(worlds: list[World], rng: random.Random, items: list[Placed], locations: list[tuple[int, Location]],
                  placements: list[dict[str, Placed]]) -> None:
    """Assumed fill over every world. Unlike `fill._assumed_fill` (the item with the fewest possible locations
    first, one sweep per remaining item and per step), items are placed in random order with one sweep each, as
    Archipelago does: the single-world way grows as N^3 with N players (minutes for 4). A dead end raises
    FillError and `generate` starts a new attempt."""
    items = list(items)
    rng.shuffle(items)
    assumed = list(items)
    while items:
        item = items.pop()
        candidates = _candidates(worlds, item, locations, placements, assumed)
        if not candidates:
            raise FillError(f"no location left for {item[1]} (player {item[0] + 1})")
        assumed.remove(item)
        k, loc = rng.choice(candidates)
        placements[k][loc.name] = item


def _attempt(worlds: list[World], rng: random.Random) -> list[dict[str, Placed]]:
    placements: list[dict[str, Placed]] = []
    locations: list[tuple[int, Location]] = []
    progression: list[Placed] = []
    rest: list[Placed] = []
    for k, world in enumerate(worlds):
        own, shuffled, free_pool = prefill(world, rng)
        placements.append({loc: (k, item) for loc, item in own.items()})
        locations += [(k, l) for l in shuffled]
        progression += [(k, i) for i in free_pool if world.is_progression(i)]
        rest += [(k, i) for i in free_pool if not world.is_progression(i)]

    _assumed_fill(worlds, rng, progression, locations, placements)

    empty = [(k, l) for k, l in locations if l.name not in placements[k]]
    if len(empty) != len(rest):
        raise FillError(f"pool mismatch: {len(rest)} items for {len(empty)} locations")
    rng.shuffle(rest)
    # locations that only take their own world's items (not plain chests) first, from their world's rest:
    # otherwise the last ones may only find other players' items left
    for k in range(len(worlds)):
        own_only = [l for kk, l in empty if kk == k and not can_hold_remote(l)]
        own_only.sort(key=lambda l: sum(p[0] == k and _accepts(worlds, k, l, p) for p in rest))
        for loc in own_only:
            # Scrubs accept only a narrow subset of items; fallback candidates preserve seed generation if required.
            fits = ([p for p in rest if p[0] == k and _accepts(worlds, k, loc, p)]
                    or [p for p in rest if p[0] == k and worlds[k].can_place(p[1], loc)])
            if not fits:
                raise FillError(f"no item of player {k + 1} left for {loc.name}")
            p = rng.choice(fits)
            rest.remove(p)
            placements[k][loc.name] = p
    empty = [(k, l) for k, l in empty if l.name not in placements[k]]
    rest.sort(key=lambda p: sum(_accepts(worlds, k, l, p) for k, l in empty))
    for p in rest:
        free = [(k, l) for k, l in empty if l.name not in placements[k] and _accepts(worlds, k, l, p)]
        if not free:
            raise FillError(f"no location left for {p[1]} (player {p[0] + 1})")
        k, loc = rng.choice(free)
        placements[k][loc.name] = p
    return placements


def check(worlds: list[World], placements: list[dict[str, Placed]]) -> tuple[bool, list[list[str]]]:
    state = MultiState(worlds).sweep(placements)
    # a pre-completed dungeon's locations are never asked for (junk, no keys), as in `fill.check`
    unreachable = [sorted(set(w.locations) - s.collected - {l.name for l in w.precompleted_locations()})
                   for w, s in zip(worlds, state.states)]
    return state.beaten(), unreachable


def build_worlds(players: list[Player], data_dir: Path | str = DATA_DIR, seed: int | None = None) -> list[World]:
    """One World per player. Each player's start is decided here as for a solo seed (`starting.resolve`): the
    players' settings are replaced with the resolved ones. `seed` is needed for starting_age = random."""
    if not 2 <= len(players) <= MAX_PLAYERS:
        raise ValueError(f"a multiworld needs 2 to {MAX_PLAYERS} players")
    names = [p.name for p in players]
    if len(set(names)) != len(names) or any(not n.strip() for n in names):
        raise ValueError("player names must be unique and not empty")
    worlds = []
    for i, p in enumerate(players):
        if p.settings.get("logic") == "none":
            raise ValueError(f"{p.name}: logic = none is not supported in a multiworld")
        if p.settings.get("precompleted_dungeons", "0") != "0" and not p.settings.get("precompleted_mask"):
            # the choice is drawn by the seed (`precompleted.resolve`): the Archipelago world does it, this file's
            # generator takes settings as they are
            raise ValueError(f"{p.name}: pre-completed dungeons are not supported in this multiworld generator yet")
        if p.settings.get("starting_age") == "random" and seed is None:
            raise ValueError(f"{p.name}: starting_age = random needs the seed to build the worlds")
        # adult start: spawn point, Door of Time and time travel. seed + i: each player draws their own age
        p.settings = settings_mod.build(starting.resolve(p.settings, (seed or 0) + i))
        worlds.append(World(p.settings, data_dir))
    return worlds


def generate(players: list[Player], seed: int, max_attempts: int = 20,
             data_dir: Path | str = DATA_DIR, worlds: list[World] | None = None) -> MultiResult:
    worlds = worlds or build_worlds(players, data_dir, seed)
    rng = random.Random(seed)
    last_error: Exception | None = None
    if any(w.settings.get(s) for w in worlds
           for s in ("shuffle_dungeon_entrances", "shuffle_grottos", "shuffle_bosses")):
        max_attempts = max(max_attempts, ENTRANCE_ATTEMPTS)
    for attempt in range(1, max_attempts + 1):
        try:
            placements = _attempt(worlds, rng)
        except FillError as exc:
            last_error = exc
            continue
        beaten, unreachable = check(worlds, placements)
        if not beaten:
            last_error = FillError("multiworld not beatable")
            continue
        bad = [(p.name, u) for p, w, u in zip(players, worlds, unreachable)
               if w.settings["accessibility"] == "all" and u]
        if bad:
            last_error = FillError(f"{bad[0][0]}: {len(bad[0][1])} unreachable locations, e.g. {bad[0][1][0]}")
            continue
        return MultiResult(seed, attempt, players, placements, unreachable,
                           entrances=[dict(w.entrances) for w in worlds], bosses=[dict(w.bosses) for w in worlds],
                           grottos=[dict(w.grottos) for w in worlds])
    raise FillError(f"failed after {max_attempts} attempts: {last_error}")


# ---- file -------------------------------------------------------------------------------------------------------

def room_hash(result: MultiResult) -> str:
    """Identifies the multiworld: the server refuses a game whose seed has another hash."""
    blob = json.dumps({"p": [[p.name, p.settings] for p in result.players],
                       "l": [sorted(([loc, o, i] for loc, (o, i) in places.items())) for places in result.placements],
                       "v": result.version,
                      **({"e": result.entrances} if any(result.entrances) else {}),
                      **({"b": result.bosses} if any(result.bosses) else {}),
                      **({"g": result.grottos} if any(result.grottos) else {})}, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:10].upper()


def result_worlds(result: MultiResult, worlds: list[World] | None = None) -> list[World]:
    """The players' worlds (built from their settings if not given), with the result's dungeon entrances, grottos
    and bosses."""
    worlds = worlds or [World(p.settings) for p in result.players]
    for world, mapping in zip(worlds, result.entrances):
        world.set_entrances(mapping)
    for world, mapping in zip(worlds, result.grottos):
        world.set_grottos(mapping)
    for world, mapping in zip(worlds, result.bosses):
        world.set_bosses(mapping)
    return worlds


def playthrough(worlds: list[World], result: MultiResult) -> list[list[dict[str, Any]]]:
    """Spheres over every world (progression items and events only)."""
    state = MultiState(worlds)
    spheres = []
    while not state.beaten():
        found = state.step(result.placements)
        if not found:
            break
        spheres.append([{"world": k, "location": where, "owner": owner, "item": item}
                        for k, where, (owner, item) in found
                        if worlds[owner].is_progression(item) or where.startswith(EVENT_PREFIX)])
    return spheres


def to_json(result: MultiResult, worlds: list[World] | None = None) -> dict[str, Any]:
    worlds = result_worlds(result, worlds)
    return {
        "format": FORMAT,
        "version": result.version,
        "seed": result.seed,
        "hash": room_hash(result),
        "attempts": result.attempts,
        "players": [{"name": p.name, "settings": p.settings,
                     "placements": {loc: [owner, item] for loc, (owner, item) in sorted(places.items())},
                     **({"entrances": result.entrances[k]} if any(result.entrances[k:k + 1]) else {}),
                     **({"bosses": result.bosses[k]} if any(result.bosses[k:k + 1]) else {}),
                     **({"grottos": result.grottos[k]} if any(result.grottos[k:k + 1]) else {})}
                    for k, (p, places) in enumerate(zip(result.players, result.placements))],
        "playthrough": playthrough(worlds, result),
    }


def from_json(data: dict[str, Any]) -> MultiResult:
    if data.get("format") != FORMAT:
        raise ValueError(f"multiworld file format {data.get('format')}, expected {FORMAT}")
    players = [Player(p["name"], p["settings"]) for p in data["players"]]
    placements = [{loc: (int(o), item) for loc, (o, item) in p["placements"].items()} for p in data["players"]]
    return MultiResult(int(data["seed"]), int(data.get("attempts", 1)), players, placements,
                       version=str(data.get("version", __version__)),
                       entrances=[dict(p.get("entrances") or {}) for p in data["players"]],
                       bosses=[dict(p.get("bosses") or {}) for p in data["players"]],
                       grottos=[dict(p.get("grottos") or {}) for p in data["players"]])


def load(path: str | Path) -> MultiResult:
    with Path(path).open(encoding="utf-8") as fh:
        return from_json(json.load(fh))


def to_text(data: dict[str, Any]) -> str:
    names = [p["name"] for p in data["players"]]
    out = [f"Ocarina of Time Remake Randomizer v{data['version']} - multiworld",
           f"Seed: {data['seed']}    Hash: {data['hash']}    Players: {', '.join(names)}", ""]
    width = max(len(n) for n in names) + 2
    for i, sphere in enumerate(data["playthrough"], 1):
        out.append(f"Sphere {i}")
        for e in sphere:
            to = "" if e["owner"] == e["world"] else f" -> {names[e['owner']]}"
            out.append(f"  {'[' + names[e['world']] + ']':<{width}} {e['location']:<46} {e['item']}{to}")
    for k, p in enumerate(data["players"]):
        out += ["", f"== {p['name']}'s world =="]
        for mouth, room in (p.get("grottos") or {}).items():
            out.append(f"  {'Grotto ' + mouth:<46} {room}")
        for door, guest in (p.get("bosses") or {}).items():
            out.append(f"  {'Boss of ' + door:<46} {bosses_mod.bosses()[guest]['boss']}")
        for loc, (owner, item) in p["placements"].items():
            to = "" if owner == k else f"   -> {names[owner]}"
            out.append(f"  {loc:<46} {item}{to}")
    return "\n".join(out) + "\n"


# ---- per-player mod ---------------------------------------------------------------------------------------------

SLOT_FORMAT = 1  # slot data file format (what a joiner receives); bump it when it changes


@dataclass
class SlotData:
    """What one player needs, without the other worlds (no spoiler of the others): their mod (`slot_patch`) and
    their bridge (`remote_watch`) are built from it. The server sends it to a joiner (`tools.mw_server`)."""
    room_hash: str
    slot: int  # index from 0
    names: list[str]
    settings: dict[str, Any]
    seed: int
    attempts: int
    placements: dict[str, Placed]  # this player's world: location -> (owner, item)
    # (sender index, item) pairs the others may send, without the locations: Navi's texts (mw_navi). Empty when the
    # host's version does not give them: Navi says nothing.
    incoming: list[Placed] = field(default_factory=list)
    # this player's hints (ootrr.hints: they may name other worlds' areas, which the joiner has no other way to
    # know), None when the player's settings ask for none or the host's version does not give them
    hints: dict[str, Any] | None = None
    entrances: dict[str, str] = field(default_factory=dict)  # this player's dungeon entrances
    bosses: dict[str, str] = field(default_factory=dict)  # this player's bosses (shuffle_bosses)
    grottos: dict[str, str] = field(default_factory=dict)  # this player's grottos (shuffle_grottos)

    def sent(self) -> dict[str, Placed]:
        return {loc: p for loc, p in self.placements.items() if p[0] != self.slot}


def slot_data(result: MultiResult, slot: int, worlds: list[World] | None = None, hints: bool = True) -> SlotData:
    return SlotData(room_hash(result), slot, [p.name for p in result.players], result.players[slot].settings,
                    result.seed, result.attempts, dict(result.placements[slot]),
                    mw_navi.incoming(result.placements, slot),
                    player_hints(result, slot, worlds) if hints else None,
                    dict(result.entrances[slot]) if result.entrances else {},
                    dict(result.bosses[slot]) if result.bosses else {},
                    dict(result.grottos[slot]) if result.grottos else {})


def player_hints(result: MultiResult, slot: int, worlds: list[World] | None = None) -> dict[str, Any] | None:
    """Hints of player `slot` (ootrr.hints) over every world, or None if their settings ask for none."""
    if result.players[slot].settings.get("hints", "none") == "none":
        return None
    from . import hints as hints_mod
    worlds = result_worlds(result, worlds)
    return hints_mod.for_player(worlds, result.placements, slot, [p.name for p in result.players], result.seed)


def slot_to_json(data: SlotData) -> dict[str, Any]:
    return {"slot_format": SLOT_FORMAT, "version": __version__, "hash": data.room_hash, "slot": data.slot + 1,
            "names": data.names, "settings": data.settings, "seed": data.seed, "attempts": data.attempts,
            "placements": {loc: [o, i] for loc, (o, i) in sorted(data.placements.items())},
            "incoming": [[s, i] for s, i in data.incoming], "hints": data.hints, "entrances": data.entrances,
            "bosses": data.bosses, "grottos": data.grottos}


def slot_from_json(raw: dict[str, Any]) -> SlotData:
    if raw.get("slot_format") != SLOT_FORMAT:
        raise ValueError(f"player data format {raw.get('slot_format')}, expected {SLOT_FORMAT}")
    return SlotData(str(raw["hash"]), int(raw["slot"]) - 1, [str(n) for n in raw["names"]], dict(raw["settings"]),
                    int(raw["seed"]), int(raw.get("attempts", 1)),
                    {loc: (int(o), str(i)) for loc, (o, i) in raw["placements"].items()},
                    [(int(s), str(i)) for s, i in raw.get("incoming", ())], raw.get("hints"),
                    dict(raw.get("entrances") or {}), dict(raw.get("bosses") or {}), dict(raw.get("grottos") or {}))


def load_slot(path: str | Path, slot: int | None = None) -> SlotData:
    """A player's data from either file: a player data file (from joining), or the whole multiworld file and the
    player number (from 1)."""
    with Path(path).open(encoding="utf-8") as fh:
        raw = json.load(fh)
    if "slot_format" in raw:
        data = slot_from_json(raw)
        if slot is not None and slot - 1 != data.slot:
            raise ValueError(f"this file is player {data.slot + 1}'s, not player {slot}'s")
        return data
    if slot is None:
        raise ValueError("a multiworld file needs the player number (--slot)")
    result = from_json(raw)
    if not 1 <= slot <= len(result.players):
        raise ValueError(f"player 1 to {len(result.players)}")
    return slot_data(result, slot - 1)


def slot_patch(source: MultiResult | SlotData, slot: int | None = None, world: World | None = None,
               report_own: bool = False) -> dict[str, Any]:
    """The build patch (`patch.build_patch`) of one player's world: own items as in a solo seed; a location
    holding another player's item gets the placeholder and its own chest event (`chests[i]["remote"]`,
    `patch["mw_events"]`); `patch["multiworld"]` tells the bridge what to watch. `source`: the whole result and
    the player's index, or the player's data. report_own (Archipelago): the locations holding this player's own
    items raise their saved Int too where the mod can tell (`_report_own`), so the room learns about them."""
    from .fill import Result
    from .patch import SKULLTULA_REWARD_LOCATION, build_patch
    from .title_logo import AP_WORD

    data = source if isinstance(source, SlotData) else slot_data(source, slot)
    world = world or World(data.settings)
    world.set_entrances(data.entrances)
    world.set_grottos(data.grottos)
    world.set_bosses(data.bosses)
    placements = {loc: (item if owner == data.slot else REMOTE_PLACEHOLDER)
                  for loc, (owner, item) in data.placements.items()}
    patch = build_patch(world, Result(data.seed, data.attempts, placements, entrances=dict(data.entrances),
                                      bosses=dict(data.bosses), grottos=dict(data.grottos)),
                        f"{data.room_hash}-{data.slot + 1}",
                        remote_chains=True, hints=data.hints)
    remote = data.sent()
    events: dict[str, str] = {}
    actors: dict[str, dict[str, str]] = {}
    others: dict[str, dict[str, str]] = {}  # gifts and ground items: {key: {"owner", "item", "counter", "kind"}}
    watch = remote_watch(data, world=world)
    found = 0
    for chest in patch["chests"]:
        placed = remote.get(chest["location"])
        if placed is None:
            continue
        rank = chest["index"]
        kind = remote_kind(world.locations[chest["location"]])
        if kind is None:
            raise ValueError(f"player {data.slot + 1}: {chest['location']} cannot hold another player's item")
        found += 1
        chest["remote"] = {"owner": placed[0], "item": placed[1], "actor": remote_actor(rank), "kind": kind,
                           "counter": location_counter(rank)}
        spec = {"owner": data.names[placed[0]], "item": placed[1]}
        if kind == "chest":
            chest["remote"]["event"] = remote_event(rank)
            events[remote_event(rank)] = location_counter(rank)
            actors[remote_actor(rank)] = spec
        elif kind in ("shop", "scrub"):  # sold: the key is an actor of its own, as the chests'
            actors[remote_actor(rank)] = spec
            if kind == "scrub":  # raised by the purchase (ModBuilder._scrub_container_nodes)
                patch.setdefault("mw_scrub_counts", {})[remote_actor(rank)] = location_counter(rank)
        else:
            others[remote_actor(rank)] = dict(spec, counter=location_counter(rank), kind=kind)
    if found != len(remote):
        raise ValueError(f"player {data.slot + 1}: {len(remote) - found} remote items outside the shuffled locations")
    _remote_gifts(patch, world, others)
    if report_own:
        _report_own(patch, world, remote, events, watch)
    patch["mw_events"] = events
    patch["mw_actors"] = actors
    patch["mw_remote"] = others
    for count, item in list(patch.get("skulltula_rewards", {}).items()):  # another player's item: say whose
        placed = remote.get(SKULLTULA_REWARD_LOCATION.format(count))
        if placed is not None:
            patch["skulltula_rewards"][count] = {"item": placed[1], "owner": data.names[placed[0]]}
    patch["mw_item_actions"] = True
    table = mw_navi.layout(data.incoming)
    if table:
        patch["mw_navi"] = {"mark": mw_navi.mark(table, data.names),
                            "balloons": {str(n): [data.names[s], item] for n, (s, item) in table.items()}}
    for table, rows in mw_rsdb_rows(events).items():
        patch["rsdb_changes"].setdefault(table, {}).update(rows)
    patch["multiworld"] = {"hash": data.room_hash, "slot": data.slot + 1, "players": data.names,
                           "received_counter": RECEIVED_COUNTER, "locations": watch}
    if report_own:
        patch["multiworld"]["groups"] = patch.pop("mw_groups")
        patch["title_word"] = AP_WORD
    return patch


# The chests whose event belongs to the location (`event: keep`): {location: (EventSetting row, flow, entry point)},
# read from the maps' GetEventName and the RSDB EventSetting rows (2026-12-07). An event of one chest gets a "set the
# Int" step at the start of its own entry point (`patch["mw_keep_entries"]`); an event shared by several chests
# (Mido's house, Dampé's race) gets a renamed copy per chest (`patch["mw_keep_copies"]`), as the keys' events.
KEEP_EVENTS = {
    "KF Midos House Chest 1": ("KokiriForest_TreasureBox_NaviChatOff", "Dm_SY_TreasureboxSmall", "Success_MidoHouse"),
    "KF Midos House Chest 2": ("KokiriForest_TreasureBox_NaviChatOff", "Dm_SY_TreasureboxSmall", "Success_MidoHouse"),
    "KF Midos House Chest 3": ("KokiriForest_TreasureBox_NaviChatOff", "Dm_SY_TreasureboxSmall", "Success_MidoHouse"),
    "KF Midos House Chest 4": ("KokiriForest_TreasureBox_NaviChatOff", "Dm_SY_TreasureboxSmall", "Success_MidoHouse"),
    "Graveyard Dampe Race Hookshot Chest": ("MiniGame_DampeRace_OpenGoalTBox", "MiniGame_DampeRace",
                                            "MiniGame_DampeRace_OpenGoalTBox"),
    "Graveyard Dampe Race Heart Piece Chest": ("MiniGame_DampeRace_OpenGoalTBox", "MiniGame_DampeRace",
                                               "MiniGame_DampeRace_OpenGoalTBox"),
    "Market Treasure Chest Game": ("MiniGame_ChoiceTreasure_OpenClearTreasureBox", "MiniGame_SequentialChoiceTreasure",
                                   "MiniGame_SequentialChoiceTreasure_OpenClearTreasureBox"),
    "Jabu Jabus Belly Boomerang Chest": ("InsideJabuJabuBelly_TreasureBoxWithRuto09", "InsideJabuJabuBelly_FocusGimmick",
                                         "TreasureBox_WithRuto_Room09"),
    "Jabu Jabus Belly Compass Chest": ("InsideJabuJabuBelly_TreasureBoxWithRuto12", "InsideJabuJabuBelly_FocusGimmick",
                                       "TreasureBox_WithRuto_Room12"),
    "Water Temple Longshot Chest": ("WaterTemple_Room07_LongHook_FocusOnGimmick", "SageOfWater_FocusGimmick",
                                    "WaterTemple_Room07_LongHook"),
    "Spirit Temple Silver Gauntlets Chest": ("SageOfSpirit_NaboorIsTakenAway", "SageOfSpirit",
                                             "SageOfSpirit_NaboorIsTakenAway"),
    "Spirit Temple Mirror Shield Chest": ("SageOfSpirit_GetShield", "SageOfSpirit", "SageOfSpirit_GetShield"),
    "Ice Cavern Iron Boots Chest": ("SageOfWater_MelodyGet_Water", "SageOfWater", "IceCavern_WaterSerenade"),
}


# The ocarina locations (shuffle_ocarinas): Saria's gift is a pouch add in her scene, a counter goes before it (as the
# gifts); the Ocarina of Time's item is given at the moat with the Song of Time, a counter goes at the start of the
# moat's entry point (as the keep chests). Read in the files 2026-12-07.
OCARINA_REPORTS = {"LW Gift from Saria": ("gift", "Dm_Kokiri_0155", 51),
                   "HF Ocarina of Time Item": ("entry", "DoorOfTime", "DoorOfTime_GetOcarinaOfTime")}


def reported_fixed(loc: Location) -> bool:
    """A song or an ocarina location that the game reports even when it is not shuffled (its vanilla item, or a song
    shuffled among the songs): the Archipelago world makes it a real check holding its item (`_report_own`)."""
    from .world import SONG_SCENES
    return loc.name in OCARINA_REPORTS or (loc.kind == "song" and loc.vanilla in SONG_SCENES)


def own_chest_reported(chest: dict[str, Any], loc: Location) -> bool:
    """A chest holding the player's own item that reports itself with the remote chests' event (a copy of the boss
    key chest script: it plays `Dm_SY_Treasurebox`, which adds the chest's item and counts a key of the current
    dungeon, then raises the location's Int, `ModBuilder._write_key_flows`). Not a chest whose event belongs to the
    location (`keep`: story events). The vanilla item of a chest whose event is the item's own (`drop`: the Kokiri
    Sword on Link's back, a map) gets the remote event too: the plain chest animation, as when another item is there.
    Progressive, bomb and conditional chests (Obj_TBox_A_06 and its copies, whose AI reads GetEventName too) keep
    their fields and get the event; a key of another dungeon gets an event that also counts the key
    (`patch["mw_event_keys"]`)."""
    return loc.is_chest and bool(chest.get("hashes")) and loc.event != "keep"


def _report_own(patch: dict[str, Any], world: World, remote: Mapping[str, Placed], events: dict[str, str],
                watch: dict[str, str]) -> None:
    """Archipelago: the player's own items are reported too, so that the bridge sends every check (the room prints
    "Pomme found their X"). `watch` gets {GameData name: location}; `patch["multiworld"]["groups"]` (set by the
    caller from `patch["mw_groups"]`) {Int: [locations]} for the sales counted per item:
    - a gift step (`world.gift_edits`): a "set the Int" step before it (`patch["mw_own_gifts"]`,
      `ModBuilder._own_gift_counters`);
    - a chest (`own_chest_reported`): the remote chests' event (`chests[i]["own_event"]`, `patch.chest_changes`);
    - a ground item: its own pickup and saved flag (`chests[i]["own_pickup"]`, `patch.own_pickup`; a small key by
      the game's key action, a weapon step with its small bag: `ModBuilder._ground_pre_add`);
    - a song: `HavePlayedEvent.<scene>`, set by the game when the song's scene plays (by the mod with fast_songs);
    - a shop article: the place's "sold" flag (`chests[i]["own_sold"]`, `__main__._shop_changes`);
    - a Deku Scrub: one Int per item sold, raised by each sale (`patch["mw_scrub_counts"]`,
      `ModBuilder._scrub_sales`); the bridge checks that item's scrubs in order.
    - a chest keeping its own event (`KEEP_EVENTS`): a "set the Int" step at the start of that event;
    - an ocarina location (`OCARINA_REPORTS`): Saria's as a gift, the moat's at the start of its entry point.
    - a song or an ocarina location that is not shuffled (`reported_fixed`): as above, for the Archipelago world's
      checks holding their vanilla item.
    Not reported: the start items, the boss rewards and the other scenes."""
    from . import keys as keys_mod
    from .patch import pickup_flag, pot_flag
    from .shop_levels import SOLD_FLAG
    from .world import SONG_SCENES

    gifts: dict[str, list[list]] = {}
    place = shop_places(c["location"] for c in patch["chests"] if c.get("shop"))
    scrubs: dict[str, list[str]] = {}
    for chest in patch["chests"]:
        name = chest["location"]
        if name in remote or "index" not in chest or name not in world.locations or chest.get("start"):
            continue
        if chest["item"] == ICE_TRAP:  # a trap chest is not a check (no event to report it)
            continue
        loc, rank = world.locations[name], chest["index"]
        counter = location_counter(rank)
        if name in OCARINA_REPORTS:
            how, flow, where = OCARINA_REPORTS[name]
            if how == "gift":
                gifts.setdefault(flow, []).append([where, counter])
            else:
                patch.setdefault("mw_keep_entries", {}).setdefault(flow, []).append([where, counter])
            watch[counter] = name
        elif loc.gift and chest.get("gift"):
            edits = world.gift_edits.get(name, [])
            for flow, event, _param, _old in edits:
                gifts.setdefault(flow, []).append([event, counter])
            if edits:
                watch[counter] = name
        elif chest.get("song"):
            scene = SONG_SCENES.get(loc.vanilla)
            if scene:
                watch[f"HavePlayedEvent.{scene}"] = name
        elif chest.get("shop"):
            chest["own_sold"] = True
            watch[SOLD_FLAG.format(place[name])] = name
        elif chest.get("scrub"):
            scrubs.setdefault(chest["item"], []).append(name)
        elif chest.get("pickup") or chest.get("skulltula") or chest.get("pot"):
            chest["own_pickup"] = True
            actor = remote_pickup_actor(rank)
            # only the shuffled objects' rupees are picked up silently (patch.pickup_flag)
            watch[pickup_flag(actor, chest["item"]) if chest.get("pot") else pot_flag(actor)] = name
        elif loc.is_chest and loc.event == "keep" and name in KEEP_EVENTS and chest.get("hashes"):
            row, flow, entry = KEEP_EVENTS[name]
            watch[counter] = name
            if sum(1 for r in KEEP_EVENTS.values() if r[0] == row) > 1:  # shared: a copy of its own
                chest["own_event"] = remote_event(rank)
                patch.setdefault("mw_keep_copies", {})[remote_event(rank)] = [row, flow, entry, counter]
                rsdb = patch.setdefault("rsdb_changes", {})
                rsdb.setdefault("EventSetting", {})[remote_event(rank)] = {
                    "__new": True, "__copy_from": row,
                    "FlowchartFileName": f"Work/Event/EventFlow/{remote_event(rank)}.evfc"}
                rsdb.setdefault("GameAnalyzedEventInfo", {})[remote_event(rank)] = {"__new": True, "__copy_from": row}
            else:
                patch.setdefault("mw_keep_entries", {}).setdefault(flow, []).append([entry, counter])
        elif own_chest_reported(chest, loc):
            chest["own_event"] = remote_event(rank)
            events[remote_event(rank)] = counter
            watch[counter] = name
            key = keys_mod.parse_item(chest["item"])
            if key and chest.get("key_dungeon") != key[1]:  # counted by the event, as keys.chest_change's
                patch.setdefault("mw_event_keys", {})[remote_event(rank)] = list(key)
    # Archipelago: the songs and ocarinas left in place are checks too (reported_fixed, the APWorld's create_regions)
    rank_of = {name: i for i, name in enumerate(world.locations)}  # as patch.build_patch's "index"
    start = set(world.start_location_names())
    for name, loc in world.locations.items():
        if loc.shuffle or name in start or not reported_fixed(loc):
            continue
        counter = location_counter(rank_of[name])
        if name in OCARINA_REPORTS:
            how, flow, where = OCARINA_REPORTS[name]
            if how == "gift":
                gifts.setdefault(flow, []).append([where, counter])
            else:
                patch.setdefault("mw_keep_entries", {}).setdefault(flow, []).append([where, counter])
            watch[counter] = name
        else:
            watch[f"HavePlayedEvent.{SONG_SCENES[loc.vanilla]}"] = name
    patch["mw_own_gifts"] = gifts
    patch.setdefault("mw_scrub_counts", {}).update(  # beside the other players' items' (slot_patch)
        {item: scrub_counter(n) for n, item in enumerate(sorted(scrubs))})
    patch["mw_groups"] = {scrub_counter(n): sorted(scrubs[item]) for n, item in enumerate(sorted(scrubs))}


def shop_places(locations) -> dict[str, int]:
    """{shop location: its place number}, the `n` of `OoTRR.ShopSold.<n>`, as `__main__._shop_changes` numbers them."""
    return {name: k for k, name in enumerate(sorted(locations))}


def scrub_counter(n: int) -> str:
    """Saved Int raised by each sale of the n-th item (sorted) sold by this player's Deku Scrubs (Archipelago)."""
    return f"OoTRR.AP.Scrub{n:02d}"


def _remote_gifts(patch: dict[str, Any], world: World, others: dict[str, dict[str, str]]) -> None:
    """The gift steps of the locations holding another player's item give that location's key (`remote_actor`)
    instead of the placeholder: `ModBuilder._progressive_gift` raises the key's saved Int there instead of adding an
    item. `patch.progressive_gifts` already made each such step a silent one-step gift (its item is not the vanilla
    one); the pouch question asks for the placeholder, which is always a row of PouchActorInfo."""
    keys = {c["location"]: c["remote"]["actor"] for c in patch["chests"]
            if c.get("remote") and c["remote"]["kind"] == "gift"}
    for loc, key in keys.items():
        for flow, event, _param, _old in world.gift_edits.get(loc, []):
            entries = [e for e in patch["gift_progressive"].get(flow, []) if e[0] == event]
            if not entries:
                raise ValueError(f"{loc}: no gift step {flow} {event} to give another player's item")
            for entry in entries:
                entry[3] = [[key, REMOTE_PLACEHOLDER]]
        if key not in others:
            raise ValueError(f"{loc}: no remote item for {key}")


def fixed_chains(data: SlotData, world: World | None = None) -> list[str]:
    """First steps of the chains whose items this player's mod gives as placed (`patch.progressive_chains`): the
    bridge must do the same with the received copies. Otherwise: Longshot received first (given as a Hookshot),
    then the Hookshot chest, and the logic counts a Longshot. Multiworlds generated since 2026-11-24 have none."""
    world = world or World(data.settings)
    chains = {c[0]: c for c in world.progressive if c[0] in world.progressive_logic}
    return [first for first, chain in chains.items()
            if any(owner == data.slot and item in chain and not progressive_location(world.locations[name])
                   for name, (owner, item) in data.placements.items()
                   if world.locations[name].shuffle)]


def remote_watch(source: MultiResult | SlotData, slot: int | None = None,
                 world: World | None = None) -> dict[str, str]:
    """{saved value raised by the mod: location} for the locations of one player's world holding another player's
    item: the location's Int (rank = index in World.locations, as patch.build_patch), a shop place's "sold" Bool."""
    data = source if isinstance(source, SlotData) else slot_data(source, slot, hints=False)
    world = world or World(data.settings)
    rank = {name: i for i, name in enumerate(world.locations)}
    from .shop_levels import SOLD_FLAG
    place = shop_places(n for n, l in world.locations.items() if l.shop and l.shuffle)
    return {SOLD_FLAG.format(place[loc]) if loc in place else location_counter(rank[loc]): loc
            for loc in sorted(data.sent())}


def mw_rsdb_rows(events: dict[str, str]) -> dict[str, dict[str, dict]]:
    """RSDB rows of the remote chest events: copies of the boss key chest event, own script (as `keys.rsdb_rows`)."""
    from . import keys as keys_mod
    if not events:
        return {}
    setting = {e: {"__new": True, "__copy_from": keys_mod.TEMPLATE_EVENT,
                   "FlowchartFileName": f"Work/Event/EventFlow/{e}.evfc"} for e in events}
    analyzed = {e: {"__new": True, "__copy_from": keys_mod.TEMPLATE_EVENT} for e in events}
    return {"EventSetting": setting, "GameAnalyzedEventInfo": analyzed}


# ---- command line -----------------------------------------------------------------------------------------------

def _players_from_args(args) -> list[Player]:
    if args.config:
        with Path(args.config).open(encoding="utf-8") as fh:
            raw = json.load(fh)
        return [Player(str(p["name"]), settings_mod.build(p.get("settings") or {})) for p in raw["players"]]
    names = args.names.split(",") if args.names else [f"Player {i + 1}" for i in range(args.players)]
    if args.names and args.players and len(names) != args.players:
        raise ValueError("--names must give one name per player")
    return [Player(n.strip(), settings_mod.build({})) for n in names]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ootrr.multiworld", description="Generate a multiworld seed.")
    ap.add_argument("--players", type=int, default=2, help="number of players (default settings for everyone)")
    ap.add_argument("--names", help="player names, comma separated")
    ap.add_argument("--config", help='JSON file: {"players": [{"name": ..., "settings": {...}}, ...]}')
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("-o", "--output", default=None, help="multiworld file to write (default output/mw_<seed>.json)")
    args = ap.parse_args(argv)
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1, 10**9)
    try:
        players = _players_from_args(args)
        worlds = build_worlds(players, seed=seed)
        result = generate(players, seed, worlds=worlds)
    except (ValueError, FillError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    data = to_json(result, worlds)
    out = Path(args.output or f"output/mw_{seed}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    out.with_suffix(".txt").write_text(to_text(data), encoding="utf-8")
    sent = [len(result.sent(k)) for k in range(len(players))]
    print(f"multiworld {data['hash']} (seed {seed}, attempt {result.attempts}): "
          + ", ".join(f"{p.name} sends {n}" for p, n in zip(players, sent)))
    print(f"written: {out} (+ .txt spoiler)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
