"""Boss shuffle (setting `shuffle_bosses`, data in data/bosses.json): the boss room behind a dungeon's boss door may be
another dungeon's. All eight are drawn together; a child and an adult boss may trade places whenever the age that gets
to the door can beat the boss.

A mapping is {dungeon: dungeon whose boss waits behind its boss door}. Logic only for now: the PC-built mod cannot move
the boss rooms yet (settings.GAME_LOCKED). Pre-completed dungeons keep their boss.
"""

from __future__ import annotations

import json
import random
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

DATA_FILE = Path(__file__).parent / "data" / "bosses.json"
SETTING = "shuffle_bosses"


@lru_cache(maxsize=None)
def bosses() -> dict[str, dict[str, Any]]:
    with DATA_FILE.open(encoding="utf-8") as fh:
        return json.load(fh)["bosses"]


def draw(rng: random.Random, kept: Iterable[str] = ()) -> dict[str, str]:
    """A random mapping; the dungeons of `kept` keep their own boss."""
    kept = set(kept)
    doors = [d for d in bosses() if d not in kept]
    guests = list(doors)
    rng.shuffle(guests)
    return {**{d: d for d in bosses() if d in kept}, **dict(zip(doors, guests))}


def check_mapping(mapping: dict[str, str]) -> None:
    if set(mapping) != set(bosses()) or set(mapping.values()) != set(bosses()):
        raise ValueError("boss shuffle: every boss door needs one boss and every boss one door")
