"""Grottos trading places: the `shuffle_grottos` setting (data/grottos.json) and the `--test-grotto` prototype.

A grotto is a hole and a room under it, both in the same map, with no loading. Two map actors run it, sharing the
platform in the room (the "leaf"): `HidingHole_Entry_01` at the mouth and `HidingHole_Exit_01` in the room (`_02` for
two holes, the same steps; four entries link no leaf, only their exit does). Their scripts (GimmickFlow_Common) move
Link to the anchors the actor links to.

A mapping is {hole whose mouth it is: hole whose room is behind it}. A moved mouth and a moved room each ask for their
own copy of the script, which changes map at the point where the original would move Link (entry: to a start point in
the room, beside its platform and facing away from it, since standing on the platform asks the way out; exit: to a
start point beside the mouth used). Each room has one mouth, so nothing is remembered.

Logic: every room is a region of its own ("Grotto: <name>"), shuffled or not, entered from the region of the mouth
with what opens that mouth; its checks ask only for what the room itself needs. World.set_grottos swaps which room is
behind which mouth. Holes only one age sees trade among themselves.

`--test-grotto LostWood` rotates one map's rooms by retargeting the actors' links instead (no loading).
"""

from __future__ import annotations

import json
import math
import random
from functools import lru_cache
from pathlib import Path
from typing import Any

# This module is also part of the Archipelago world's copy of the logic, which cannot read game files: what does is
# imported by the functions that need it.

ENTRY, LEAF = "HidingHole_Entry_01", "Obj_Plant_MagicBeanLeaf_A_02"
ROOM_ANCHORS = ("HidingHole_HoleEntrance",)  # entry links that belong to the room
# exit links that belong to the mouth ("HoseMovePos" is the game's own spelling)
MOUTH_ANCHORS = ("HidingHole_HoleExit", "HidingHole_HoleExitGo", "HidingHole_HoseMovePos")
FLOW = "GimmickFlow_Common"
ENTRY_MOVE = 147
EXIT_MOVES = {"HidingHole_Exit_01": 28, "HidingHole_Exit_02": 53}  # the steps that move Link, after the fade-out and the HidingHole_IsInPlayer flag
# a map change step with a written destination and the doors' black fade (FadePattern 1; 2 is the blue warp's white)
LEAVE_TEMPLATE = ("Dm_SY_BancChangeArrive", 323)
ROOM_OFFSET = 2.5  # from the platform's centre to the arrival point
START_HASH = 0x00BAD05B0000000
DATA_FILE = Path(__file__).parent / "data" / "grottos.json"
SETTING = "shuffle_grottos"
AGES = ("child", "adult")


@lru_cache(maxsize=None)
def holes() -> dict[str, dict[str, Any]]:
    with DATA_FILE.open(encoding="utf-8") as fh:
        return {h["name"]: h for h in json.load(fh)["holes"]}


def room_region(name: str) -> str:
    """The logic region of a hole's room."""
    return f"Grotto: {name}"


def _ages(name: str) -> tuple[str, ...]:
    return tuple(age for age in AGES if age in holes()[name])


def draw(rng: random.Random) -> dict[str, str]:
    """A random mapping: the rooms of the holes seen at the same ages are shuffled among their mouths."""
    pools: dict[tuple[str, ...], list[str]] = {}
    for name in holes():
        pools.setdefault(_ages(name), []).append(name)
    mapping: dict[str, str] = {}
    for mouths in pools.values():
        rooms = list(mouths)
        rng.shuffle(rooms)
        mapping.update(zip(mouths, rooms))
    return mapping


def check_mapping(mapping: dict[str, str]) -> None:
    names = set(holes())
    if set(mapping) != names or set(mapping.values()) != names:
        raise ValueError("grottos: every mouth needs one room and every room one mouth")
    for mouth, room in mapping.items():
        if _ages(mouth) != _ages(room):
            raise ValueError(f"grottos: {room} cannot be behind the mouth of {mouth} (ages)")


