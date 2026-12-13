"""Race helpers: a short settings string to share, and the seed hash shown as 5 item symbols.

Settings string (here of format 3), e.g. ``R3-3FZC33800HV``, ``R3-3FZC33800V0-727557`` with the seed, or
``R3-3FZC33800BZ-727557-HE668CBE6F0`` with the seed and the host's seed hash:

- ``R3``: format version. Format 2 strings (OoTRR 0.3.0 to 0.4.0) are still read, their missing settings
  (`gerudo_card`, `gerudo_fortress`) at the default; another format is refused (`SettingsStringError`).
- then the settings the desktop app shows (`settings_ui.SHOWN`), packed as one mixed-radix number in a fixed
  order (`FIELDS`, frozen for format 3, independent of the app's pages) and written in Crockford base 32;
- two check characters (10 bits of SHA-256 over everything else, seed included), so a typo is refused;
- optionally ``-<seed>``: the seed as the number the generator uses (`__main__.seed_to_int`: a text seed is
  exported as its number, which generates the same seed);
- optionally, after the seed, ``-H<hash>``: the 10 hex digits of the seed hash the host got (`spoiler.seed_hash`).
  It changes nothing in the generation: a racer who builds the seed compares their hash with it, which catches a
  different OoTRR version (same settings and seed, other placement). The check characters cover it, and strings
  without it are unchanged (an OoTRR without this field refuses strings that have it).

Settings the app does not show (`settings_ui.HIDDEN`, `NATIVE_ONLY`) are not in the string: they keep the
generator's defaults, as in the app. Same string + same OoTRR version = same generated seed (the generator's
version changes the placement, see the hash symbols). Changing `FIELDS`, a setting's values or an integer range
means a new format number (`tests/test_race.py` pins format 21, and reading formats 2 to 20). Format 1 (OoTRR before the
dungeon key settings) had the same fields without `small_keys` and `boss_keys`, format 2 without `gerudo_card` and
`gerudo_fortress`, format 3 without `key_locations`, `skip_trials`,
`ganon_boss_key` and `ganon_boss_key_count`, format 4 (OoTRR 0.7.0 to 0.7.2) without `skip_tower_collapse`, format 5
(OoTRR 0.8.0 to 0.12.0) without `fast_songs`,
format 6 (first build of OoTRR 0.12.1) without `shuffle_shops` and `shop_prices`, format 7 (OoTRR 0.12.1) without
`hints`, format 8 (OoTRR 0.13.0) without `free_scarecrow`, format 9 without `skulltula_reward_100`, format 10 without
`shuffle_dungeon_entrances`, format 11 without the `shuffle_skulltulas` value `dungeons`, format 12 without `short_memory_game`, format 13 without `shuffle_pots`, format 14 without `unchecked_tint`, format 15 without `shuffle_crates`, `shuffle_grass` and `shuffle_rocks`, format 16 without the `hints` value `items_foolish`, format 17 without `precompleted_dungeons`, format 18 without `skulltula_max_reward`, format 19 without `cheap_great_fairies`, format 20 without `easy_fishing` (formats 2 to 19 also
have the `open_forest` value `ask`, now read as `closed`).

Hash symbols: the first 25 bits of the seed hash (`spoiler.seed_hash`, 10 hex digits, which covers the settings,
the placement and the version) pick 5 of the 32 `SYMBOLS`. The desktop app draws them, the spoiler log names them.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, NamedTuple

from . import settings as settings_mod

FORMAT = 22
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
# of open_forest (older strings read it as "closed", SHRUNK_VALUES); format 19 added skulltula_max_reward; format 20 added cheap_great_fairies; format 21 added easy_fishing; format 22 added ice_traps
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
                                          21: FIELDS[:FIELDS.index("ice_traps")]}
# a setting that gained values: field -> (first format with them, number of values in the older formats)
GROWN_VALUES: dict[str, tuple[int, int]] = {"shuffle_skulltulas": (12, 3), "hints": (17, 2)}
# a setting that lost values: field -> (first format without them, the older formats' values, {old value: read as})
SHRUNK_VALUES: dict[str, tuple[int, tuple[Any, ...], dict[Any, Any]]] = {
    "open_forest": (18, ("closed", "closed_deku", "open", "ask"), {"ask": "closed"})}
# encoded range of the integer settings (counts of a condition: the widest range `settings.build` accepts)
INT_FIELDS = {"bridge_count": (0, 20), "ganon_boss_key_count": (0, 20), "cucco_count": (1, 7), "big_poe_count": (1, 5)}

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
    settings = settings_mod.build({k: v for k, v in values.items() if k in FIELDS})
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
    head, _, tail = body.partition("|")
    seed_part, _, hash_part = tail.partition("#")
    return (head + _check(body) + (f"-{seed_part}" if seed_part else "")
            + (f"-H{hash_part}" if hash_part else ""))


def decode(text: str) -> tuple[dict[str, Any], str | None]:
    """(full settings dict, seed or None) from a settings string; `SettingsStringError` if it is not valid."""
    code = decode_full(text)
    return code.settings, code.seed


def decode_full(text: str) -> RaceCode:
    """`decode`, plus the host's seed hash if the string has one."""
    s = "".join(text.split()).upper()
    if not s:
        raise SettingsStringError("the settings string is empty")
    m = re.fullmatch(rf"{PREFIX}(\d+)-([0-9A-Z]+)(?:-(\d+)(?:-H([0-9A-F]+))?)?", s)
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
    body = (f"{PREFIX}{fmt}-{payload}" + (f"|{seed}" if seed is not None else "")
            + (f"#{seed_hash}" if seed_hash is not None else ""))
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
