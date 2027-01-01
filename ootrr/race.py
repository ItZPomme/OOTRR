"""Race helpers: a short settings string to share, and the seed hash shown as 5 item symbols.

Settings string (here of format 31), e.g. ``R31-...`` with the settings, seed and optional host hash:

- ``R31``: format version. Older formats 2 to 30 are still read, their missing settings at the default; unsupported
  formats are refused (`SettingsStringError`).
- then the settings the desktop app shows (`settings_ui.SHOWN`), packed as one mixed-radix number in a fixed
  order (`FIELDS`, frozen for format 3, independent of the app's pages) and written in Crockford base 32;
- two check characters (10 bits of SHA-256 over everything else, seed included), so a typo is refused;
- optionally ``-<seed>``: the seed as the number the generator uses (`__main__.seed_to_int`: a text seed is
  exported as its number, which generates the same seed);
- optionally, after the seed, ``-H<hash>``: the 10 hex digits of the seed hash the host got (`spoiler.seed_hash`).
  It changes nothing in the generation: a racer who builds the seed compares their hash with it, which catches a
  different OoTRR version (same settings and seed, other placement). The check characters cover it, and strings
  without it are unchanged (an OoTRR without this field refuses strings that have it);
- last, only with starting items (setting `start_with`), ``-I<items>``: two characters per copy, its rank in
  `START_ITEMS`. Covered by the check characters; same compatibility rule as ``-H``.

Settings the app does not show (`settings_ui.HIDDEN`, `NATIVE_ONLY`) are not in the string: they keep the
generator's defaults, as in the app. Same string + same OoTRR version = same generated seed (the generator's
version changes the placement, see the hash symbols). Changing `FIELDS`, a setting's values or an integer range
means a new format number (`tests/test_race.py` pins format 31, and reads formats 2 to 30). Format 1 (OoTRR before the
dungeon key settings) had the same fields without `small_keys` and `boss_keys`, format 2 without `gerudo_card` and
`gerudo_fortress`, format 3 without `key_locations`, `skip_trials`,
`ganon_boss_key` and `ganon_boss_key_count`, format 4 (OoTRR 0.7.0 to 0.7.2) without `skip_tower_collapse`, format 5
(OoTRR 0.8.0 to 0.12.0) without `fast_songs`,
format 6 (first build of OoTRR 0.12.1) without `shuffle_shops` and `shop_prices`, format 7 (OoTRR 0.12.1) without
`hints`, format 8 (OoTRR 0.13.0) without `free_scarecrow`, format 9 without `skulltula_reward_100`, format 10 without
`shuffle_dungeon_entrances`, format 11 without the `shuffle_skulltulas` value `dungeons`, format 12 without `short_memory_game`, format 13 without `shuffle_pots`, format 14 without `unchecked_tint`, format 15 without `shuffle_crates`, `shuffle_grass` and `shuffle_rocks`, format 16 without the `hints` value `items_foolish`, format 17 without `precompleted_dungeons`, format 18 without `skulltula_max_reward`, format 19 without `cheap_great_fairies`, format 20 without `easy_fishing`, format 24 without `shuffle_bosses`, format 25 without `breakable_appearance` (formats 2 to 19 also
have the `open_forest` value `ask`, now read as `closed`).

Hash symbols: the first 25 bits of the seed hash (`spoiler.seed_hash`, 10 hex digits, which covers the settings,
the placement and the version) pick 5 of the 32 `SYMBOLS`. The desktop app draws them, the spoiler log names them.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, NamedTuple

from . import settings as settings_mod

FORMAT = 31
PREFIX = "R"
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base 32 (no I, L, O, U)
_READ_AS = {"I": "1", "L": "1", "O": "0"}

# every setting the app shows, in a fixed order; never reorder. Format 1 = the fields up to starting_age
# (alphabetical when frozen); format 2 added small_keys and boss_keys at the end; format 3 added gerudo_card and
# gerudo_fortress; format 4 added key_locations, skip_trials,
# ganon_boss_key and ganon_boss_key_count; format 5 added skip_tower_collapse; format 6 added fast_songs;
# format 7 added shuffle_shops and shop_prices; format 8 added hints; format 9 added free_scarecrow;
# format 10 added skulltula_reward_100; format 11 added shuffle_dungeon_entrances; format 12 added no field, only
# the value "dungeons" of shuffle_skulltulas; format 13 added short_memory_game; format 14 added shuffle_pots;
# format 15 added unchecked_tint; format 16 added shuffle_crates, shuffle_grass and shuffle_rocks; format 17 added no
# field, only the value "items_foolish" of hints; format 18 added precompleted_dungeons and removed the value "ask"
# of open_forest (older strings read it as "closed", SHRUNK_VALUES); format 19 added skulltula_max_reward; format 20 added cheap_great_fairies; format 21 added easy_fishing; format 22 added ice_traps; format 23
# added ignore_b_on_choices; format 24 added planted_beans, dampe_single_race and chest_appearance;
# format 25 added shuffle_bosses; format 26 added breakable_appearance; format 27 added shuffle_master_sword
# and swordless_adult; format 28 added shuffle_pillars;
# format 29 added shuffle_boulders, shuffle_beehives, shuffle_palm_fruits, shuffle_trees and shuffle_ice; format 30
# added shuffle_grottos; format 31 added lens_of_truth_walls
FIELDS: tuple[str, ...] = (
    "accessibility", "adult_trade_sequence", "big_poe_count", "blue_fire_arrows", "bridge", "bridge_count",
    "complete_mask_quest", "cucco_count", "fast_bunny_hood", "free_time_travel", "logic", "logic_lens_required",
    "maps_compasses", "open_door_of_time", "open_forest", "scrub_prices", "shuffle_ocarinas", "shuffle_rewards",
    "shuffle_scrubs", "shuffle_skulltulas", "shuffle_songs", "skip_child_zelda", "skip_cutscenes",
    "start_with_consumables", "starting_age",
    "small_keys", "boss_keys",
    "gerudo_card", "gerudo_fortress",
    "key_locations", "skip_trials", "ganon_boss_key", "ganon_boss_key_count",
    "skip_tower_collapse",
    "fast_songs",
    "shuffle_shops", "shop_prices",
    "hints",
    "free_scarecrow",
    "skulltula_reward_100",
    "shuffle_dungeon_entrances",
    "short_memory_game",
    "shuffle_pots",
    "unchecked_tint",
    "shuffle_crates",
    "shuffle_grass",
    "shuffle_rocks",
    "precompleted_dungeons",
    "skulltula_max_reward",
    "cheap_great_fairies",
    "easy_fishing",
    "ice_traps",
    "ignore_b_on_choices",
    "planted_beans",
    "dampe_single_race",
    "chest_appearance",
    "shuffle_bosses",
    "breakable_appearance",
    "shuffle_master_sword",
    "swordless_adult",
    "shuffle_pillars",
    "shuffle_boulders", "shuffle_beehives", "shuffle_palm_fruits", "shuffle_trees", "shuffle_ice",
    "shuffle_grottos", "lens_of_truth_walls",
)
# older formats still read (their missing settings keep the generator's defaults): format -> its fields
OLD_FIELDS: dict[int, tuple[str, ...]] = {2: FIELDS[:FIELDS.index("gerudo_card")],
                                          3: FIELDS[:FIELDS.index("key_locations")],
                                          4: FIELDS[:FIELDS.index("skip_tower_collapse")],
                                          5: FIELDS[:FIELDS.index("fast_songs")],
                                          6: FIELDS[:FIELDS.index("shuffle_shops")],
                                          7: FIELDS[:FIELDS.index("hints")],
                                          8: FIELDS[:FIELDS.index("free_scarecrow")],
                                          9: FIELDS[:FIELDS.index("skulltula_reward_100")],
                                          10: FIELDS[:FIELDS.index("shuffle_dungeon_entrances")],
                                          11: FIELDS[:FIELDS.index("short_memory_game")],
                                          12: FIELDS[:FIELDS.index("short_memory_game")],
                                          13: FIELDS[:FIELDS.index("shuffle_pots")],
                                          14: FIELDS[:FIELDS.index("unchecked_tint")],
                                          15: FIELDS[:FIELDS.index("shuffle_crates")],
                                          16: FIELDS[:FIELDS.index("precompleted_dungeons")],
                                          17: FIELDS[:FIELDS.index("precompleted_dungeons")],
                                          18: FIELDS[:FIELDS.index("skulltula_max_reward")],
                                          19: FIELDS[:FIELDS.index("cheap_great_fairies")],
                                          20: FIELDS[:FIELDS.index("easy_fishing")],
                                          21: FIELDS[:FIELDS.index("ice_traps")],
                                          22: FIELDS[:FIELDS.index("ignore_b_on_choices")],
                                          23: FIELDS[:FIELDS.index("planted_beans")],
                                          24: FIELDS[:FIELDS.index("shuffle_bosses")],
                                          25: FIELDS[:FIELDS.index("breakable_appearance")],
                                          26: FIELDS[:FIELDS.index("shuffle_master_sword")],
                                          27: FIELDS[:FIELDS.index("shuffle_pillars")],
                                          28: FIELDS[:FIELDS.index("shuffle_boulders")],
                                          29: FIELDS[:FIELDS.index("shuffle_grottos")],
                                          30: FIELDS[:FIELDS.index("lens_of_truth_walls")]}
# a setting that gained values: field -> (first format with them, number of values in the older formats)
GROWN_VALUES: dict[str, tuple[int, int]] = {"shuffle_skulltulas": (12, 3), "hints": (17, 2)}
# a setting that lost values: field -> (first format without them, the older formats' values, {old value: read as})
SHRUNK_VALUES: dict[str, tuple[int, tuple[Any, ...], dict[Any, Any]]] = {
    "open_forest": (18, ("closed", "closed_deku", "open", "ask"), {"ask": "closed"})}
# encoded range of the integer settings (counts of a condition: the widest range `settings.build` accepts)
INT_FIELDS = {"bridge_count": (0, 20), "ganon_boss_key_count": (0, 20), "cucco_count": (1, 7), "big_poe_count": (1, 5)}

# items of the setting start_with, written as their rank here (2 characters each): never reorder, only append
START_ITEMS: tuple[str, ...] = (
    "Armor_Adult_Goron", "Armor_Adult_Zora", "Item_AgonyStone", "Item_Arrow_Fire", "Item_Arrow_Ice",
    "Item_Arrow_Light", "Item_BombBag_Large", "Item_BombBag_Medium", "Item_BombBag_Small", "Item_BombBundle_Small",
    "Item_BombchuBundle_Large", "Item_BombchuBundle_Small", "Item_Boomerang", "Item_Bottle", "Item_Bottle_Letter",
    "Item_Bottle_Milk", "Item_BulletBag_Large", "Item_BulletBag_Medium", "Item_DekuStickBundle_Small", "Item_DinFire",
    "Item_FairyBless_DefenseDouble", "Item_FairyBless_MP", "Item_FairyBless_MPDouble", "Item_FaroreWind",
    "Item_Gauntlet_Gold", "Item_Gauntlet_Goron", "Item_Gauntlet_Silver", "Item_GlassTruth", "Item_Hammer",
    "Item_HeavyBoot", "Item_Hookshot", "Item_HoverBoot", "Item_Longshot", "Item_Medal_Fire", "Item_Medal_Forest",
    "Item_Medal_Light", "Item_Medal_Shadow", "Item_Medal_Spirit", "Item_Medal_Water", "Item_Melody_EponaSong",
    "Item_Melody_FireBolero", "Item_Melody_ForestMinuet", "Item_Melody_LightPrelude", "Item_Melody_SariaSong",
    "Item_Melody_ShadowNocturne", "Item_Melody_SpiritRequiem", "Item_Melody_StormSong", "Item_Melody_SunSong",
    "Item_Melody_TimeSong", "Item_Melody_WaterSerenade", "Item_Melody_ZeldaLullaby", "Item_NayruLove",
    "Item_NutBag_Large", "Item_NutBag_Medium", "Item_Ocarina_Fairy", "Item_Ocarina_Time", "Item_PocketEgg",
    "Item_Quiver_Large", "Item_Quiver_Medium", "Item_Range_Bow", "Item_Range_SlingShot", "Item_Scale_Gold",
    "Item_Scale_Silver", "Item_ScrubBusinessSeed", "Item_Shield_Mirror", "Item_StickBag_Large",
    "Item_StickBag_Medium", "Item_Stone_Fire", "Item_Stone_Forest", "Item_Stone_Water", "Item_Sword_Biggoron",
    "Item_Sword_Kokiri", "Item_Token_Gerudo", "Item_Wallet_Large", "Item_Wallet_Medium", "Item_ZeldaLetter",
    "Obj_Heart_Container", "Obj_Heart_Piece", "Obj_Token_Gold", "TBox_ArrowBundle_Large", "TBox_ArrowBundle_Medium",
    "TBox_DekuNutBundle", "TBox_Rupee_Blue", "TBox_Rupee_Gold", "TBox_Rupee_Green", "TBox_Rupee_Purple",
    "TBox_Rupee_Red", "TBox_Shield_Deku", "TBox_Shield_Hylian",
    "Weapon_Sword_Master",
)

# tricks (setting tricks) are written like the starting items, ``-T<ranks>``, the rank being the trick's place in
# data/tricks.json (only append there)
MAX_SEED_DIGITS = 20
HASH_DIGITS = 10  # spoiler.seed_hash


class RaceCode(NamedTuple):
    settings: dict[str, Any]
    seed: str | None
    seed_hash: str | None  # the host's seed hash (10 hex digits, upper case) or None


class SettingsStringError(ValueError):
    pass


def _values(name: str, fmt: int = FORMAT) -> list[Any]:
    """Every value of a field in format `fmt`, in encoding order."""
    since, old_count = GROWN_VALUES.get(name, (0, 0))
    if name in SHRUNK_VALUES and fmt < SHRUNK_VALUES[name][0]:
        return list(SHRUNK_VALUES[name][1])
    allowed = settings_mod.SETTINGS[name][1]
    if allowed is bool:
        return [False, True]
    if allowed is int:
        lo, hi = INT_FIELDS[name]
        return list(range(lo, hi + 1))
    return list(allowed[:old_count] if fmt < since else allowed)


def _payload_length(fields: tuple[str, ...] = FIELDS, fmt: int = FORMAT) -> int:
    total = 1
    for name in fields:
        total *= len(_values(name, fmt))
    n = 1
    while 32 ** n < total:
        n += 1
    return n


def _to_base32(number: int, length: int) -> str:
    out = []
    for _ in range(length):
        number, digit = divmod(number, 32)
        out.append(ALPHABET[digit])
    return "".join(reversed(out))


def _check(body: str) -> str:
    bits = int(hashlib.sha256(body.encode("ascii")).hexdigest()[:4], 16) >> 6  # 10 bits
    return _to_base32(bits, 2)


def encode(values: dict[str, Any], seed: str | int | None = None, seed_hash: str | None = None) -> str:
    """Settings string for `values` (a full or partial settings dict; missing settings = defaults).

    `seed_hash` (the seed hash of a built seed, needs `seed`) lets the racers who paste the string check that
    they got the same seed."""
    settings = settings_mod.build({k: v for k, v in values.items() if k in FIELDS or k in ("start_with", "tricks")})
    number = 0
    for name in FIELDS:
        choices = _values(name)
        value = settings[name]
        if value not in choices:
            raise SettingsStringError(f"{name}: {value!r} cannot be written in a settings string")
        number = number * len(choices) + choices.index(value)
    body = f"{PREFIX}{FORMAT}-{_to_base32(number, _payload_length())}"
    has_seed = seed is not None and bool(str(seed).strip())
    if has_seed:
        from .__main__ import seed_to_int
        body += f"|{seed_to_int(str(seed).strip())}"
    if seed_hash:
        if not has_seed:
            raise SettingsStringError("a seed hash needs a seed")
        seed_hash = seed_hash.strip().upper()
        if not re.fullmatch(rf"[0-9A-F]{{{HASH_DIGITS}}}", seed_hash):
            raise SettingsStringError(f"not a seed hash: {seed_hash!r}")
        body += f"#{seed_hash}"
    items = ""
    for name in filter(None, settings["start_with"].split(",")):
        if name not in START_ITEMS:
            raise SettingsStringError(f"start_with: {name!r} cannot be written in a settings string")
        items += _to_base32(START_ITEMS.index(name), 2)
    ranks = list(settings_mod.tricks())
    chosen = "".join(_to_base32(ranks.index(t), 2) for t in filter(None, settings["tricks"].split(",")))
    head, _, tail = body.partition("|")
    seed_part, _, hash_part = tail.partition("#")
    if items:
        body += f"+{items}"
    if chosen:
        body += f"*{chosen}"
    return (head + _check(body) + (f"-{seed_part}" if seed_part else "")
            + (f"-H{hash_part}" if hash_part else "") + (f"-I{items}" if items else "")
            + (f"-T{chosen}" if chosen else ""))


def decode(text: str) -> tuple[dict[str, Any], str | None]:
    """(full settings dict, seed or None) from a settings string; `SettingsStringError` if it is not valid."""
    code = decode_full(text)
    return code.settings, code.seed


def decode_full(text: str) -> RaceCode:
    """`decode`, plus the host's seed hash if the string has one."""
    s = "".join(text.split()).upper()
    if not s:
        raise SettingsStringError("the settings string is empty")
    m = re.fullmatch(rf"{PREFIX}(\d+)-([0-9A-Z]+)(?:-(\d+)(?:-H([0-9A-F]+))?)?(?:-I([0-9A-Z]+))?(?:-T([0-9A-Z]+))?", s)
    if not m:
        raise SettingsStringError(f"not an OoTRR settings string (expected {PREFIX}{FORMAT}-...)")
    fmt = int(m.group(1))
    fields = FIELDS if fmt == FORMAT else OLD_FIELDS.get(fmt)
    if fields is None:
        readable = ", ".join(str(f) for f in sorted([FORMAT, *OLD_FIELDS]))
        raise SettingsStringError(f"settings string of format {m.group(1)}; this version of OoTRR reads "
                                  f"formats {readable} (use the same OoTRR version)")
    code = "".join(_READ_AS.get(c, c) for c in m.group(2))
    seed, seed_hash = m.group(3), m.group(4)
    length = _payload_length(fields, fmt)
    if len(code) != length + 2 or any(c not in ALPHABET for c in code):
        raise SettingsStringError("the settings string is damaged (wrong length or letters)")
    if seed is not None and len(seed) > MAX_SEED_DIGITS:
        raise SettingsStringError("the seed in the settings string is too long")
    if seed_hash is not None and len(seed_hash) != HASH_DIGITS:
        raise SettingsStringError("the seed hash in the settings string is damaged (wrong length)")
    payload, check = code[:length], code[length:]
    items = "".join(_READ_AS.get(c, c) for c in m.group(5) or "")
    if len(items) % 2 or any(c not in ALPHABET for c in items):
        raise SettingsStringError("the starting items of the settings string are damaged")
    chosen = "".join(_READ_AS.get(c, c) for c in m.group(6) or "")
    if len(chosen) % 2 or any(c not in ALPHABET for c in chosen):
        raise SettingsStringError("the tricks of the settings string are damaged")
    body = (f"{PREFIX}{fmt}-{payload}" + (f"|{seed}" if seed is not None else "")
            + (f"#{seed_hash}" if seed_hash is not None else "") + (f"+{items}" if items else "")
            + (f"*{chosen}" if chosen else ""))
    if _check(body) != check:
        raise SettingsStringError("the settings string is damaged (check letters do not match): copy it again")
    number = 0
    for c in payload:
        number = number * 32 + ALPHABET.index(c)
    picked: dict[str, Any] = {}
    for name in reversed(fields):
        choices = _values(name, fmt)
        number, index = divmod(number, len(choices))
        picked[name] = choices[index]
        if name in SHRUNK_VALUES and fmt < SHRUNK_VALUES[name][0]:
            picked[name] = SHRUNK_VALUES[name][2].get(picked[name], picked[name])
    if number:
        raise SettingsStringError("the settings string is damaged (value out of range)")
    ranks = [ALPHABET.index(items[i]) * 32 + ALPHABET.index(items[i + 1]) for i in range(0, len(items), 2)]
    if any(rank >= len(START_ITEMS) for rank in ranks):
        raise SettingsStringError("the settings string has a starting item this version of OoTRR does not know")
    picked["start_with"] = [START_ITEMS[rank] for rank in ranks]
    known = list(settings_mod.tricks())
    ranks = [ALPHABET.index(chosen[i]) * 32 + ALPHABET.index(chosen[i + 1]) for i in range(0, len(chosen), 2)]
    if any(rank >= len(known) for rank in ranks):
        raise SettingsStringError("the settings string has a trick this version of OoTRR does not know")
    picked["tricks"] = [known[rank] for rank in ranks]
    try:
        settings = settings_mod.build(picked)
    except settings_mod.SettingsError as exc:
        raise SettingsStringError(f"the settings string holds invalid settings: {exc}") from None
    return RaceCode(settings, str(int(seed)) if seed is not None else None, seed_hash)


# ---- hash symbols ----------------------------------------------------------------------------------------------
# 32 recognisable items of the game (drawn by the app, never read from game files); never reorder
SYMBOLS: tuple[str, ...] = (
    "Deku Stick", "Deku Nut", "Bomb", "Fairy Bow", "Fire Arrow", "Ice Arrow", "Light Arrow", "Slingshot",
    "Ocarina", "Hookshot", "Boomerang", "Lens of Truth", "Magic Bean", "Megaton Hammer", "Bottle", "Kokiri Sword",
    "Master Sword", "Deku Shield", "Hylian Shield", "Iron Boots", "Hover Boots", "Goron Bracelet", "Silver Scale",
    "Heart Container", "Rupee", "Gold Skulltula", "Triforce", "Compass", "Small Key", "Boss Key", "Din's Fire",
    "Fairy",
)
HASH_SYMBOLS = 5


def hash_symbols(seed_hash: str) -> list[str]:
    """The 5 symbol names of a seed hash (hex string, at least 7 digits)."""
    value = int(seed_hash[:7], 16) >> 3  # 25 bits
    return [SYMBOLS[(value >> (5 * (HASH_SYMBOLS - 1 - i))) & 31] for i in range(HASH_SYMBOLS)]