def _holes(actors: list[dict]) -> list[tuple[dict, dict, dict[int, str]]]:
    """(entry, exit, {linked hash: role}) of a map's grottos, sorted by the mouth's z (stable between runs)."""
    by_hash = {a["Hash"]: a for a in actors}
    roles: dict[int, str] = {}
    for actor in actors:
        for link in actor.get("Links", []):
            target = by_hash.get(link["Dst"])
            if target is not None:
                roles[link["Dst"]] = LEAF if target["Gyaml"] == LEAF else target.get("Name", "")

    def leaf(actor: dict) -> int | None:
        return next((l["Dst"] for l in actor.get("Links", []) if roles.get(l["Dst"]) == LEAF), None)

    def event(actor: dict) -> str:
        return (actor.get("Dynamic") or {}).get("RequestEventName", "")

    def distance(a: dict, b: dict) -> float:
        return math.hypot(*(float(a["Translate"][i]) - float(b["Translate"][i]) for i in (0, 2)))

    entries = [a for a in actors if event(a) == ENTRY]
    exits = [a for a in actors if event(a) in EXIT_MOVES]
    by_leaf = {leaf(a): a for a in exits if leaf(a) is not None}
    pairs = [(a, by_leaf[leaf(a)], roles) for a in entries if leaf(a) in by_leaf]
    paired = {p[0]["Hash"] for p in pairs}
    taken = {p[1]["Hash"] for p in pairs}
    for entry in entries:  # an entry without a leaf takes the nearest way out left over
        left = [a for a in exits if a["Hash"] not in taken]
        if entry["Hash"] not in paired and left:
            way_out = min(left, key=lambda a: distance(a, entry))
            taken.add(way_out["Hash"])
            pairs.append((entry, way_out, roles))
    return sorted(pairs, key=lambda pair: -float(pair[0]["Translate"][2]))


def _retargeted(actor: dict, source: dict, names: tuple[str, ...], roles: dict[int, str]) -> list[dict]:
    """`actor`'s links, those whose target plays one of `names` taking the target `source` has for that role."""
    wanted = {roles.get(l["Dst"]): l["Dst"] for l in source["Links"]}
    links = []
    for link in actor["Links"]:
        role = roles.get(link["Dst"])
        links.append(dict(link, Dst=wanted.get(role, link["Dst"])) if role in names else dict(link))
    return links


def rotate(actors: list[dict]) -> dict[int, dict[str, Any]]:
    """{actor hash: {"__links": [...]}}: hole i leads into the room of hole i + 1, which leads back out of hole i."""
    holes = _holes(actors)
    if len(holes) < 2:
        return {}
    changes: dict[int, dict[str, Any]] = {}
    for i, (entry, way_out, roles) in enumerate(holes):
        next_entry, next_exit, _ = holes[(i + 1) % len(holes)]
        changes[int(entry["Hash"])] = {"__links": _retargeted(entry, next_entry, (*ROOM_ANCHORS, LEAF), roles)}
        changes[int(next_exit["Hash"])] = {"__links": _retargeted(next_exit, way_out, MOUTH_ANCHORS, roles)}
    return changes


def parse_pair(spec: str) -> list[tuple[str, int]]:
    """"LostWood:1=KokiriForest:1" -> [("LostWood", 1), ("KokiriForest", 1)]; holes count from 1, largest z first."""
    ends = [end.partition(":") for end in spec.split("=")]
    if len(ends) != 2 or any(not area or not n.isdigit() or int(n) < 1 for area, _, n in ends):
        raise ValueError(f"{spec}: expected AREA:HOLE=AREA:HOLE")
    return [(area, int(n)) for area, _, n in ends]


def _map_actors(codec: ZsCodec, romfs: Path, map_name: str) -> list[dict]:
    from .formats.byml import read_byml
    area = map_name.rsplit("_", 1)[0]
    actors: list[dict] = []
    for part in ("Static", "Dynamic"):
        path = romfs / "Banc" / area / f"{map_name}_{part}.bcett.byml.zs"
        if path.exists():
            actors += read_byml(codec.decompress(path))["Actors"]
    return actors


