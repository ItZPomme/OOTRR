"""Hints: gossip stones that name where important items are, and Ganondorf who names where the Light Arrows are.

Setting `hints` (PC-built mod only):
- `none`: the game's own rumours.
- `items`: every gossip stone talks without the Mask of Truth and gives an item hint ("They say that the Hookshot can
  be found in the Fire Temple."). Each hint is on three stones of different areas (a pool of 13 hints, the last
  stone repeats the first one), so a player who misses a stone can find it again. The items of the way of the hero (without them the
  seed cannot be finished) come first, then the other important items. Ganondorf names the area of the Light
  Arrows when Link meets him.

- `items_foolish`: the same, and up to `FOOLISH_COUNT` of the 13 hints are foolish hints ("They say that plundering
  the Water Temple is a foolish choice."): an area of the player's world where nothing useful is hidden. An area is
  foolish when the seed can still be finished by every player without anything placed in it, and it holds no major
  item (any player's: way of the hero or not), no Light Arrows. Bigger areas are picked more often (a hint about a
  single-chest area says little).

A player only gets hints about their own items. In a multiworld seed, an item placed in another player's world says
whose world it is in ("...in Bot's world, in the Fire Temple."). The host computes the hints (`for_player`): the
other worlds' placements are not in a joiner's data, only the hints are (`SlotData.hints`). In Archipelago, the
APWorld computes them (`OoTRRWorld.hints`, with `pick`); an item in another game's world names that game's location.

A hint is a small record, without text: `{"item": item actor, "area": AREAS key, "player": name or None}`; a foolish
hint is `{"item": None, "area": AREAS key, "player": None, "foolish": True}`. The mod builder writes it in each
language (`segments`, `wrap`) with the game's item names.
"""

from __future__ import annotations

import random
from typing import Any, Iterable, Mapping

from .search import EVENT_PREFIX

MODES = ("none", "items", "items_foolish")
LIGHT_ARROWS = "Item_Arrow_Light"
FOOLISH_COUNT = 4  # most foolish hints among the 13 (items_foolish)

# gossip stones of the maps (instance names, which are also their message labels in EventFlowMsg/GossipStone.msbt:
# the stone script's EventTalkWithInstanceNameLabel says the label named after the stone) [files, 2026-11-29]
STONES: tuple[str, ...] = (
    "GOSSIP_DEATH_MOUNTAIN_CRATER_01", "GOSSIP_DEATH_MOUNTAIN_CRATER_02",
    "GOSSIP_DEATH_MOUNTAIN_TRAIL_01", "GOSSIP_DEATH_MOUNTAIN_TRAIL_02",
    "GOSSIP_DESERT_COLOSSUS_01", "GOSSIP_DODONGO_CAVERN_01", "GOSSIP_GERUDO_VALLEY_01",
    "GOSSIP_GORON_CITY_01", "GOSSIP_GORON_CITY_02", "GOSSIP_GRAVEYARD_01",
    "GOSSIP_HYRULE_CASTLE_01", "GOSSIP_HYRULE_CASTLE_02", "GOSSIP_HYRULE_CASTLE_03",
    "GOSSIP_HYRULE_FIELD_01", "GOSSIP_HYRULE_FIELD_02", "GOSSIP_HYRULE_FIELD_03", "GOSSIP_HYRULE_FIELD_04",
    "GOSSIP_HYRULE_MARKET_01", "GOSSIP_HYRULE_MARKET_02", "GOSSIP_HYRULE_MARKET_03", "GOSSIP_HYRULE_MARKET_04",
    "GOSSIP_KAKARIKO_VILLAGE_01",
    "GOSSIP_KOKIRI_FOREST_01", "GOSSIP_KOKIRI_FOREST_02", "GOSSIP_KOKIRI_FOREST_03", "GOSSIP_KOKIRI_FOREST_04",
    "GOSSIP_LAKE_HYLIA_01", "GOSSIP_LAKE_HYLIA_02", "GOSSIP_LAKE_HYLIA_03",
    "GOSSIP_LOST_WOOD_01", "GOSSIP_LOST_WOOD_02",
    "GOSSIP_SACRED_FOREST_MEADOW_01", "GOSSIP_SACRED_FOREST_MEADOW_02", "GOSSIP_SACRED_FOREST_MEADOW_03",
    "GOSSIP_ZORA_DOMAIN_01", "GOSSIP_ZORA_FOUNTAIN_01", "GOSSIP_ZORA_FOUNTAIN_02",
    "GOSSIP_ZORA_RIVER_01", "GOSSIP_ZORA_RIVER_02", "GOSSIP_ZORA_RIVER_03",
)
STONES_PER_HINT = 3
HINT_COUNT = len(STONES) // STONES_PER_HINT  # 13: the 40th stone repeats the first (most important) hint


