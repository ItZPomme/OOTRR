"""Pre-completed dungeons (setting `precompleted_dungeons`).

A pre-completed dungeon is treated as already beaten from the new game:

- its boss reward (the stone or medallion its boss holds, shuffled or not) is given at the start;
- every shuffled location inside it holds junk (a foolish area the player can skip), and its own dungeon items
  (keys, map, compass) leave the item pool;
- the world changes its boss brings that are known in the files are applied from the start (data/precompleted.json:
  start flags, map actors, script steps), with the logic events that stand for them.

Which dungeons: `precompleted_dungeons` is a count ("0" to "8") or "random" (0 to 8). The choice is resolved from the
seed by `resolve`, before the world is built (as the starting age, see `starting.resolve`), into the internal setting
`precompleted_mask` (bit i = DUNGEONS[i]). A world built from unresolved settings has no pre-completed dungeon.
"""

from __future__ import annotations

import json
import random
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "precompleted.json"
SETTING = "precompleted_dungeons"
MASK = "precompleted_mask"
COUNTS = tuple(str(n) for n in range(9))
SALT_COUNT, SALT_CHOICE = 2, 3  # starting.mix salts (1 = starting age)


@lru_cache(maxsize=1)
def data() -> dict[str, dict]:
    with DATA.open(encoding="utf-8") as fh:
        return json.load(fh)["dungeons"]


def dungeons() -> list[str]:
    """The dungeons that can be pre-completed, in bit order."""
    return list(data())


def resolve(settings: dict, seed: int) -> dict:
    """Settings with `precompleted_mask` drawn from the seed (a copy)."""
    from .starting import mix

    s = dict(settings)
    value = s.get(SETTING, "0")
    names = dungeons()
    if value == "0":
        s[MASK] = 0
        return s
    count = mix(seed, SALT_COUNT) % (len(names) + 1) if value == "random" else int(value)
    chosen = random.Random(mix(seed, SALT_CHOICE)).sample(range(len(names)), count)
    s[MASK] = sum(1 << i for i in chosen)
    return s


def chosen(settings: dict) -> list[str]:
    """The pre-completed dungeons of resolved settings, in data order."""
    mask = int(settings.get(MASK, 0) or 0)
    return [name for i, name in enumerate(dungeons()) if mask >> i & 1]