def _hole(codec: ZsCodec, romfs: Path, area: str, number: int, age: str) -> dict[str, Any] | None:
    """The actors and places of one grotto on the map of an age, None if that map has no such hole."""
    map_name = f"{area}_{age}"
    if not (romfs / "Banc" / area / f"{map_name}_Static.bcett.byml.zs").exists():
        if age == "Adult":
            return None
        map_name = area  # Hyrule Castle has one map, seen by the child only
    actors = _map_actors(codec, romfs, map_name)
    holes = _holes(actors)
    if number > len(holes):
        return None
    entry, way_out, roles = holes[number - 1]
    by_hash = {a["Hash"]: a for a in actors}
    anchors = {roles[l["Dst"]]: [float(v) for v in by_hash[l["Dst"]]["Translate"]]
               for actor in (entry, way_out) for l in actor["Links"] if l["Dst"] in roles}
    centre, floor = anchors["HidingHole_HoleEntrance"], anchors["HidingHole_FieldExitGo"]
    mouth, beside = anchors["HidingHole_HoleExit"], anchors["HidingHole_HoleExitGo"]
    return {"map": map_name, "number": number, "entry": int(entry["Hash"]), "exit": int(way_out["Hash"]),
            "exit_event": way_out["Dynamic"]["RequestEventName"],
            "room": ([centre[0] - ROOM_OFFSET, floor[1] + 1.0, centre[2]], -math.pi / 2),  # facing away from the platform
            "beside": (beside, math.atan2(beside[0] - mouth[0], beside[2] - mouth[2]))}


def _moves(romfs: Path, spec: str | dict[str, str]) -> list[tuple[dict, dict]]:
    """[(mouth, room behind it)] of the holes that move, for each age that has them. `spec`: a mapping, or the
    --test-grotto pair "AREA:HOLE=AREA:HOLE" (the two trade rooms)."""
    from .formats.zs import ZsCodec
    codec = ZsCodec(romfs)
    if isinstance(spec, str):
        first, second = parse_pair(spec)
        ends = [(first, second), (second, first)]
        wanted = [(age, a, b) for age in AGES for a, b in ends]
    else:
        data = holes()
        wanted = [(age, (data[m]["map"], data[m].get(age)), (data[r]["map"], data[r].get(age)))
                  for age in AGES for m, r in spec.items() if m != r and age in data[m]]
    out = []
    for age, (area, number), (other_area, other_number) in wanted:
        mouth = _hole(codec, romfs, area, number, age.title())
        room = _hole(codec, romfs, other_area, other_number, age.title())
        if mouth and room:
            out.append((mouth, room))
        elif not isinstance(spec, str):
            raise ValueError(f"grottos.json: no {age} hole {area}:{number} or {other_area}:{other_number}")
    if not out and isinstance(spec, str):
        raise ValueError(f"{spec}: no age has both grottos")
    return out


def _key(hole: dict) -> str:
    return f"{hole['map']}_{hole['number']}"


def _go(hole: dict) -> str:
    """The event of `hole`'s mouth."""
    return f"OoTRR_GrottoGo_{_key(hole)}"


def _out(hole: dict) -> str:
    """The event of the way out of `hole`'s room."""
    return f"OoTRR_GrottoOut_{_key(hole)}"


def table_rows(romfs: Path, spec: str | dict[str, str]) -> dict[str, dict[str, dict]]:
    """The RSDB rows of the copied scripts."""
    events, analyzed = {}, {}
    for mouth, room in _moves(romfs, spec):
        for name, entry in ((_go(mouth), ENTRY), (_out(room), room["exit_event"])):
            events[name] = {"__new": True, "__copy_from": entry, "EntryPointName": entry,
                            "FlowchartFileName": f"Work/Event/EventFlow/{name}.evfc"}
            analyzed[name] = {"__new": True, "__copy_from": entry}
    return {"EventSetting": events, "GameAnalyzedEventInfo": analyzed}


