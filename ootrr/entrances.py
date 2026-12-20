"""Dungeon entrance shuffle (setting `shuffle_dungeon_entrances`, data in data/entrances.json).

A mapping is {entrance: dungeon behind it}, both named after a dungeon: the entrance by the dungeon it leads to in the
original game. The doors are swapped as pairs: leaving a dungeon through its door brings Link back to the entrance he
used, and so does its blue warp (`script_changes`). Warp songs and the way back to a dungeon's entrance (Navi) keep their original destinations.

Logic: the exit through an entrance asks for that entrance's door AND for what the dungeon behind it takes for granted
(`inside`), so a dungeon's rules never meet an age or items they were not written for. A dungeon only goes to an
entrance that lets in every age it needs (`needs`): an adult dungeon never sits behind a child-only entrance (Jabu-Jabu,
Bottom of the Well) and the other way round; the Deku Tree, Dodongo's Cavern and Spirit Temple entrances are open to
both ages.

The Deku Tree entrance, closed to adults in the original game, lets them in when its new dungeon takes adults: the
rocks in the tree's mouth are removed, its adult collision is replaced by the child's, and the tree opens its mouth for
adults (`pack_changes`).

Game: the destination values of the maps' entrance actors change (`actor_changes`), plus those Deku Tree changes; the
rocks' and the adult mouth's collision is also baked in the map's static compound (`collision_removals`).
"""

from __future__ import annotations

import json
import random
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

DATA_FILE = Path(__file__).parent / "data" / "entrances.json"
SETTING = "shuffle_dungeon_entrances"
# every destination value of an entrance actor: those absent from the new destination are removed
ENTER_KEYS = ("NextBancParamNameAdult", "NextBancParamNameChild", "NextStartPosName", "NextEventName",
              "InitEventName", "InitEventFlag")
LEAVE_KEYS = ("NextBancParamNameAdult", "NextBancParamNameChild", "NextStartPosName", "NextEventName",
              "IsAlternativeGameDataBool", "AddEventFlag", "AddEventName")


@lru_cache(maxsize=None)
def dungeons() -> dict[str, dict[str, Any]]:
    with DATA_FILE.open(encoding="utf-8") as fh:
        return json.load(fh)["dungeons"]


def door_ages(entrance: str) -> set[str]:
    """Ages that can go through an entrance once its dungeon is shuffled."""
    return set(dungeons()[entrance].get("door_ages", dungeons()[entrance]["ages"]))


def compatible(entrance: str, dungeon: str) -> bool:
    """May `dungeon` sit behind `entrance`? Every age the dungeon needs can go through the door, and at least one of
    the dungeon's own ages can. A dungeon "closed_to_others" (Ice Cavern: the child gets in but can do nothing there)
    only takes a door that no other age can use."""
    ages = door_ages(entrance)
    if dungeons()[dungeon].get("closed_to_others") and not ages <= set(dungeons()[dungeon]["ages"]):
        return False
    return set(dungeons()[dungeon]["needs"]) <= ages and bool(ages & set(dungeons()[dungeon]["ages"]))


def check_mapping(mapping: Mapping[str, str]) -> None:
    names = set(dungeons())
    if set(mapping) != names or set(mapping.values()) != names:
        raise ValueError("dungeon entrances: every dungeon needs one entrance and every entrance one dungeon")
    for entrance, dungeon in mapping.items():
        if not compatible(entrance, dungeon):
            raise ValueError(f"dungeon entrances: {dungeon} cannot be behind the {entrance} entrance (ages)")


def draw(rng: random.Random) -> dict[str, str]:
    """A random mapping among the age-compatible ones, all equally likely (shuffles until one fits: about one in a few
    hundred does)."""
    names = list(dungeons())
    guests = list(names)
    for _ in range(100_000):
        rng.shuffle(guests)
        if all(compatible(e, d) for e, d in zip(names, guests)):
            return dict(zip(names, guests))
    raise ValueError("dungeon entrances: no compatible mapping found")


def exit_rule(entrance: str, dungeon: str) -> str:
    return f"({dungeons()[entrance]['door']}) and ({dungeons()[dungeon]['inside']})"


def _opened(mapping: Mapping[str, str]) -> list[dict[str, Any]]:
    """Entrances closed to adults in the original game that this mapping opens (their new dungeon takes adults)."""
    data = dungeons()
    return [data[e] for e, d in mapping.items()
            if e != d and "adult_blockers" in data[e] and "adult" in data[d]["ages"]]


def pack_changes(mapping: Mapping[str, str]) -> dict[str, dict[str, dict]]:
    """Actor archive changes of a mapping ({actor: {inner file: {key: value}}}, World.pack_changes)."""
    return {actor: {name: dict(fields) for name, fields in files.items()}
            for entrance in _opened(mapping) for actor, files in entrance.get("adult_packs", {}).items()}


def collision_removals(mapping: Mapping[str, str]) -> dict[str, list[int]]:
    """Baked collision to take away ({static compound file: [actor hash]}, formats/bphsc)."""
    return {cell: list(actors) for entrance in _opened(mapping)
            for cell, actors in entrance.get("adult_collision", {}).items()}


def _redirect(values: Mapping[str, str], keys: tuple[str, ...]) -> dict[str, str | None]:
    return {k: values.get(k) for k in keys}


def script_changes(mapping: Mapping[str, str]) -> dict[str, list]:
    """Script changes of a mapping (the destinations written in scripts, not taken from a map actor).
    returns: the blue warp of a moved dungeon ends outside the entrance used, `child` / `adult` being the map and start
    point there. `dungeon` names the moved dungeon (the boss
    shuffle's exit uses it, boss_rooms.destinations). swallows: an entrance opened by a script leads into its new dungeon. Empty when nothing moved."""
    data = dungeons()
    returns, swallows = [], []
    for entrance, dungeon in mapping.items():
        if entrance == dungeon:
            continue
        if "warp" in data[dungeon]:
            back = data[entrance]["back"]
            returns.append({"dungeon": dungeon, **data[dungeon]["warp"], **{
                age: [back[f"NextBancParamName{age.title()}"], back["NextStartPosName"], back["NextEventName"]]
                for age in ("child", "adult")}})
        if "script_enter" in data[entrance]:
            to = data[dungeon]["to"]
            swallows.append({**data[entrance]["script_enter"], "to": [
                to["NextBancParamNameChild"], to["NextStartPosName"], to["NextEventName"]]})
    return {"returns": returns, "swallows": swallows} if returns or swallows else {}


def actor_changes(mapping: Mapping[str, str]) -> dict[int, dict]:
    """Map actor changes of a mapping: the outside actors of an entrance lead into its new dungeon (the way out of the
    outside area, FirstEventName, stays the entrance's), and the actors leaving that dungeon lead back outside that
    entrance. Entrances that keep their dungeon are not touched. An entrance closed to adults in the original game
    is opened (its adult_blockers removed) when the dungeon behind it takes adults."""
    data = dungeons()
    out: dict[int, dict] = {}
    for entrance, dungeon in mapping.items():
        if entrance == dungeon:
            continue
        for h in data[entrance]["enter"]:
            out[h] = _redirect(data[dungeon]["to"], ENTER_KEYS)
        for h in data[dungeon]["leave"]:
            out[h] = _redirect(data[entrance]["back"], LEAVE_KEYS)
    for opened in _opened(mapping):
        for h in opened["adult_blockers"]:
            out[h] = {"__delete": True}
        for h, change in opened.get("adult_actors", {}).items():
            out[int(h)] = dict(change)
    return out
