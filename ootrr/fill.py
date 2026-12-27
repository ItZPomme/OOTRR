"""Placement des objets (« assumed fill », le même principe que OoTR).

Les lieux fixes (PNJ, chants, boss, coffres non mélangés) gardent leur objet
d'origine. Le contenu des coffres mélangés forme le pool. Pour chaque objet
de progression du pool, on suppose que le joueur possède tous les objets de
progression *pas encore placés*, on calcule les coffres encore vides
atteignables avec cet inventaire, et on y place l'objet au hasard : la seed
est donc toujours finissable. Le reste est placé au hasard ensuite.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from . import bosses as bosses_mod
from . import entrances as entrances_mod
from . import grottos as grottos_mod
from . import keys as keys_mod
from .search import State
from .world import ICE_TRAP, JUNK_REPLACEMENT, Location, World


class FillError(RuntimeError):
    pass


# shuffle_dungeon_entrances: some mappings leave very few ways to place the rest (e.g. a child dungeon behind the Bottom
# of the Well, drained with a song learnt as adult), so many more attempts are allowed, each with a new mapping
ENTRANCE_ATTEMPTS = 100


@dataclass
class Result:
    seed: int
    attempts: int
    placements: dict[str, str]
    starting_items: list[str] = field(default_factory=list)
    unreachable: list[str] = field(default_factory=list)
    entrances: dict[str, str] = field(default_factory=dict)  # shuffle_dungeon_entrances: {entrance: dungeon}
    bosses: dict[str, str] = field(default_factory=dict)  # shuffle_bosses: {dungeon: boss's home dungeon}
    grottos: dict[str, str] = field(default_factory=dict)  # shuffle_grottos: {mouth: room behind it}


def _candidates(world: World, item: str, locations: list[Location], placements: dict[str, str],
                assumed: list[str]) -> list[Location]:
    without = list(assumed)
    without.remove(item)
    state = State(world, without).sweep(placements)
    return [l for l in locations
            if l.name not in placements and world.can_place(item, l) and state.can_reach(l)]


def _pool_with_start_items(world: World, starting_items: list[str]) -> list[tuple[str, str | None]]:
    """Replace matching pool items with junk while keeping the pool size unchanged."""
    pool = world.pool()
    for item in starting_items:
        for i, (name, _) in enumerate(pool):
            if name == item:
                pool[i] = (JUNK_REPLACEMENT, None)
                break
    return pool


def _assumed_fill(world: World, rng: random.Random, items: list[str], locations: list[Location],
                  placements: dict[str, str], others: list[str] = (), starting_items: list[str] = ()) -> None:
    """Place les objets de progression, en commençant à chaque étape par celui
    qui a le moins de lieux possibles (évite les impasses). `others`: progression items placed later,
    assumed owned meanwhile (dungeon keys are placed first)."""
    items = list(items)
    rng.shuffle(items)
    assumed = list(items) + list(others) + list(starting_items)
    while items:
        options = {name: _candidates(world, name, locations, placements, assumed)
                   for name in dict.fromkeys(items)}
        item = min(options, key=lambda n: len(options[n]))
        candidates = options[item]
        if not candidates:
            raise FillError(f"aucun lieu possible pour {item}")
        items.remove(item)
        assumed.remove(item)
        placements[rng.choice(candidates).name] = item


def _draw_entrances(world: World, rng: random.Random, starting_items: list[str]) -> None:
    """shuffle_dungeon_entrances: a new mapping for this attempt, drawn again while some of the game stays out of reach
    even with every item of the pool. What stays at its place is not given: it has to be reached (e.g. the Goron Ruby
    opens the Door of Time, so with fixed rewards Dodongo's Cavern cannot be behind an adult door). Shuffled rewards
    and songs are given."""
    if world.settings.get(entrances_mod.SETTING):  # else no random draw: other seeds do not change
        _draw_fitting(world, rng, starting_items, lambda: world.set_entrances(entrances_mod.draw(rng)),
                      "dungeon entrance")


def _draw_grottos(world: World, rng: random.Random, starting_items: list[str]) -> None:
    """shuffle_grottos: the same, with the dungeon entrances of this attempt in place."""
    world.set_grottos(None)
    if world.settings.get(grottos_mod.SETTING):
        _draw_fitting(world, rng, starting_items, lambda: world.set_grottos(grottos_mod.draw(rng)), "grotto")


def _draw_fitting(world: World, rng: random.Random, starting_items: list[str], draw, what: str) -> None:
    moved = []
    if world.settings.get("shuffle_rewards") == "shuffled":
        moved += world.reward_locations()
    if world.settings.get("shuffle_songs") == "shuffle":
        moved += world.song_locations()
    names = {l.name for l in moved}
    everything = [item for item, _ in world.pool()] + [l.vanilla for l in moved] + starting_items
    fixed = {l.name: l.vanilla for l in world.fixed_locations() if l.name not in names}
    for _ in range(200):
        draw()
        if world.settings.get("logic") == "none":
            return
        state = State(world, everything).sweep(fixed)
        skipped = {l.name for l in world.precompleted_locations()}
        if state.beaten() and (world.settings["accessibility"] != "all"
                               or all(state.can_reach(l) for l in world.locations.values() if l.name not in skipped)):
            return
    raise FillError(f"no {what} shuffle fits these settings")


def _draw_bosses(world: World, rng: random.Random, starting_items: list[str]) -> None:
    """shuffle_bosses: a new mapping for this attempt, drawn again until every moved boss can be beaten with every
    item of the pool (its door's age must be able to beat it), whatever the accessibility setting."""
    if not world.settings.get(bosses_mod.SETTING):
        return  # no random draw: other seeds do not change
    world.set_bosses(None)
    moved = []
    if world.settings.get("shuffle_rewards") == "shuffled":
        moved += world.reward_locations()
    if world.settings.get("shuffle_songs") == "shuffle":
        moved += world.song_locations()
    names = {l.name for l in moved}
    everything = [item for item, _ in world.pool()] + [l.vanilla for l in moved] + starting_items
    fixed = {l.name: l.vanilla for l in world.fixed_locations() if l.name not in names}
    for _ in range(2000):
        world.set_bosses(bosses_mod.draw(rng, world.precompleted))
        if world.settings.get("logic") == "none":
            return
        state = State(world, everything).sweep(fixed)
        if state.beaten() and all(state.can_reach(world.locations[n])
                                  for door, guest in world.bosses.items() if door != guest
                                  for n in bosses_mod.bosses()[door]["locations"]):
            return
    raise FillError("no boss shuffle fits these settings")


def _place_keys(world: World, rng: random.Random, pool: list[tuple[str, str | None]], shuffled: list[Location],
                placements: dict[str, str], no_logic: bool, starting_items: list[str] = ()) \
        -> list[tuple[str, str | None]]:
    """Dungeon keys first (data/keys.json), returns the rest of the pool.

    small_keys=own_dungeon: in each vanilla small key room, as many keys as in the vanilla game, among the room's
    key spots (no logic needed, see World._is_key_spot); a dungeon with its layout written (keys.json "layout")
    goes to the assumed fill instead, among all its chests. Other placed keys: assumed fill, all the other
    progression items assumed owned. Without keys in the pool, nothing is drawn (same draws as before)."""
    keys = [item for item, _ in pool if keys_mod.parse_item(item)]
    if not keys:
        return pool
    rest = [(item, d) for item, d in pool if not keys_mod.parse_item(item)]
    own_small = world.key_mode(keys_mod.SMALL) == "own_dungeon"
    for kd in world.key_dungeons.values():
        item = keys_mod.item_name(keys_mod.SMALL, kd.game)
        if not own_small or item not in keys or kd.layout:  # layout written: assumed fill in the dungeon below
            continue
        for room, count in sorted(kd.key_rooms.items()):
            count = min(count, keys.count(item))  # fewer only when a plando placed some keys itself
            free = [l for l in shuffled if l.key_dungeon == kd.name and l.key_spot and l.key_room == room
                    and l.name not in placements and world.can_place(item, l)]
            if len(free) < count:
                raise FillError(f"{kd.name}: not enough chests in room {room} for its small keys")
            for loc in rng.sample(free, count):
                placements[loc.name] = item
                keys.remove(item)
    if no_logic:
        return rest + [(item, None) for item in keys]  # placed with the rest, placement rules kept
    others = [item for item, d in rest if d is None and world.is_progression(item)]
    _assumed_fill(world, rng, keys, shuffled, placements, others, starting_items)
    return rest


def _fill_precompleted(world: World, rng: random.Random, pool: list[tuple[str, str | None]],
                       shuffled: list[Location], placements: dict[str, str]) -> list[tuple[str, str | None]]:
    """Pre-completed dungeons (ootrr/precompleted.py): each of their shuffled locations gets junk taken from the pool
    (rupees first, then any item the logic never needs), so the dungeon is foolish and the pool keeps its size.
    Returns the rest of the pool. Without a pre-completed dungeon, nothing is drawn (same draws as before)."""
    targets = [l for l in shuffled if l.dungeon in world.precompleted and l.name not in placements]
    if not targets:
        return pool
    pool = list(pool)
    for loc in targets:
        junk = [i for i, (item, d) in enumerate(pool) if d is None and not world.is_progression(item)
                and not keys_mod.parse_item(item) and world.can_place(item, loc)]
        rupees = [i for i in junk if pool[i][0].startswith("TBox_Rupee_")]
        if not junk:
            raise FillError(f"not enough junk in the pool for the pre-completed dungeon {loc.dungeon}")
        i = rng.choice(rupees or junk)
        placements[loc.name] = pool.pop(i)[0]
    return pool


def _plando_split(locations: list[Location], plando: dict[str, str],
                  placements: dict[str, str]) -> tuple[list[Location], list[str]]:
    """Plando on a group of locations (rewards, songs): the chosen ones are placed, returns the other locations and
    the items left for them. Without a plando the lists are the original ones (same random draws)."""
    items = [l.vanilla for l in locations]
    if not plando:
        return locations, items
    free = []
    for loc in locations:
        if loc.name in plando:
            placements[loc.name] = plando[loc.name]
            items.remove(plando[loc.name])  # checked by plando.validate
        else:
            free.append(loc)
    return free, items


def _spread_shop_items(world: World, rng: random.Random, placements: dict[str, str],
                       shuffled: list[Location]) -> None:
    """Swaps junk so that a shop does not sell the same item in two places: after a purchase the shop script is only
    told the item's name, so it could not tell which of the two places was bought (each has its own price). Only items
    the logic does not count move, so the seed stays beatable. A place chosen by a plando stays as it is."""
    plando = getattr(world, "plando", None) or {}
    shop_of = {l.name: l.name.rsplit(" Item ", 1)[0] for l in shuffled if l.shop}
    sells = lambda shop, but: {placements[n] for n, s in shop_of.items() if s == shop and n != but}
    for loc in shuffled:
        if not loc.shop or loc.name in plando:
            continue
        item, shop = placements[loc.name], shop_of[loc.name]
        if world.is_progression(item) or item not in sells(shop, loc.name):
            continue
        swaps = []
        for other in shuffled:
            theirs = placements[other.name]
            if (other.name in plando or world.is_progression(theirs) or theirs in sells(shop, loc.name)
                    or (other.shop and (shop_of[other.name] == shop or item in sells(shop_of[other.name], other.name)))
                    or not world.can_place(theirs, loc) or not world.can_place(item, other)):
                continue
            swaps.append(other)
        if swaps:  # none: the two places share one price (shops.same_item_prices)
            other = rng.choice(swaps)
            placements[loc.name], placements[other.name] = placements[other.name], item


def _attempt(world: World, rng: random.Random, starting_items: list[str] = ()) -> dict[str, str]:
    # logic = none: random placement, no reachability check (same random draws as generator.cpp)
    no_logic = world.settings.get("logic") == "none"
    placements, shuffled, free_pool = prefill(world, rng, starting_items)
    progression = [] if no_logic else [i for i in free_pool if world.is_progression(i)]
    rest = list(free_pool) if no_logic else [i for i in free_pool if not world.is_progression(i)]

    # 2. objets de progression, 3. le reste
    _assumed_fill(world, rng, progression, shuffled, placements, starting_items=starting_items)

    # 3. le reste : d'abord les objets qui ont le moins de lieux possibles (pas au sol)
    empty = [l for l in shuffled if l.name not in placements]
    if len(empty) != len(rest):
        raise FillError(f"incohérence du pool : {len(rest)} objets pour {len(empty)} lieux")
    rng.shuffle(rest)
    rest.sort(key=lambda item: sum(world.can_place(item, l) for l in empty))
    for item in rest:
        free = [l for l in empty if l.name not in placements and world.can_place(item, l)]
        if not free:
            raise FillError(f"aucun lieu restant pour {item}")
        placements[rng.choice(free).name] = item
    _spread_shop_items(world, rng, placements, shuffled)
    return placements


def prefill_fits(world: World, placements: dict[str, str], free_pool: list[str]) -> bool:
    """Whether every shuffled location, boss reward and song can still be reached once the free pool is owned. Shuffled rewards may leave a
    medallion behind what asks for it (the Shadow Temple's door and the Nocturne): the seed can be finished, but not
    with everything reachable. The solo and multiworld fills see it at the end; Archipelago's fill does not."""
    state = State(world, free_pool).sweep(placements)
    skipped = {l.name for l in world.precompleted_locations()}
    return all(state.can_reach(l) for l in world.locations.values()
               if (l.shuffle or l.kind in ("reward", "song")) and l.name not in skipped)


def prefill(world: World, rng: random.Random, starting_items: list[str] = (),
            entrances: dict[str, str] | None = None,
            bosses: dict[str, str] | None = None, grottos: dict[str, str] | None = None) -> tuple[dict[str, str], list[Location], list[str]]:
    """Everything placed before the free pool: fixed locations, shuffled rewards and songs, plando, dungeon keys,
    maps and compasses. Returns (placements, shuffled locations, items of the pool left to place). Also used per
    world by the multiworld fill (`ootrr.multiworld`): these items always stay in their own world. `entrances`: a
    dungeon entrance mapping already drawn (Archipelago's Universal Tracker replays the real seed's), not drawn again;
    `bosses`, `grottos`: the same for the bosses and the grottos."""
    no_logic = world.settings.get("logic") == "none"
    starting_items = list(starting_items)
    world.set_grottos(None)  # the previous attempt's: the entrances are drawn over the data's own rules
    if entrances is None:
        _draw_entrances(world, rng, starting_items)
    else:
        world.set_entrances(entrances)
    if grottos is None:
        _draw_grottos(world, rng, starting_items)
    else:
        world.set_grottos(grottos)
    if bosses is None:
        _draw_bosses(world, rng, starting_items)
    else:
        world.set_bosses(bosses)
    plando = getattr(world, "plando", None) or {}  # location -> item chosen by the player (ootrr/plando.py)
    placements = {l.name: l.vanilla for l in world.fixed_locations()}
    pool = _pool_with_start_items(world, [*world.starting_with, *starting_items])
    if world.settings.get("shuffle_rewards") == "shuffled":
        # pierres et médaillons mélangés entre les boss et la poche de Link
        rewards, items = _plando_split(world.reward_locations(), plando, placements)
        # tirage refait tant qu'il rend la partie infinissable même avec tous les autres objets
        everything = [item for item, _ in pool]
        for _ in range(200):
            rng.shuffle(items)
            trial = dict(placements)
            trial.update({loc.name: item for loc, item in zip(rewards, items)})
            if no_logic or State(world, everything + starting_items).sweep(trial).beaten():
                break
        else:
            if world.entrances or world.bosses:  # no reward order for these entrances: give up on them at once
                raise FillError("no boss reward order fits these dungeon entrances and bosses")
        for loc, item in zip(rewards, items):
            placements[loc.name] = item
    if world.settings.get("shuffle_songs") == "shuffle":
        # chants mélangés entre les emplacements de chants (même méthode ; même ordre dans generator.cpp)
        songs, items = _plando_split(world.song_locations(), plando, placements)
        everything = [item for item, _ in pool]
        for _ in range(200):
            rng.shuffle(items)
            trial = dict(placements)
            trial.update({loc.name: item for loc, item in zip(songs, items)})
            if no_logic or State(world, everything + starting_items).sweep(trial).beaten():
                break
        for loc, item in zip(songs, items):
            placements[loc.name] = item
    shuffled = world.shuffled_locations()
    if plando:
        from .plando import take_from_pool
        for loc in shuffled:
            if loc.name in plando:
                if not take_from_pool(pool, plando[loc.name]):
                    raise FillError(f"plando: no room in the pool for {plando[loc.name]} (no rupee left to replace)")
                placements[loc.name] = plando[loc.name]
    pool = _fill_precompleted(world, rng, pool, shuffled, placements)
    pool = _place_keys(world, rng, pool, shuffled, placements, no_logic, starting_items)

    # 1. objets liés à un donjon (cartes, boussoles) : dans un coffre de ce donjon
    for item, dungeon in pool:
        if dungeon is None:
            continue
        free = [l for l in shuffled if l.dungeon == dungeon and l.name not in placements and world.can_place(item, l)]
        if not free:
            raise FillError(f"plus de coffre libre dans {dungeon} pour {item}")
        placements[rng.choice(free).name] = item

    # ice traps: only in some chests, and always in their own world (a chest that is a trap holds no item to send)
    for item, _ in pool:
        if item != ICE_TRAP:
            continue
        free = [l for l in shuffled if l.name not in placements and world.can_place(item, l)]
        if not free:
            raise FillError("no chest left for an ice trap")
        placements[rng.choice(free).name] = item

    return placements, shuffled, [item for item, dungeon in pool if dungeon is None and item != ICE_TRAP]


def check(world: World, placements: dict[str, str], starting_items: list[str] = ()) -> tuple[bool, list[str]]:
    """(beaten, unreachable locations); a pre-completed dungeon's locations are never asked for (junk, no keys)."""
    state = State(world, starting_items).sweep(placements)
    skipped = {l.name for l in world.precompleted_locations()}
    return state.beaten(), sorted(set(world.locations) - state.collected - skipped)


def generate(world: World, seed: int, max_attempts: int = 20, starting_items: list[str] = ()) -> Result:
    rng = random.Random(seed)
    starting_items = list(starting_items)
    last_error: Exception | None = None
    if any(world.settings.get(s) for s in (entrances_mod.SETTING, grottos_mod.SETTING, bosses_mod.SETTING)):
        max_attempts = max(max_attempts, ENTRANCE_ATTEMPTS)
    for attempt in range(1, max_attempts + 1):
        try:
            placements = _attempt(world, rng, starting_items)
        except FillError as exc:
            last_error = exc
            continue
        beaten, unreachable = check(world, placements, starting_items)
        if world.settings.get("logic") == "none":
            return Result(seed, attempt, placements, starting_items, unreachable, dict(world.entrances),
                          dict(world.bosses), dict(world.grottos))
        if not beaten:
            last_error = FillError("seed non finissable")
            continue
        if world.settings["accessibility"] == "all" and unreachable:
            last_error = FillError(f"{len(unreachable)} lieux inaccessibles, ex. {unreachable[0]}")
            continue
        return Result(seed, attempt, placements, starting_items, unreachable, dict(world.entrances),
                          dict(world.bosses), dict(world.grottos))
    raise FillError(f"échec après {max_attempts} tentatives : {last_error}")