def _write_script(builder, out_romfs: Path, name: str, before: int, map_name: str, point: str) -> None:
    """A copy of the grotto scripts that changes map in front of step `before`, and ends there."""
    from .formats import evfl
    folder = builder.romfs / "Event" / "EventFlow"
    load = lambda n: builder.codec.decompress(folder / f"{n}.bfevfl.zs")
    raw, leaver = load(FLOW), load(LEAVE_TEMPLATE[0])
    change = ("GameSystemActor", "EventReserveBancChange")
    flow = evfl.ensure_actor_member(evfl.rename_flow(raw, FLOW, name), change[0], "action", change[1])
    node = {"actor": change[0], "action": change[1], "template": (leaver, evfl.event_params(leaver, LEAVE_TEMPLATE[1])),
            "set": {"NextBanc": map_name, "NextStartPos": point, "BootEventName": ""}, "next": None}
    flow, count = evfl.insert_flow(flow, None, [node], before=before)
    if not count:
        raise ValueError(f"{FLOW}: nothing leads to step {before}")
    builder.restbl.set(f"Event/EventFlow/{name}.bfevfl",
                       builder.restbl.get(f"Event/EventFlow/{FLOW}.bfevfl") + max(0, len(flow) - len(raw)))
    path = out_romfs / f"Event/EventFlow/{name}.bfevfl.zs"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(builder.codec.compress(path.name, flow))


def write(builder, spec: str | dict[str, str], out_romfs: Path) -> list[str]:
    """Writes the moved grottos into the mod; called once every other map and script edit is done."""
    from . import boss_rooms
    from .formats.byml import byml_version, read_byml, write_byml
    files = boss_rooms._Files(builder, out_romfs)
    points: dict[str, list[tuple[str, tuple]]] = {}  # {map: [(start point, (position, yaw))]}
    events: dict[str, dict[int, str]] = {}  # {map: {actor hash: event it asks for}}
    moves = _moves(builder.romfs, spec)
    for mouth, room in moves:
        room_point, mouth_point = f"OoTRR_GrottoRoom_{_key(room)}", f"OoTRR_GrottoMouth_{_key(mouth)}"
        points.setdefault(room["map"], []).append((room_point, room["room"]))
        points.setdefault(mouth["map"], []).append((mouth_point, mouth["beside"]))
        events.setdefault(mouth["map"], {})[mouth["entry"]] = _go(mouth)
        events.setdefault(room["map"], {})[room["exit"]] = _out(room)
        _write_script(builder, out_romfs, _go(mouth), ENTRY_MOVE, room["map"], room_point)
        _write_script(builder, out_romfs, _out(room), EXIT_MOVES[room["exit_event"]], mouth["map"], mouth_point)
    count = 0
    for map_name in sorted(points):
        area = map_name.rsplit("_", 1)[0]  # one folder for both ages
        wanted = dict(events.get(map_name, {}))
        for part in ("Static", "Dynamic"):
            rel = f"Banc/{area}/{map_name}_{part}.bcett.byml.zs"
            raw = files.read(rel)
            root = read_byml(raw)
            found = [a for a in root["Actors"] if int(a["Hash"]) in wanted]
            for actor in found:
                actor["Dynamic"]["RequestEventName"] = wanted.pop(int(actor["Hash"]))
            if part == "Static":
                for point, (position, yaw) in points[map_name]:
                    boss_rooms._add_start_point(files, map_name, point, position, yaw)
                    boss_rooms._add_start_actor(root, START_HASH + count, point, position, yaw)
                    count += 1
            if found or part == "Static":
                files.write(rel, raw, write_byml(root, byml_version(raw)))
        if wanted:
            raise ValueError(f"{map_name}: grotto actors {sorted(wanted)} not found")
    return [f"grottos: {len(moves)} mouths lead to another room"]


def test_changes(romfs: Path, area: str) -> dict[int, dict[str, Any]]:
    """The changes for the child and adult maps of an area (e.g. "LostWood")."""
    from .formats.byml import read_byml
    from .formats.zs import ZsCodec
    codec = ZsCodec(romfs)
    changes: dict[int, dict[str, Any]] = {}
    for age in ("Child", "Adult"):
        actors: list[dict] = []
        for part in ("Static", "Dynamic"):
            path = romfs / "Banc" / area / f"{area}_{age}_{part}.bcett.byml.zs"
            if path.exists():
                actors += read_byml(codec.decompress(path))["Actors"]
        changes.update(rotate(actors))
    if not changes:
        raise ValueError(f"{area}: no two grottos to swap")
    return changes