def stone_area(stone: str) -> str:
    """The stone's area, from its instance name (GOSSIP_KOKIRI_FOREST_02 -> KOKIRI_FOREST)."""
    return stone[len("GOSSIP_"):].rsplit("_", 1)[0]


def deal(picked: list, rng: random.Random, stones: Iterable[str] = STONES) -> dict[str, Any]:
    """{stone: hint}: each hint on as many stones as the stones allow (STONES_PER_HINT for a full pool), its copies
    in different areas when possible; the stones left over repeat the first hints."""
    if not picked:
        return {}
    remaining = list(stones)
    rng.shuffle(remaining)
    copies = max(1, len(remaining) // len(picked))
    used: list[set[str]] = [set() for _ in picked]
    out: dict[str, Any] = {}
    for j in [j for _ in range(copies) for j in range(len(picked))]:
        fresh = [s for s in remaining if stone_area(s) not in used[j]] or remaining
        left = {}
        for s in remaining:
            left[stone_area(s)] = left.get(stone_area(s), 0) + 1
        # the area with the most stones left first: the last copies still find a new area
        stone = max(fresh, key=lambda s: left[stone_area(s)])
        remaining.remove(stone)
        used[j].add(stone_area(stone))
        out[stone] = picked[j]
    # stones left over (fewer than the hints): at most one more copy per hint, each stone going to the first (most
    # important) hint not already in its area
    extra = list(range(len(picked)))
    for stone in remaining:
        j = next((j for j in extra if stone_area(stone) not in used[j]), extra[0])
        extra.remove(j)
        used[j].add(stone_area(stone))
        out[stone] = picked[j]
    return out

# hint areas: key -> (English, French). English names carry their article ("in the Fire Temple").
AREAS: dict[str, tuple[str, str]] = {
    "kokiri_forest": ("Kokiri Forest", "Forêt Kokiri"),
    "lost_woods": ("the Lost Woods", "Bois Perdus"),
    "sacred_forest_meadow": ("the Sacred Forest Meadow", "Bosquet Sacré"),
    "hyrule_field": ("Hyrule Field", "Plaine d'Hyrule"),
    "lon_lon_ranch": ("Lon Lon Ranch", "Ranch Lon Lon"),
    "market": ("the Market", "Bourg d'Hyrule"),
    "temple_of_time": ("the Temple of Time", "Temple du Temps"),
    "hyrule_castle": ("Hyrule Castle", "Château d'Hyrule"),
    "outside_ganons_castle": ("the grounds of Ganon's Castle", "Abords du Château de Ganon"),
    "kakariko_village": ("Kakariko Village", "Cocorico"),
    "graveyard": ("the Graveyard", "Cimetière"),
    "death_mountain_trail": ("Death Mountain Trail", "Chemin du Péril"),
    "death_mountain_crater": ("Death Mountain Crater", "Cratère du Péril"),
    "goron_city": ("Goron City", "Village Goron"),
    "zora_river": ("Zora's River", "Rivière Zora"),
    "zora_domain": ("Zora's Domain", "Domaine Zora"),
    "zora_fountain": ("Zora's Fountain", "Fontaine Zora"),
    "lake_hylia": ("Lake Hylia", "Lac Hylia"),
    "gerudo_valley": ("Gerudo Valley", "Vallée Gerudo"),
    "gerudo_fortress": ("Gerudo's Fortress", "Forteresse Gerudo"),
    "haunted_wasteland": ("the Haunted Wasteland", "Désert Hanté"),
    "desert_colossus": ("the Desert Colossus", "Colosse du Désert"),
    "deku_tree": ("the Deku Tree", "Arbre Mojo"),
    "dodongos_cavern": ("Dodongo's Cavern", "Caverne Dodongo"),
    "jabu_jabus_belly": ("Jabu-Jabu's Belly", "Ventre de Jabu-Jabu"),
    "forest_temple": ("the Forest Temple", "Temple de la Forêt"),
    "fire_temple": ("the Fire Temple", "Temple du Feu"),
    "water_temple": ("the Water Temple", "Temple de l'Eau"),
    "shadow_temple": ("the Shadow Temple", "Temple de l'Ombre"),
    "spirit_temple": ("the Spirit Temple", "Temple de l'Esprit"),
    "bottom_of_the_well": ("the Bottom of the Well", "Puits"),
    "ice_cavern": ("the Ice Cavern", "Caverne Polaire"),
    "gerudo_training_ground": ("the Gerudo Training Ground", "Gymnase Gerudo"),
    "ganons_castle": ("Ganon's Castle", "Château de Ganon"),
    "links_pocket": ("Link's pocket", "Poche de Link"),
}
# World dungeon names and regions -> area key (a region not listed is its own area: `area_of`)
DUNGEON_AREAS = {
    "Deku Tree": "deku_tree", "Dodongos Cavern": "dodongos_cavern", "Jabu Jabus Belly": "jabu_jabus_belly",
    "Forest Temple": "forest_temple", "Fire Temple": "fire_temple", "Water Temple": "water_temple",
    "Shadow Temple": "shadow_temple", "Spirit Temple": "spirit_temple", "Bottom of the Well": "bottom_of_the_well",
    "Ice Cavern": "ice_cavern", "Gerudo Proving Grounds": "gerudo_training_ground", "Ganons Castle": "ganons_castle",
}
REGION_AREAS = {
    "Root": "links_pocket",
    "Kokiri Forest": "kokiri_forest", "Lost Woods": "lost_woods", "LW Beyond Mido": "lost_woods",
    "Lost Woods Bridge": "lost_woods", "Sacred Forest Meadow": "sacred_forest_meadow", "Hyrule Field": "hyrule_field",
    "Lon Lon Ranch": "lon_lon_ranch", "Market": "market", "Temple of Time": "temple_of_time",
    "Beyond Door of Time": "temple_of_time", "Hyrule Castle": "hyrule_castle",
    "Ganons Castle Grounds": "outside_ganons_castle", "Kakariko Village": "kakariko_village",
    "Graveyard": "graveyard", "Death Mountain Trail": "death_mountain_trail",
    "Death Mountain Summit": "death_mountain_trail", "DMC Lower": "death_mountain_crater",
    "DMC Central": "death_mountain_crater", "DMC Upper": "death_mountain_crater", "Goron City": "goron_city",
    "Zora River": "zora_river", "Zoras Domain": "zora_domain", "Zoras Fountain": "zora_fountain",
    "Lake Hylia": "lake_hylia", "Gerudo Valley": "gerudo_valley", "Gerudo Fortress": "gerudo_fortress",
    "Haunted Wasteland": "haunted_wasteland", "Desert Colossus": "desert_colossus",
}

Placed = tuple[int, str]  # (owner, item), as in ootrr.multiworld


def area_of(loc) -> str:
    """Area key of a World Location (its dungeon, else its region)."""
    if loc.dungeon:
        return DUNGEON_AREAS.get(loc.dungeon, loc.dungeon)
    region = loc.grotto_area or loc.region  # a grotto's checks are named after the mouth leading to them
    return REGION_AREAS.get(region, region)


def area_name(key: str, french: bool = False) -> str:
    names = AREAS.get(key)
    if names is None:
        return key
    return names[1] if french else names[0]


def is_major(world, item: str) -> bool:
    """An item worth a hint: needed by the logic, not a dungeon reward (stones, medallions), not a key and not a
    Gold Skulltula token (100 copies: one alone says nothing)."""
    return (world.is_progression(item) and not item.startswith(("Item_Medal_", "Item_Stone_"))
            and "Key" not in item and item != "Obj_Token_Gold")


def _hintable(world, name: str) -> bool:
    """A location whose item the seed chose (shuffled, or a song shuffled among the songs), not an event."""
    loc = world.locations.get(name)
    if loc is None or name.startswith(EVENT_PREFIX):
        return False
    if loc.name in set(world.start_location_names()):
        return False
    return loc.shuffle or (loc.kind == "song" and world.settings.get("shuffle_songs") == "shuffle")


def _beaten(worlds, placements, assumed, player: int) -> bool:
    from .multiworld import MultiState
    return MultiState(worlds, assumed).sweep(placements).states[player].beaten()


def _foolish_areas(worlds, placements, assumed, player: int, rng: random.Random) -> list[dict[str, Any]]:
    """Foolish hints of `player`'s world: areas that hide nothing useful, at most FOOLISH_COUNT, bigger areas first
    more often. The player's world only: a hint never names another world's area."""
    from .multiworld import MultiState

    world = worlds[player]
    start = set(world.start_location_names())
    areas: dict[str, list[str]] = {}  # area key -> its locations (every one with an item, shuffled or not)
    shuffled: dict[str, int] = {}
    for name in placements[player]:
        loc = world.locations.get(name)
        if loc is None or name.startswith(EVENT_PREFIX) or name in start:
            continue
        key = area_of(loc)
        if key not in AREAS or key == "links_pocket" or loc.dungeon in getattr(world, "precompleted", ()):
            continue  # a pre-completed dungeon is known to be foolish: no hint spent on it
        areas.setdefault(key, []).append(name)
        if _hintable(world, name):
            shuffled[key] = shuffled.get(key, 0) + 1
    found = []
    for key, names in sorted(areas.items()):
        if not shuffled.get(key):
            continue
        holds_major = False
        for name in names:
            owner, item = placements[player][name]
            if item == LIGHT_ARROWS or is_major(worlds[owner], item):
                holds_major = True
                break
        if holds_major:
            continue
        trimmed = [dict(p) for p in placements]
        for name in names:
            del trimmed[player][name]
        if MultiState(worlds, assumed).sweep(trimmed).beaten():
            found.append(key)
    # weighted draw without replacement (weight = shuffled locations of the area)
    keyed = sorted(found, key=lambda k: rng.random() ** (1 / shuffled[k]), reverse=True)
    return [{"item": None, "area": k, "player": None, "foolish": True} for k in keyed[:FOOLISH_COUNT]]


def for_player(worlds: list, placements: list[Mapping[str, Placed]], player: int, names: list[str] | None,
               seed: int, assumed: Iterable[Placed] = ()) -> dict[str, Any]:
    """Hints of `player` ({"stones": {stone: hint}, "ganon": hint or None}). `worlds` / `placements`: every world
    (one for a solo seed, owner 0); `names`: the players' names (None for a solo seed); `assumed`: starting items."""
    assumed = list(assumed)
    world = worlds[player]
    rng = random.Random(f"OoTRR-hints-{seed}-{player}")

    def hint(k: int, loc: str, item: str) -> dict[str, Any]:
        return {"item": item, "area": area_of(worlds[k].locations[loc]),
                "player": names[k] if names and k != player else None}

    ganon = None
    for k, places in enumerate(placements):
        for loc, (owner, item) in sorted(places.items()):
            if owner == player and item == LIGHT_ARROWS and loc in worlds[k].locations \
                    and loc not in set(worlds[k].start_location_names()):
                ganon = ganon or hint(k, loc, item)
    candidates = [(k, loc, item) for k, places in enumerate(placements) for loc, (owner, item) in sorted(places.items())
                  if owner == player and item != LIGHT_ARROWS and is_major(world, item) and _hintable(worlds[k], loc)]
    required, others = [], []
    beatable = _beaten(worlds, placements, assumed, player)
    for k, loc, item in candidates:
        if beatable:
            trimmed = [dict(p) for p in placements]
            del trimmed[k][loc]
            if not _beaten(worlds, trimmed, assumed, player):
                required.append((k, loc, item))
                continue
        others.append((k, loc, item))
    rng.shuffle(required)
    rng.shuffle(others)
    foolish = []
    if world.settings.get("hints") == "items_foolish" and _beaten(worlds, placements, assumed, player):
        foolish = _foolish_areas(worlds, placements, assumed, player, rng)
    return pick([hint(*c) for c in required + others], foolish, ganon, rng)


def pick(items: list[dict[str, Any]], foolish: list[dict[str, Any]], ganon: dict[str, Any] | None,
         rng: random.Random) -> dict[str, Any]:
    """The hints of a player from their candidates: `items` in order of importance (way of the hero first, already
    shuffled), `foolish` hints (at most FOOLISH_COUNT). Shared by `for_player` and the APWorld."""
    picked: list[dict[str, Any]] = []
    for h in items:
        if len(picked) >= HINT_COUNT - len(foolish):
            break
        if h not in picked:
            picked.append(h)
    picked += foolish  # last: the item hints get the first choice of stones
    return {"stones": deal(picked, rng), "ganon": ganon}


def solo(world, result) -> dict[str, Any]:
    """Hints of a solo seed (`fill.Result`)."""
    return for_player([world], [{loc: (0, item) for loc, item in result.placements.items()}], 0, None,
                      result.seed, [(0, i) for i in result.starting_items])


# ---- texts ----

def segments(hint: dict[str, Any], item_name: str, french: bool = False, ganon: bool = False) \
        -> list[tuple[str, bool]]:
    """The hint's sentence as (text, highlighted) pieces."""
    area = area_name(hint["area"], french)
    if hint.get("foolish"):
        if french:
            return [("Il paraît que c'est une folie de fouiller ici : ", False), (area, True), (".", False)]
        return [("They say that plundering ", False), (area, True), (" is a foolish choice.", False)]
    player = hint.get("player")
    the = "" if "'s " in item_name or item_name.lower().startswith("the ") else "the "
    if ganon:
        if french:
            out = [("Tu cherches ", False), (item_name, True), (" ? Ha ! Va donc voir ", False)]
            out += [("dans le monde de ", False), (player, True), (", ici : ", False)] if player else \
                [("ici : ", False)]
            return out + [(area, True), (" !", False)]
        out = [(f"You seek {the}", False), (item_name, True), ("? Hah! Go and look in ", False)]
        out += [(f"{player}'s", True), (" world, in ", False)] if player else []
        return out + [(area, True), ("!", False)]
    if french:
        out = [("Il paraît qu'on trouve ", False), (item_name, True)]
        out += [(" dans le monde de ", False), (player, True), (", ici : ", False)] if player else \
            [(" ici : ", False)]
        return out + [(area, True), (".", False)]
    out = [(f"They say that {the}", False), (item_name, True), (" can be found in ", False)]
    out += [(f"{player}'s", True), (" world, in ", False)] if player else []
    return out + [(area, True), (".", False)]


def wrap(pieces: list[tuple[str, bool]], width: int = 56) -> list[tuple[str, bool]]:
    """Line breaks at spaces so that no line is longer than `width` characters (tags not counted): the game's
    gossip texts break their lines by hand. A highlighted piece (item, area, player) stays on one line when it fits."""
    # tokens: (space before?, text, highlighted); a highlighted piece is one token
    tokens: list[list] = []
    pending = False  # a space waits for the next token
    for text, high in pieces:
        if high and len(text) <= width:
            tokens.append([pending, text, True])
            pending = False
            continue
        for i, word in enumerate(text.split(" ")):
            space = pending or i > 0
            if word:
                tokens.append([space, word, high])
                pending = False
            else:
                pending = space
    col = 0
    for tok in tokens:
        space, text, _ = tok
        size = len(text) + (1 if space else 0)
        if col and text and col + size > width and space:
            tok[0] = "\n"
            col = len(text)
        else:
            col += size
    out: list[tuple[str, bool]] = []
    for space, text, high in tokens:
        sep = "\n" if space == "\n" else (" " if space else "")
        if sep and high:  # the space or break before a highlighted piece is not highlighted
            if out and not out[-1][1]:
                out[-1] = (out[-1][0] + sep, False)
            else:
                out.append((sep, False))
            sep = ""
        if out and out[-1][1] == high:
            out[-1] = (out[-1][0] + sep + text, high)
        else:
            out.append((sep + text, high))
    return [p for p in out if p[0]]


def plain_text(hint: dict[str, Any], item_name: str, ganon: bool = False) -> str:
    """English sentence of a hint (spoiler log)."""
    return "".join(t for t, _ in segments(hint, item_name, ganon=ganon))
