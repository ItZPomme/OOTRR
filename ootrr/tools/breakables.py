"""Writes the data files of the shuffled breakables (all but the pots and the pillars) from the game's maps.

    python -m ootrr.tools.breakables --romfs ROMFS            # ootrr/data/crates.json, grass.json, rocks.json...
    python -m ootrr.tools.breakables --romfs ROMFS --count    # only counts the actors per area

One location per object: an actor standing at the same place in the child and the adult map of an area is one check,
taken at either age (merge_ages; not in the Market, whose two ages are different places). The area's region gives the
access, rooms and hidden actors are not modelled, dungeon ones are `no_progression`. Left out: actors with a presence
flag, the Dream World, the collapsing tower, the Haunted Wasteland of the child (unreachable) and the other actors of
the same families (the bug-hiding rocks, the grass drawings, the fire and Jabu crates...).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

from ..formats.byml import read_byml
from ..formats.zs import ZsCodec

DATA = Path(__file__).resolve().parent.parent / "data"

# kind -> (actors, data file, label of the location names, logic needed to break it)
BREAK = "can_blast_or_smash"
RANGED = "(child_ranged or can_use(Bow) or can_use(Progressive_Hookshot))"
KINDS = {
    "crate": (("Obj_BrokenBox_A_01",), "crates.json", "Crate", None),
    "grass": (("Obj_Plant_Grass_A_01", "Obj_Plant_Grass_A_03", "Obj_Plant_Grass_A_01_Respawn"), "grass.json", "Grass", None),
    "rock": (("Obj_LiftRock_A_01", "Obj_LiftRock_A_03"), "rocks.json", "Rock", None),
    "boulder": (("Obj_BrokenRock_A_01", "Obj_BrokenRock_A_02"), "boulders.json", "Boulder", BREAK),
    "hive": (("Obj_Kokiri_Beehive_A_01",), "beehives.json", "Beehive", f"{BREAK} and {RANGED}"),
    "palm": (("Obj_Gerudo_PalmFruit_A_01",), "palm_fruits.json", "Palm Fruit", RANGED),
    "tree": (("Obj_Tree_A_01", "Obj_Tree_A_02", "Obj_Tree_Tutorial_A_01", "Obj_Gerudo_PalmTree_A_01"),
             "trees.json", "Tree", None),
    "ice": (tuple(f"Obj_BrokenIcePillar_A_0{i}" for i in range(1, 5)), "ice_pillars.json", "Ice Pillar", BREAK),
}
# kinds that never hold an item the seed needs, wherever they are (their logic is not checked in game)
JUNK_ONLY = {"boulder", "hive", "palm", "tree", "ice"}
SAME_PLACE = 0.5  # metres: copies of one object are closer than that, neighbours are farther
# folders only these newer kinds look into (the older files keep their locations)
EXTRA_FOLDERS = {
    "FireTemple": ("Fire Temple", "Fire Temple", True),
    "IceCavern": ("Ice Cavern", "Ice Cavern", True),
    "InsideGanonCastle": ("Ganons Castle Water Trial", "Ganon", True),
}
# Banc folder -> (region, name prefix, in a dungeon)
FOLDERS = {
    "KokiriForest": ("Kokiri Forest", "KF", False),
    "LostWood": ("Lost Woods", "LW", False),
    "SacredForestMeadow": ("Sacred Forest Meadow", "SFM", False),
    "HyruleField": ("Hyrule Field", "HF", False),
    "Market": ("Market", "Market", False),
    "HyruleCastle": ("Hyrule Castle", "HC", False),
    "KakarikoVillage": ("Kakariko Village", "Kak", False),
    "Graveyard": ("Graveyard", "GY", False),
    "DeathMountainTrail": ("Death Mountain Trail", "DMT", False),
    "DeathMountainCrater": ("DMC Upper", "DMC", False),
    "GoronCity": ("Goron City", "GC", False),
    "ZoraRiver": ("Zora River", "ZR", False),
    "ZoraDomain": ("Zoras Domain", "ZD", False),
    "ZoraFountain": ("Zoras Fountain", "ZF", False),
    "GerudoValley": ("Gerudo Valley", "GV", False),
    "GerudoFortress": ("Gerudo Fortress", "GF", False),
    "HountedWasteland": ("Haunted Wasteland", "Wasteland", False),
    "DesertColossus": ("Desert Colossus", "Colossus", False),
    "BottomOfTheWell": ("Bottom of the Well", "BotW", True),
    "InsideTheDekuTree": ("Deku Tree Lobby", "Deku Tree", True),
}
SKIPPED_MAPS = {"HountedWasteland_Child_Dynamic", "HountedWasteland_Child_Static"}


def age_rule(map_name: str) -> str:
    if "_Child" in map_name:
        return "is_child"
    if "_Adult" in map_name:
        return "is_adult"
    return "True"


def scan(romfs: Path) -> dict[str, list[dict]]:
    """{kind: [{folder, map, hashes}]} of the actors of every kind. An actor shared by two maps of a folder is one
    spot; so is the copy an alternative map (*_Alternative_*) has at the same place."""
    codec = ZsCodec(romfs)
    actors = {a: k for k, v in KINDS.items() for a in v[0]}
    found: dict[str, list[dict]] = {k: [] for k in KINDS}
    files = sorted((romfs / "Banc").rglob("*.bcett.byml.zs"))
    for i, path in enumerate(files, 1):
        folder = path.parent.name
        name = path.name[:-len(".bcett.byml.zs")]
        if folder not in FOLDERS | EXTRA_FOLDERS or name in SKIPPED_MAPS:
            continue
        print(f"\r[{i}/{len(files)}] {folder:<28}", end="", file=sys.stderr)
        for actor in read_byml(codec.decompress(path)).get("Actors", []) or []:
            kind = actors.get(actor.get("Gyaml"))
            if kind and not actor.get("Presence") and (folder in FOLDERS or kind in JUNK_ONLY):
                found[kind].append({"folder": folder, "map": name, "hash": int(actor["Hash"]),
                                    "at": [float(v) for v in actor["Translate"]]})
    print(file=sys.stderr)
    return found


def same_in_any_age(rules: list[str]) -> str:
    """One rule for the copies of an object: theirs are the same but for the age of their maps."""
    if len(set(rules)) == 1:
        return rules[0]
    rest = {re.sub(r"^is_(child|adult)( and |$)", "", rule) or "True" for rule in rules}
    if len(rest) == 1:
        return rest.pop()
    return " or ".join(f"({rule})" for rule in dict.fromkeys(rules))


def merge_ages(locations: dict, where: dict) -> dict:
    """An object standing at the same place in two maps (child and adult, or an alternative one) is one check, taken
    at either age: the first location keeps its name, gets the hashes of the others and a rule for both. `where`:
    {hash: (folder, map, position)}. The Market is left alone: its two ages are two different places."""
    groups: list[tuple[str, str, set, list, list[str]]] = []  # first name, folder, maps, position, names
    for name, body in locations.items():
        folder, map_name, at = where[body["hashes"][0]]
        near = [g for g in groups if folder != "Market" and g[1] == folder and map_name not in g[2]
                and math.dist(g[3], at) < SAME_PLACE]
        group = min(near, key=lambda g: math.dist(g[3], at), default=None)  # two objects can be closer than that
        if group is None:
            groups.append((name, folder, {map_name}, at, [name]))
        else:
            group[2].add(map_name)
            group[4].append(name)
    out = {}
    for first, _, _, _, names in groups:
        body = dict(locations[first])
        body["hashes"] = list(dict.fromkeys(h for n in names for h in locations[n]["hashes"]))
        body["rule"] = same_in_any_age([locations[n]["rule"] for n in names])
        out[first] = body
    return out


def build(kind: str, spots: list[dict]) -> dict:
    actors, _, label, need = KINDS[kind]
    locations: dict[str, dict] = {}
    numbers: Counter = Counter()
    where: dict = {}
    seen: set = set()
    for spot in sorted(spots, key=lambda s: (s["folder"], s["hash"], s["map"])):
        if (spot["folder"], spot["hash"]) in seen:  # one actor shared by two maps: any age
            continue
        seen.add((spot["folder"], spot["hash"]))
        where[spot["hash"]] = (spot["folder"], spot["map"], spot["at"])
        maps = {o["map"] for o in spots if o["folder"] == spot["folder"] and o["hash"] == spot["hash"]}
        region, prefix, dungeon = (FOLDERS | EXTRA_FOLDERS)[spot["folder"]]
        numbers[prefix] += 1
        ages = {age_rule(m) for m in maps}
        rule = ages.pop() if len(ages) == 1 else "True"
        if need:
            rule = need if rule == "True" else f"{rule} and {need}"
        body = {"region": region, "rule": rule, "hashes": [spot["hash"]],
                "vanilla": "TBox_Rupee_Green", "pot": True, "breakable": kind}
        if dungeon or kind in JUNK_ONLY:
            body["no_progression"] = True
        locations[f"{prefix} {label} {numbers[prefix]}"] = body
    doc = (f"{label}s ({', '.join(actors)}), loaded only with the matching shuffle setting; generated by "
           "`python -m ootrr.tools.breakables`. Same model as data/pots.json: the rule is the age of the map the "
           "actor is in on top of the area's region; rooms and hidden ones are not modelled; dungeon ones "
           "(no_progression) never hold an item the seed needs.")
    if kind in JUNK_ONLY:
        doc += " None of these ever holds an item the seed needs."
    return {"_doc": doc, "locations": merge_ages(locations, where)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--romfs", required=True)
    p.add_argument("--count", action="store_true", help="only print the counts")
    a = p.parse_args(argv)
    found = scan(Path(a.romfs))
    for kind, spots in found.items():
        print(f"{kind}: {len(spots)}", dict(Counter(s["folder"] for s in spots)))
        if not a.count:
            data = build(kind, spots)
            rows = [f"    {json.dumps(n)}: {json.dumps(b)}" for n, b in data["locations"].items()]
            text = ('{\n  "_doc": ' + json.dumps(data["_doc"]) + ',\n  "locations": {\n' + ",\n".join(rows)
                    + "\n  }\n}\n")
            (DATA / KINDS[kind][1]).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
