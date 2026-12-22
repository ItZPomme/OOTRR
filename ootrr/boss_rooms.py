"""Game side of the boss shuffle (data in data/boss_rooms.json): behind a dungeon's boss door, the passage into another
dungeon's boss room.

In the door's arena: that boss's room models show instead of the arena's own, so that it is what appears through the
open door, and a trigger of the dungeon exit kind loads the boss's map just inside its door. The arena's own models
stay in the map for a visit from another door: a saved flag per map (set by the passage's script) picks which of the
two is present. After the fight, the boss's exit script leads where the door's dungeon ends (bosses with an `exit`
entry). Checked in game for the pairs named in the data file only.
"""

from __future__ import annotations

import copy
import json
import ast
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from .formats import evfl
from .formats.byml import U32, U64, byml_version, read_byml, write_byml
from .tools.events import event_line

DATA_FILE = Path(__file__).parent / "data" / "boss_rooms.json"
START_POS = "Banc/BancBasedResource/StartPos.byml.zs"
PASSAGE_TEMPLATE, PASSAGE_ENTRY = "Dm_SY_BancChangeGo", "EntryPoint0"
BACK_NAME = "OoTRR_BossBack"  # the way back's script: a plain copy, since the game's own ends every visit (GO_ENTRIES)
# the scripts of the way into a dungeon from outside: a visit left without its exit (song, reset) ends there
GO_ENTRIES = {"Dm_SY_BancChangeGo": ("EntryPoint0", "LakeToJabuJabu"),
              "Dm_SY_BancChangeGo_RunningRace": ("BancChangeGo_ZoraDomain",)}  # Lake Hylia -> Water Temple
# a map change step whose destination is written in it: the passage script's own takes it from the door actor
# (arguments), which a door's opening script does not get (infinite loading screen, checked in game)
LEAVE_TEMPLATE = ("Dm_SY_BancChange_EscapeDungeon", 23)
# the arrival after a boss met behind another door: a balloon asked for during the leaving scene is lost with the map
# change, so a short arrival event asks for it (steps of the Spirit Temple's arrival, the same file as the exits)
ARRIVE_FLOW, ARRIVE_ENTRY = "Dm_SY_BancChange_EscapeDungeon", "SpiritTemple_Level_Room_34_Escape"
ARRIVE_ROW = "BancChangeArrive_DungeonWarp_Base"
ARRIVE_STEPS = {"participate": 1, "fade": 157, "wait": 163, "camera": 225}
ARRIVE_FRAMES = 150  # after the fade-in, before the balloon: asked sooner, counted as shown but not seen
SETTER_TEMPLATE = "DoorOfTime"  # a script with a SetGameDataBool step to copy
ENTRY_HASH = 0x00BAD0551234568
MODEL_HASH = 0x00BAD0560000000
TRIGGER_HASH = 0x00BAD0570000000
VIEW_HASH = 0x00BAD0551234567
# the way back: walking out of a visited room through its own boss door brings Link back into it. The area sits this
# far outside the door, thin enough never to reach the room (an exit asked from inside one is refused, seen in game)
BACK_HASH = 0x00BAD0590000000
BACK_AT, BACK_DEPTH = 1.8, 1.0
START_HASH = 0x00BAD05A0000000  # the area that starts a fight the game only starts from the boss door's script


@lru_cache(maxsize=None)
def data() -> dict[str, Any]:
    with DATA_FILE.open(encoding="utf-8") as fh:
        return json.load(fh)


def moved_doors(mapping: dict[str, str]) -> list[tuple[str, str]]:
    return [(door, guest) for door, guest in mapping.items() if door != guest]


def check(mapping: dict[str, str]) -> None:
    """ValueError for a pair the data cannot build."""
    rooms = data()["rooms"]
    for door, guest in moved_doors(mapping):
        if door not in rooms or guest not in rooms:
            raise ValueError(f"boss rooms: {guest} behind the {door} door cannot be built yet "
                             f"(rooms: {', '.join(rooms)})")


def visit_flag(map_name: str) -> str:
    """Saved flag: true while this map's arena is used as the room of its own boss, reached from another door; false
    (default) while it shows the room behind its own door."""
    return f"OoTRR_BossVisit_{map_name}"


def flags(mapping: dict[str, str]) -> list[str]:
    """The new saved flags of `mapping`."""
    rooms = data()["rooms"]
    return sorted({visit_flag(rooms[name]["map"]) for pair in moved_doors(mapping) for name in pair}
                  | {wait_flag(rooms[guest]) for _, guest in moved_doors(mapping) if "start" in rooms[guest]}
                  | {flag for room in _quest_rooms(mapping) for flag in _fight_flags(room)}
                  | {done_flag(room) for room in _rewound_rooms(mapping)})


def passage_name(guest: str) -> str:
    """The script (and its table rows) of the passage into `guest`'s room."""
    return f"OoTRR_BossGo_{data()['rooms'][guest]['map']}"


def arrival_name(guest: str) -> str:
    """The event played where `guest`'s exit arrives."""
    return f"OoTRR_BossArrive_{data()['rooms'][guest]['map']}"


def start_name(room: dict) -> str | None:
    """The event an added area of `room` asks for when its boss is met from another door, for a fight the game only
    starts from the boss door's script (Barinade)."""
    return f"OoTRR_BossStart_{room['map']}" if "start" in room else None


def wait_flag(room: dict) -> str | None:
    """Saved flag: true from the passage into `room` until its start event has run, so that the area starts it once."""
    return f"OoTRR_BossWait_{room['map']}" if "start" in room else None


def fight_flag(room: dict, name: str) -> str:
    """Saved flag: how far the fight of `room`'s boss, met from another door, has gone ("Begun", "Beaten"); false again
    at each passage."""
    return f"OoTRR_Boss{name}_{room['map']}"


def _fight_flags(room: dict) -> list[str]:
    return [fight_flag(room, step["flag"]) for step in room["quest"]["steps"]]


def _quest_rooms(mapping: dict[str, str]) -> list[dict]:
    """The guests' rooms whose boss, way out and heart follow their own dungeon's quest."""
    rooms = data()["rooms"]
    return [rooms[guest] for _, guest in moved_doors(mapping) if "quest" in rooms[guest]]


def done_flag(room: dict) -> str:
    """Saved flag: the quest of `room`'s own dungeon was complete when its boss was gone to from another door, and is
    to be complete again after the fight."""
    return f"OoTRR_BossWasDone_{room['map']}"


def _rewound_rooms(mapping: dict[str, str]) -> list[dict]:
    """The guests' rooms whose own dungeon's quest is taken back to before the fight while their boss is met."""
    rooms = data()["rooms"]
    return [rooms[guest] for _, guest in moved_doors(mapping) if "rewind" in rooms[guest]]


def _game_data_step(files: _Files, flow: bytes, kind: str, name: str, sets: dict) -> tuple[bytes, dict]:
    """A GameDataActor step (`kind` "query" or "action") for `flow`, its parameters copied from a game script."""
    source, event = data()["game_data_steps"][name]
    src = files.builder.codec.decompress(files.builder.romfs / "Event" / "EventFlow" / f"{source}.bfevfl.zs")
    flow = evfl.ensure_actor_member(flow, "GameDataActor", kind, name)
    return flow, {"actor": "GameDataActor", kind: name, "template": (src, evfl.event_params(src, event)), "set": sets}


def _rewind_nodes(files: _Files, flow: bytes, room: dict, at: int, after, leaving: bool) -> tuple[bytes, list[dict]]:
    """Three nodes from index `at`, going on at `after`. A boss whose own dungeon was finished behind another door is
    not in his room (seen in game with Gohma): on the way in, a complete quest goes back to the step before the fight
    and is remembered; `leaving`, a remembered one is complete again."""
    quest = f"Step_{room['rewind']['quest']}"
    if leaving:
        ask = ("EventQueryIsGameDataBool", {"GameDataName": done_flag(room)})
        first = ("EventTriggerSetGameDataEnum", {"GameDataName": quest, "Value": "Complete"})
        then = ("EventTriggerSetGameDataBool", {"GameDataName": done_flag(room), "Value": 0})
    else:
        ask = ("EventQueryIsGameDataEnum", {"GameDataName": quest, "Value": "Complete"})
        first = ("EventTriggerSetGameDataBool", {"GameDataName": done_flag(room), "Value": 1})
        then = ("EventTriggerSetGameDataEnum", {"GameDataName": quest, "Value": room["rewind"]["step"]})
    flow, query = _game_data_step(files, flow, "query", *ask)
    flow, one = _game_data_step(files, flow, "action", *first)
    flow, two = _game_data_step(files, flow, "action", *then)
    # case 0: true
    return flow, [dict(query, cases={0: at + 1, 1: after}), dict(one, next=at + 2), dict(two, next=after)]


def navi_return(builder, out_romfs: Path, flow: bytes, game: str, nodes: list[dict],
                entrances: dict[str, str]) -> bytes:
    """The way back asked from the map `game` when it also holds a boss met behind another door (edits `nodes`, returns
    the script). During such a visit, "dungeon entrance" is the entrance of the door's dungeon, not of the boss's (seen
    in game: Link was taken into a dungeon he never entered, then a black screen leaving it). Every way out also ends
    the visit, as going into a dungeon from outside does (_write_visits_end)."""
    rooms = data()["rooms"]
    pair = next(((door, guest) for door, guest in moved_doors(builder.boss_rooms) if rooms[guest]["map"] == game), None)
    if pair is None:
        return flow
    door, guest = (rooms[name] for name in pair)
    files = _Files(builder, out_romfs)
    warps = [i for i, node in enumerate(nodes) if node.get("action") == "EventReserveBancChange"]
    entrance = next(i for i in warps if nodes[i]["set"]["NextBanc"] == game)

    def leave(warp: int) -> int:
        """Nodes that end the visit, then go on to the node `warp`; returns where they start."""
        nonlocal flow
        start = len(nodes)
        for name in sorted({visit_flag(door["map"]), visit_flag(guest["map"])}):
            flow, step = _game_data_step(files, flow, "action", "EventTriggerSetGameDataBool",
                                         {"GameDataName": name, "Value": 0})
            nodes.append(dict(step, next=len(nodes) + 1))
        if "rewind" in guest:
            flow, rewind = _rewind_nodes(files, flow, guest, len(nodes), warp, leaving=True)
            nodes.extend(rewind)
        else:
            nodes[-1]["next"] = warp
        return start

    def redirect(old: int, new: int, count: int) -> None:
        for node in nodes[:count]:
            if node.get("next") == old and isinstance(node.get("next"), int):
                node["next"] = new
            if "cases" in node:
                node["cases"] = {value: new if target == old else target for value, target in node["cases"].items()}

    original = len(nodes)
    for warp in warps:
        if warp != entrance:
            redirect(warp, leave(warp), original)
    ask = len(nodes)
    flow, query = _game_data_step(files, flow, "query", "EventQueryIsGameDataBool",
                                  {"GameDataName": visit_flag(guest["map"])})
    nodes.append(dict(query, cases={}))
    redirect(entrance, ask, original)
    back = len(nodes)
    nodes.append(dict(nodes[entrance], set={"NextBanc": door["map"], "NextStartPos": entrances[door["map"]]}))
    nodes[ask]["cases"] = {0: leave(back), 1: entrance}  # case 0: true
    return flow


def bool_exps(mapping: dict[str, str]) -> dict[str, list[tuple]]:
    """The conditions such a room reads instead of its quest's: while it is visited from another door, the state of
    this fight (no `flag`: always true); otherwise the quest's own condition."""
    out = {}
    for room in _quest_rooms(mapping):
        visit = ("Bool", visit_flag(room["map"]))
        for cond in room["quest"]["conditions"]:
            flag = cond.get("flag")
            visited = [visit, ("Bool", fight_flag(room, flag)), ("AND",)] if flag else [visit]
            out[cond["new"]] = [*visited, visit, ("NOT",), ("Exp", cond["old"]), ("AND",), ("OR",)]
    return out


def logic_patches(mapping: dict[str, str]) -> dict[str, dict[str, str]]:
    """The room modules that read those conditions (names of the same length)."""
    return {room["quest"]["module"]: {cond["old"]: cond["new"] for cond in room["quest"]["conditions"]}
            for room in _quest_rooms(mapping)}


def passage_flags(boss: dict, door_map: str) -> list[tuple[str, int]]:
    """What the passage from `door_map` into `boss`'s room sets."""
    out = [(visit_flag(boss["map"]), 1), (visit_flag(door_map), 0)]
    out += [(wait_flag(boss), 1)] if "start" in boss else []
    if "quest" in boss:
        out += [(flag, 0) for flag in _fight_flags(boss) + boss["quest"].get("reset", [])]
    return out


def shutter_name(room: dict, kind: str) -> str:
    return f"OoTRR_BossDoor_{room['map']}_{kind}"


def arrival_rows(names) -> dict[str, dict[str, dict]]:
    """The RSDB rows of these arrival events (write_arrival)."""
    if not names:
        return {}
    return {"EventSetting": {name: {"__new": True, "__copy_from": ARRIVE_ROW, "EntryPointName": ARRIVE_ENTRY,
                                    "FlowchartFileName": f"Work/Event/EventFlow/{name}.evfc"} for name in names},
            "GameAnalyzedEventInfo": {name: {"__new": True, "__copy_from": ARRIVE_ROW} for name in names}}


def _passage_row(events: dict, analyzed: dict, name: str) -> None:
    events[name] = {"__new": True, "__copy_from": PASSAGE_TEMPLATE, "EntryPointName": PASSAGE_ENTRY,
                    "FlowchartFileName": f"Work/Event/EventFlow/{name}.evfc"}
    analyzed[name] = {"__new": True, "__copy_from": PASSAGE_TEMPLATE}


def table_rows(mapping: dict[str, str]) -> dict[str, dict[str, dict]]:
    """The RSDB rows of the passage scripts, copies of the dungeon doors' own."""
    events, analyzed = {}, {}
    for door, guest in moved_doors(mapping):
        room = data()["rooms"][door]
        if "exit" in data()["rooms"][guest] and "exit" in room:  # see _write_arrival
            rows = arrival_rows([arrival_name(guest)])
            events.update(rows["EventSetting"])
            analyzed.update(rows["GameAnalyzedEventInfo"])
        start = data()["rooms"][guest].get("start")
        if start:  # the fight's start, see _write_start
            name = start_name(data()["rooms"][guest])
            events[name] = {"__new": True, "__copy_from": start["row"], "EntryPointName": start["entry"],
                            "FlowchartFileName": f"Work/Event/EventFlow/{name}.evfc"}
            analyzed[name] = {"__new": True, "__copy_from": start["row"], "SubFlowList": None}  # it calls no script
        if "shutter" in room:  # copies of the door's opening scripts, see _write_shutter
            for kind, spec in room["shutter"]["events"].items():
                name = shutter_name(room, kind)
                events[name] = {"__new": True, "__copy_from": spec["row"],
                                "FlowchartFileName": f"Work/Event/EventFlow/{name}.evfc"}
                analyzed[name] = {"__new": True, "__copy_from": spec["row"]}
            continue
        _passage_row(events, analyzed, passage_name(guest))
    if events:
        _passage_row(events, analyzed, BACK_NAME)
    return {"EventSetting": events, "GameAnalyzedEventInfo": analyzed} if events else {}


def _shown(flag: str, when: bool) -> dict:
    return {"FlagName": flag, "IsCheckLazy": False, "IsNegation": not when}


def _mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _ry(a):
    c, s = math.cos(a), math.sin(a)
    return [[c, 0, s], [0, 1, 0], [-s, 0, c]]


def turned(rotation, yaw: float) -> list[float]:
    """An actor's (x, y, z) rotation, turned by `yaw` radians around the vertical axis."""
    (x, y, z) = rotation
    cx, sx, cz, sz = math.cos(x), math.sin(x), math.cos(z), math.sin(z)
    m = _mul(_ry(yaw), _mul([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]],
                            _mul(_ry(y), [[1, 0, 0], [0, cx, -sx], [0, sx, cx]])))
    return [math.atan2(m[2][1], m[2][2]), math.asin(max(-1, min(1, -m[2][0]))), math.atan2(m[1][0], m[0][0])]


def moved(point, source: dict, target: dict) -> list[float]:
    """`point` of the frame `source`, at the same place in the frame `target`."""
    turn = _ry(math.radians(target["yaw"] - source["yaw"]))
    off = [point[i] - source["pos"][i] for i in range(3)]
    return [target["pos"][i] + sum(turn[i][k] * off[k] for k in range(3)) for i in range(3)]


def _vector(actor_value, values) -> list:
    return [type(actor_value[0])(v) for v in values]


class _Files:
    """The mod's files over the game's: read, then written back with their size table entry."""

    def __init__(self, builder, out_romfs: Path):
        self.builder, self.out = builder, out_romfs

    def read(self, rel: str) -> bytes:
        path = self.out / rel
        return self.builder.codec.decompress(path if path.exists() else self.builder.romfs / rel)

    def write(self, rel: str, old: bytes, new: bytes) -> None:
        self.builder.restbl.resize_like(rel[:-3], len(old), len(new))
        path = self.out / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.builder.codec.compress(path.name, new))


def write(builder, mapping: dict[str, str], out_romfs: Path) -> list[str]:
    """Writes the rooms of `mapping` ({door dungeon: boss's dungeon}) into the mod; called once everything else is."""
    check(mapping)
    files = _Files(builder, out_romfs)
    rooms = data()["rooms"]
    report = []
    for door_name, guest_name in moved_doors(mapping):
        door, boss = rooms[door_name], rooms[guest_name]
        view = door["view_start"]
        _add_start_point(files, door["map"], view["name"], view["pos"], math.radians(door["frame"]["yaw"]))
        if "shutter" in door:
            _write_shutter(files, door, boss)
        else:
            _write_passage(files, passage_name(guest_name), passage_flags(boss, door["map"]), boss)
        _write_door(files, door, boss, passage_name(guest_name))
        _write_entry(files, boss)
        if "start" in boss:
            _write_start(files, boss)
        if "quest" in boss:
            _write_quest_steps(files, boss)
        report.append(f"boss room: {guest_name} behind the {door_name} door")
        if "exit" in boss and "exit" in door:
            exit_, effects = boss["exit"], door["exit"]  # where to hook in (the boss's flow), what the door's dungeon gives
            _write_exit(files, destinations(door_name, builder.entrance_scripts.get("returns", [])), guest_name, exit_,
                        effects, (builder.boss_skips or {}).get(effects["flow"], []))
            write_arrival(builder, out_romfs, arrival_name(guest_name), balloon_key(guest_name))
        else:
            report.append(f"boss room: the way out after {guest_name}'s boss is unchanged (not done yet)")
    if moved_doors(mapping):
        _write_passage(files, BACK_NAME, [])
        _write_visits_end(files, mapping)
        _write_open_warps(files)
    return report


def open_warps(rows: list) -> int:
    """Makes the boss quests' "no warp songs" escape steps (Challenge table rows) ordinary steps, and returns how many.
    A boss met behind another door moves its own dungeon's quest to such a step, which the door's exit never leaves:
    warping stayed refused everywhere (seen in game with Phantom Ganon, SageOfForest Step09). Emptying the step's own
    setting was not enough (seen in game): the step is also flagged as a minigame, so the quest's setting applied."""
    removed = 0
    for row in rows:
        for step in row.get("Steps", []):
            # "Ready" is a quest not started (Get_StoneOfForest), not an escape
            if step["Name"] != "Ready" and "/Common_DisableWarp." in step.get("ReplaceGameSafetySetting", ""):
                step["ReplaceGameSafetySetting"] = ""
                step["IsMiniGame"] = step["IsBossBattle"] = False
                removed += 1
    return removed


def _write_open_warps(files: _Files) -> None:
    path = next((files.builder.romfs / "RSDB").glob("Challenge.Product.*.rstbl.byml.zs"))
    rel = path.relative_to(files.builder.romfs).as_posix()
    raw = files.read(rel)
    root = read_byml(raw)
    if not open_warps(root):
        raise ValueError("Challenge table: no quest step forbids warping")
    files.write(rel, raw, write_byml(root, byml_version(raw)))


def _write_passage(files: _Files, name: str, values: list[tuple[str, int]], boss: dict | None = None) -> None:
    """The dungeon doors' own script under another name, setting these flags first (passage_flags: the map entered shows
    its own room, the map left shows the room behind its door again)."""
    folder = files.builder.romfs / "Event" / "EventFlow"
    raw = files.builder.codec.decompress(folder / f"{PASSAGE_TEMPLATE}.bfevfl.zs")
    setter = files.builder.codec.decompress(folder / f"{SETTER_TEMPLATE}.bfevfl.zs")
    action = ("GameDataActor", "EventTriggerSetGameDataBool")
    flow = evfl.rename_flow(raw, PASSAGE_TEMPLATE, name)
    flow = evfl.ensure_actor_member(flow, action[0], "action", action[1])
    template = (setter, evfl.find_action(setter, *action))
    steps = [{"actor": action[0], "action": action[1], "template": template,
              "set": {"GameDataName": flag, "Value": value}} for flag, value in values]
    for i, step in enumerate(steps):
        step["next"] = i + 1 if i + 1 < len(steps) else "old"
    if boss and "rewind" in boss:
        steps[-1]["next"] = len(steps)
        flow, rewind = _rewind_nodes(files, flow, boss, len(steps), "old", leaving=False)
        steps += rewind
    if steps:
        flow, _ = evfl.insert_flow(flow, PASSAGE_ENTRY, steps)
    restbl = files.builder.restbl
    restbl.set(f"Event/EventFlow/{name}.bfevfl",
               restbl.get(f"Event/EventFlow/{PASSAGE_TEMPLATE}.bfevfl") + max(0, len(flow) - len(raw)))
    path = files.out / f"Event/EventFlow/{name}.bfevfl.zs"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(files.builder.codec.compress(path.name, flow))


def _write_visits_end(files: _Files, mapping: dict[str, str]) -> None:
    """Going into a dungeon from outside: no boss room is visited any more. Without it, a visit left by a song or a
    reset made the boss door of that dungeon lead back to the guest's fight."""
    folder = files.builder.romfs / "Event" / "EventFlow"
    setter = files.builder.codec.decompress(folder / f"{SETTER_TEMPLATE}.bfevfl.zs")
    action = ("GameDataActor", "EventTriggerSetGameDataBool")
    template = (setter, evfl.find_action(setter, *action))
    rooms = data()["rooms"]
    visits = sorted({visit_flag(rooms[name]["map"]) for pair in moved_doors(mapping) for name in pair})
    rewound = _rewound_rooms(mapping)
    for name, entries in GO_ENTRIES.items():
        rel = f"Event/EventFlow/{name}.bfevfl.zs"
        old = files.read(rel)
        flow = evfl.ensure_actor_member(old, action[0], "action", action[1])
        for entry in entries:
            steps = [{"actor": action[0], "action": action[1], "template": template,
                      "set": {"GameDataName": flag, "Value": 0}, "next": i + 1 if i + 1 < len(visits) else "old"}
                     for i, flag in enumerate(visits)]
            flow, _ = evfl.insert_flow(flow, entry, steps)
            for room in rewound:
                flow, rewind = _rewind_nodes(files, flow, room, 0, "old", leaving=True)
                flow, _ = evfl.insert_flow(flow, entry, rewind)
        files.write(rel, old, flow)


def _write_shutter(files: _Files, door: dict, boss: dict) -> None:
    """The boss door's opening scripts, copied for this door only, with the passage after the door has opened."""
    folder = files.builder.romfs / "Event" / "EventFlow"
    load = lambda n: files.builder.codec.decompress(folder / f"{n}.bfevfl.zs")
    setter, leaver = load(SETTER_TEMPLATE), load(LEAVE_TEMPLATE[0])
    set_bool = ("GameDataActor", "EventTriggerSetGameDataBool")
    change = ("GameSystemActor", "EventReserveBancChange")
    for kind, spec in door["shutter"]["events"].items():
        name = shutter_name(door, kind)
        raw = load(spec["flow"])
        flow = evfl.rename_flow(raw, spec["flow"], name)
        for actor, action in (set_bool, change):
            flow = evfl.ensure_actor_member(flow, actor, "action", action)
        fc = evfl._flowchart_full(flow)
        steps, event = [], evfl.entry_event(flow, spec["entry"])
        while event != 0xFFFF and "at" not in spec:  # the door's own steps: subflow calls one after the other
            at = fc["events"] + event * evfl.EVENT_SIZE
            if flow[at + 8] not in (evfl.EV_ACTION, evfl.EV_SUBFLOW):
                raise ValueError(f"{spec['flow']}:{spec['entry']}: not a plain sequence")
            steps.append({"copy_event": event})
            event = int.from_bytes(flow[at + 0x0A:at + 0x0C], "little")
        steps += [{"actor": set_bool[0], "action": set_bool[1],
                   "template": (setter, evfl.find_action(setter, *set_bool)),
                   "set": {"GameDataName": flag, "Value": value}}
                  for flag, value in passage_flags(boss, door["map"])]
        for i, step in enumerate(steps):
            step["next"] = i + 1
        if "rewind" in boss:
            flow, rewind = _rewind_nodes(files, flow, boss, len(steps), len(steps) + 3, leaving=False)
            steps += rewind
        steps.append({"actor": change[0], "action": change[1], "template": (leaver, evfl.event_params(leaver, LEAVE_TEMPLATE[1])),
                      "set": {"NextBanc": boss["map"], "NextStartPos": boss["entry"]["name"],
                             "BootEventName": ""}, "next": None})
        if "at" in spec:  # a door whose script is not a plain sequence: the passage goes in front of its step `at`
            flow, _ = evfl.insert_flow(flow, None, steps, before=spec["at"])
        else:
            flow, _ = evfl.insert_flow(flow, spec["entry"], steps)
        files.builder.restbl.set(f"Event/EventFlow/{name}.bfevfl",
                                 files.builder.restbl.get(f"Event/EventFlow/{spec['flow']}.bfevfl")
                                 + max(0, len(flow) - len(raw)))
        path = files.out / f"Event/EventFlow/{name}.bfevfl.zs"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(files.builder.codec.compress(path.name, flow))


def _actors(files: _Files, map_name: str, part: str) -> tuple[str, bytes, Any]:
    rel = f"Banc/{map_name}/{map_name}_{part}.bcett.byml.zs"
    raw = files.read(rel)
    return rel, raw, read_byml(raw)


def _key(actor) -> tuple:
    return actor["Gyaml"], tuple(round(float(v), 1) for v in actor.get("Translate", [0, 0, 0]))


def _behind(room: dict, actor) -> bool:
    """Whether a model stands behind the boss door. The standalone stages also hold the rooms before the door (Jabu-Jabu,
    Fire and Spirit Temples). `front`: models of the boss room itself whose origin is before the door. `beside`
    ([x, y, z, radius]): another room that reaches past the door's plane, whose models stay as they are."""
    x, y, z = (float(v) for v in actor.get("Translate", [0, 0, 0]))
    if any(math.dist((x, y, z), spot[:3]) <= spot[3] for spot in room.get("beside", ())):
        return False
    frame, yaw = room["frame"]["pos"], math.radians(room["frame"]["yaw"])
    ahead = (x - frame[0]) * math.sin(yaw) + (z - frame[2]) * math.cos(yaw)
    return ahead >= -0.5 or actor["Gyaml"] in room.get("front", ())


def _arena(files: _Files, room: dict) -> list:
    """The models of a room, from its standalone stage."""
    models = []
    for part in ("Static", "Dynamic"):
        root = read_byml(files.read(f"Banc/{room['arena']}_{part}.bcett.byml.zs"))
        models += [a for a in root["Actors"]
                   if a["Gyaml"].startswith("Land_") and a["Gyaml"] not in room["not_copied"] and _behind(room, a)]
    return models


def _own_models(models: list):
    """Which actors of the dungeon map are the room itself: a stage model at its place, or one of the stage's kinds
    inside the stage's box (the stages are not exact copies)."""
    places = {_key(a) for a in models}
    kinds = {a["Gyaml"] for a in models}
    low, high = ([f(float(a["Translate"][i]) for a in models) for i in range(3)] for f in (min, max))

    def own(actor) -> bool:
        if _key(actor) in places:
            return True
        return actor["Gyaml"] in kinds and all(
            low[i] - 1 <= float(actor.get("Translate", [0, 0, 0])[i]) <= high[i] + 1 for i in range(3))

    return own


def _write_door(files: _Files, door: dict, boss: dict, passage: str) -> None:
    """Behind the door of `door`: the models of `boss`'s room, and the passage into its map."""
    own = _own_models(_arena(files, door))
    models = _arena(files, boss)
    flag = visit_flag(door["map"])
    template = data()["template"]
    source = _actors(files, template["map"], "Static")[2]
    # the template is read first: the door's map may be the template's
    for part in ("Static", "Dynamic"):
        rel, raw, root = _actors(files, door["map"], part)
        for actor in root["Actors"]:
            if actor["Gyaml"].startswith("Land_") and actor["Gyaml"] not in door["not_copied"] \
                    and _behind(door, actor) and own(actor):
                if "Presence" in actor:
                    raise ValueError(f"{door['map']}: {actor['Gyaml']} already has a presence condition")
                actor["Presence"] = _shown(flag, True)
        if part == "Static":
            _add_view_start(root, door)
            _add_models(root, models, boss["frame"], door["frame"], flag)
            if "shutter" in door:
                _add_way_back(root, source, template["actor"], door, flag)
            if "shutter" not in door:
                _add_trigger(root, source, template["actor"], door["frame"], door["trigger_at"], boss, passage)
        if "shutter" in door:  # the door may be in either part of the map
            shutter = door["shutter"]
            for actor in root["Actors"]:
                if actor["Hash"] == shutter["actor"]:
                    for kind, spec in shutter["events"].items():
                        for field in spec["fields"]:
                            if actor["Dynamic"][field] != spec["row"]:
                                raise ValueError(f"{door['map']}: unexpected {field} on the boss door")
                            actor["Dynamic"][field] = shutter_name(door, kind)
        files.write(rel, raw, write_byml(root, byml_version(raw)))


def _write_start(files: _Files, boss: dict) -> None:
    """The start of a fight that only the boss door's script starts, when `boss`'s room is entered from another door:
    an area in front of the way in asks for a copy of that script's own steps. Booted by the map change instead, the
    same steps never ran and the screen stayed black (seen in game). The event calls no other script."""
    spec, name, flag = boss["start"], start_name(boss), wait_flag(boss)
    folder = files.builder.romfs / "Event" / "EventFlow"
    load = lambda n: files.builder.codec.decompress(folder / f"{n}.bfevfl.zs")
    raw = load(spec["flow"])
    flow = evfl.rename_flow(raw, spec["flow"], name)
    ask, set_bool = ("GameDataActor", "EventQueryIsGameDataBool"), ("GameDataActor", "EventTriggerSetGameDataBool")
    present, fade_in = ("GameSystemActor", "EventWaitForActorPresence"), ("UISystemActor", "EventEventFadeIn")
    flow = evfl.ensure_actor_member(flow, ask[0], "query", ask[1])
    for actor, action in (set_bool, present, fade_in):
        flow = evfl.ensure_actor_member(flow, actor, "action", action)
    setter = load(SETTER_TEMPLATE)
    template = lambda ref: (other := load(ref["flow"]), evfl.event_params(other, ref["event"]))
    nodes = [{"actor": ask[0], "query": ask[1], "template": template(spec["ask"]), "set": {"GameDataName": flag},
              "cases": {0: 1, 1: None}},  # 0: the flag is true
             {"copy_event": spec["steps"][0]},
             {"actor": present[0], "action": present[1], "template": template(spec["wait"]),
              "set": {"ActorName": spec["wait"]["actor"], "InstanceName": ""}}]
    clear = {"actor": set_bool[0], "action": set_bool[1], "template": (setter, evfl.find_action(setter, *set_bool)),
             "set": {"GameDataName": flag, "Value": 0}}
    short = getattr(files.builder, "short_scenes", False)
    if short:  # no scene, as the game's dream-world rematch, and the boss music the scene would start
        del nodes[1]  # nothing to watch: Link is not held (no participation)
        for step in spec["short"]:
            origin = load(step["flow"])
            match = re.match(r"\d+: (\w+)\.(\w+)", event_line(origin, step["event"])[0])
            flow = evfl.ensure_actor_member(flow, match[1], "action", match[2])
            nodes.append({"actor": match[1], "action": match[2], "set": step.get("set", {}),
                          "template": (origin, evfl.event_params(origin, step["event"]))})
        nodes.append(clear)
    else:
        nodes += [{"copy_event": event} for event in spec["steps"][1:]]
    for i, node in enumerate(nodes[1:], 1):
        node["next"] = i + 1 if i + 1 < len(nodes) else (None if short else {"event": spec["then"]})
    # the end asks whether the scene was skipped, and then calls another script: both ways end as an unskipped scene.
    # The flag goes last: the area that started the event is only there while it is true
    end = spec["end"]
    last = [{"actor": fade_in[0], "action": fade_in[1], "template": template(end["fade_in"]), "next": 1},
            {"copy_event": end["then"], "next": 2},
            dict(clear, next=None)]
    flow, count = evfl.insert_flow(flow, None, last, before=end["before"])
    if not count:
        raise ValueError(f"{spec['flow']}: nothing leads to step {end['before']}")
    flow, _ = evfl.insert_flow(flow, spec["entry"], nodes)
    files.builder.restbl.set(f"Event/EventFlow/{name}.bfevfl",
                             files.builder.restbl.get(f"Event/EventFlow/{spec['flow']}.bfevfl")
                             + max(0, len(flow) - len(raw)))
    path = files.out / f"Event/EventFlow/{name}.bfevfl.zs"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(files.builder.codec.compress(path.name, flow))

    template_actor = data()["template"]
    source = _actors(files, template_actor["map"], "Static")[2]
    rel, old, root = _actors(files, boss["map"], "Static")
    _add_trigger(root, source, template_actor["actor"], boss["frame"], spec["at"], boss, name, START_HASH,
                 shown=_shown(flag, True), depth=spec["depth"], width=spec["width"])
    files.write(rel, old, write_byml(root, byml_version(old)))


def _write_quest_steps(files: _Files, boss: dict) -> None:
    """In front of the quest steps the boss's own scripts run: during a visit only the room's flag is set, the quest of
    the boss's dungeon does not move."""
    quest = boss["quest"]
    folder = files.builder.romfs / "Event" / "EventFlow"
    load = lambda n: files.builder.codec.decompress(folder / f"{n}.bfevfl.zs")
    ask, set_bool = ("GameDataActor", "EventQueryIsGameDataBool"), ("GameDataActor", "EventTriggerSetGameDataBool")
    asker, setter = load(quest["ask"]["flow"]), load(SETTER_TEMPLATE)
    rel = f"Event/EventFlow/{quest['flow']}.bfevfl.zs"
    old = files.read(rel)
    flow = evfl.ensure_actor_member(old, ask[0], "query", ask[1])
    flow = evfl.ensure_actor_member(flow, set_bool[0], "action", set_bool[1])
    for spec in quest["steps"]:
        if f"'{spec['step']}'" not in event_line(flow, spec["before"])[0]:
            raise ValueError(f"{quest['flow']}: step {spec['before']} is not {spec['step']}")
        nodes = [{"actor": ask[0], "query": ask[1], "template": (asker, evfl.event_params(asker, quest["ask"]["event"])),
                  "set": {"GameDataName": visit_flag(boss["map"])}, "cases": {0: 1, 1: "old"}},  # 0: visited
                 {"actor": set_bool[0], "action": set_bool[1],
                  "template": (setter, evfl.find_action(setter, *set_bool)),
                  "set": {"GameDataName": fight_flag(boss, spec["flag"]), "Value": 1}, "next": {"event": spec["then"]}}]
        first = evfl._flowchart_full(flow)["n_events"]
        flow, _ = evfl.insert_flow(flow, None, nodes, before=spec["before"])
        if not evfl.leads_to(flow, first):
            raise ValueError(f"{quest['flow']}: nothing leads to step {spec['before']}")
    files.write(rel, old, flow)


def _ahead(frame: dict, distance: float, up: float = 0.0) -> list[float]:
    yaw = math.radians(frame["yaw"])
    x, y, z = frame["pos"]
    return [x + distance * math.sin(yaw), y + up, z + distance * math.cos(yaw)]


def _add_start_point(files: _Files, map_name: str, name: str, position, yaw: float) -> None:
    """The game reads start points from this list, not from the map actors."""
    raw = files.read(START_POS)
    table = read_byml(raw)
    points = table[map_name]
    point = copy.deepcopy(points[next(iter(points))])
    point["Trans"] = _vector(point["Trans"], position)
    point["Rot"] = _vector(point["Rot"], (0, yaw, 0))
    points[name] = point
    files.write(START_POS, raw, write_byml(table, byml_version(raw)))


def _write_entry(files: _Files, boss: dict) -> None:
    entry = boss["entry"]
    if "ahead" not in entry:
        if entry["name"] not in read_byml(files.read(START_POS))[boss["map"]]:
            raise KeyError(f"start point {entry['name']} is missing from {boss['map']}")
        return
    position, yaw = _ahead(boss["frame"], entry["ahead"]), math.radians(boss["frame"]["yaw"])
    _add_start_point(files, boss["map"], entry["name"], position, yaw)
    rel, raw, root = _actors(files, boss["map"], "Static")
    _add_start_actor(root, ENTRY_HASH, entry["name"], position, yaw)
    files.write(rel, raw, write_byml(root, byml_version(raw)))


def _add_actor(root, source, new_hash: int, position, rotation) -> Any:
    if any(a["Hash"] == new_hash for a in root["Actors"]):
        raise ValueError(f"actor hash {new_hash} already used")
    new = copy.deepcopy(source)
    new.update(Hash=U64(new_hash), SRTHash=U32(new_hash & 0xFFFFFFFF))
    new["Translate"] = _vector(source["Translate"], position)
    new["Rotate"] = _vector(source["Translate"], rotation)
    if "Phive" in new:
        new["Phive"] = {"Placement": {"ID": U64(new_hash)}}
    root["Actors"].append(new)
    return new


def _add_start_actor(root, new_hash: int, name: str, position, yaw: float) -> None:
    source = next((a for a in root["Actors"] if a["Gyaml"] == "StartPos"), None)
    if source is None:  # this map part has none: the list in StartPos.byml is what the game reads
        return
    start = _add_actor(root, source, new_hash, position, (0, yaw, 0))
    start["Name"] = name
    start.pop("Links", None)


def _add_view_start(root, door: dict) -> None:
    """A test start point in front of the door (--test-start), also listed in StartPos.byml."""
    view = door["view_start"]
    _add_start_actor(root, VIEW_HASH, view["name"], view["pos"], math.radians(door["frame"]["yaw"]))


def _add_models(root, models: list, source: dict, target: dict, flag: str) -> None:
    yaw = math.radians(target["yaw"] - source["yaw"])
    for i, model in enumerate(models):
        new = _add_actor(root, model, MODEL_HASH + i, moved(model["Translate"], source, target),
                         turned(model.get("Rotate", [0, 0, 0]), yaw))
        new.pop("Links", None)
        new["Presence"] = _shown(flag, False)


def _add_way_back(root, source, exit_hash: int, door: dict, flag: str) -> None:
    """While this map's arena is visited from another door, its boss door leads nowhere: the game lets it be opened
    from inside (and an added wall does not stop Link, seen in game), so a passage just outside loads this room
    again, at its way in."""
    frame = door["frame"]
    outward = {"pos": frame["pos"], "yaw": frame["yaw"] + 180}
    _add_trigger(root, source, exit_hash, outward, BACK_AT, door, BACK_NAME, BACK_HASH,
                 shown=_shown(flag, True), depth=BACK_DEPTH)


def _add_trigger(root, source, exit_hash: int, frame: dict, at: float, boss: dict, passage: str,
                 base: int = TRIGGER_HASH, shown: dict | None = None, depth: float | None = None,
                 width: float | None = None) -> None:
    """A copy of a dungeon exit (actor, area, the two points it walks Link between, their logic module) at the arena's
    way in, towards the boss's map."""
    actors = {a["Hash"]: a for a in source["Actors"]}
    exit_actor = actors[exit_hash]
    group = next(g for g in source["AiGroups"] if any(r.get("Reference") == exit_hash for r in g["References"]))
    area = next(actors[r["Reference"]] for r in group["References"] if actors[r["Reference"]]["Gyaml"] == "Area")
    ahead, behind = (actors[l["Dst"]] for l in exit_actor["Links"])
    rotation = (0, math.radians(frame["yaw"]), 0)
    actor = _add_actor(root, exit_actor, base, _ahead(frame, at, 13.0), rotation)
    zone = _add_actor(root, area, base + 1, _ahead(frame, at, -1.0), rotation)
    if depth is not None or width is not None:
        x, y, z = map(float, area["Scale"])
        zone["Scale"] = _vector(area["Scale"], (x if width is None else width, y, z if depth is None else depth))
    walk = [_add_actor(root, ahead, base + 2, _ahead(frame, at + 3.0), rotation),
            _add_actor(root, behind, base + 3, _ahead(frame, at - 5.5, -1.0), rotation)]
    if shown is not None:
        for part in (actor, zone, *walk):
            part["Presence"] = dict(shown)
    actor["Name"] = "OoTRR_BossRoom"
    actor["Dynamic"] = {"FirstEventName": passage,
                        "NextBancParamNameAdult": boss["map"], "NextBancParamNameChild": boss["map"],
                        "NextStartPosName": boss["entry"]["name"]}
    for link, target in zip(actor["Links"], (base + 2, base + 3)):
        link["Src"], link["Dst"] = U64(base), U64(target)
    logic = copy.deepcopy(group)
    logic["Hash"] = U64(base + 4)
    for ref in logic["References"]:
        ref["Reference"] = U64(base if ref["Reference"] == exit_hash else base + 1)
    root.setdefault("AiGroups", []).append(logic)
    for key in ("SimultaneousGroups", "FarDeleteGroups"):
        root.setdefault(key, []).append([U64(base), U64(base + 1)])


def destinations(door_name: str, returns: list[dict]) -> dict[str, tuple[str, str]]:
    """{age: (map, start point)} where Link goes after a boss met behind the `door_name` door: where finishing that
    dungeon takes him. A dungeon moved by the entrance shuffle (`returns`, entrances.script_changes) ends outside the
    entrance used, on the map of Link's age."""
    for warp in returns:
        if warp["dungeon"] == door_name:
            return {age: tuple(warp[age][:2]) for age in ("child", "adult")}
    after = data()["rooms"][door_name]["after_boss"]
    return {age: tuple(after[age]) for age in ("child", "adult")}


def befores(exit_: dict) -> list[int]:
    """The departure steps of a boss's flow that its exit goes in front of (one, or one per path)."""
    before = exit_["before"]
    return before if isinstance(before, list) else [before]


def balloon_key(guest: str) -> str:
    return f"boss:{guest}"


def balloons(builder, mapping: dict[str, str]) -> dict[str, tuple[str, ...]]:
    """{balloon key: (reward,)} of the bosses of `mapping` whose scenes are replaced."""
    out = {}
    for door, guest in moved_doors(mapping):
        rooms = data()["rooms"]
        if "exit" in rooms.get(guest, {}) and "exit" in rooms.get(door, {}):  # the door's dungeon gives its own reward
            out[balloon_key(guest)] = (builder.boss_rewards[rooms[door]["exit"]["reward"]],)
    return out


def _write_exit(files: _Files, ends: dict[str, tuple[str, str]], guest: str, exit_: dict, effects: dict,
                skipped: list[str]) -> None:
    """Replaces the boss's scenes by what finishing the DOOR's dungeon does (`effects`, the exit data of the door's
    own boss: reward given directly with Navi naming it, quest steps, flags), then the way to the door dungeon's end
    (`ends`, see destinations). `exit_` only says where this boss's flow is hooked (`before`, `leave`)."""
    builder = files.builder
    rel = f"Event/EventFlow/{exit_['flow']}.bfevfl.zs"
    flow = files.read(rel)
    old = flow
    folder = builder.romfs / "Event" / "EventFlow"
    load = lambda n: builder.codec.decompress(folder / f"{n}.bfevfl.zs")
    setter, pouch = load(SETTER_TEMPLATE), load(builder.POUCH_TEMPLATE)
    set_bool = ("GameDataActor", "EventTriggerSetGameDataBool")
    flow = evfl.ensure_actor_member(flow, set_bool[0], "action", set_bool[1])
    flow = evfl.ensure_actor_member(flow, builder.POUCH_ACTION[0], "action", builder.POUCH_ACTION[1])
    src = load(effects["flow"])  # the door dungeon's own boss flow, where the effects are read

    def copied(event: int, query: bool = False, of: bytes | None = None) -> dict:
        """A step of this boss's flow (`of` None) or of the door dungeon's (`of` = src), as a node to insert."""
        nonlocal flow
        other = of is not None
        line = event_line(src if other else flow, event)[0]
        match = re.match(r"\d+: (?:\D*? )?(\w+)\.(\w+)", line)
        call = re.match(r"\d+: SOUS-SÉQUENCE (\w+):(\w+)", line)
        if call and not query:  # a call of another script's sequence: its steps are copied instead
            return {"call": (call[1], call[2])}
        if not match:
            raise ValueError(f"{effects['flow'] if other else exit_['flow']}: event {event} is not an action or a question")
        if other:  # another flow's step: its actor must be known here, its parameters come with it
            flow = evfl.ensure_actor_member(flow, match[1], "query" if query else "action", match[2])
            node = {"actor": match[1], "template": (src, evfl.event_params(src, event))}
            node["query" if query else "action"] = match[2]
            return node
        if query:  # a question is built anew from its parameters (copying its step only works for actions)
            return {"actor": match[1], "query": match[2], "template": (flow, evfl.event_params(flow, event))}
        return {"actor": match[1], "action": match[2], "copy_event": event}

    def inlined(name: str, entry: str, at: int) -> list[dict]:
        """The steps of the sequence `name`:`entry` as nodes from index `at`, going on at the node after them. The
        sequence cannot be called from the exit: unlisted, the call never came back; listed in the entry point, the
        event did not start at all (both seen in game)."""
        other = load(name)
        order: list[int] = []
        todo = [evfl.entry_event(other, entry)]
        while todo:
            event = todo.pop(0)
            if event != evfl.NO_EVENT and event not in order:
                order.append(event)
                todo += event_line(other, event)[1]
        end = at + len(order)

        def node_of(event: int) -> int:
            return end if event == evfl.NO_EVENT else at + order.index(event)

        nonlocal flow
        out = []
        for event in order:
            line, after = event_line(other, event)
            match = re.match(r"\d+: (SI )?(\w+)\.(\w+)", line)
            if not match:
                raise ValueError(f"{name}:{entry}: step {event} is not an action or a question")
            _, question, actor, what = (match[0], *match.groups())
            node = {"actor": actor, "template": (other, evfl.event_params(other, event))}
            flow = evfl.ensure_actor_member(flow, actor, "query" if question else "action", what)
            if question:
                offset = event_line(other, event)[0].rsplit("cas=", 1)[1]
                cases = dict(ast.literal_eval(offset))
                node.update(query=what, cases={v: node_of(cases.get(v, evfl.NO_EVENT)) for v in (0, 1)})
            else:
                node.update(action=what, next=node_of(after[0]))
            out.append(node)
        return out

    reward = builder.boss_rewards[effects["reward"]]
    steps = [{"actor": builder.POUCH_ACTION[0], "action": builder.POUCH_ACTION[1],
              "template": (pouch, evfl.find_action(pouch, *builder.POUCH_ACTION)), "set": {"Actor": reward}}]
    steps += [{"actor": set_bool[0], "action": set_bool[1], "template": (setter, evfl.find_action(setter, *set_bool)),
               "set": {"GameDataName": name, "Value": 1}}
              for name in [f"HavePlayedEvent.{n}" for n in effects["seen"]] + effects.get("flags", [])]
    # a quest step the builder already skips in this flow (it would take a later step back) stays skipped
    steps += [copied(e, of=src) for e in effects["steps"]
              if not any(f"'{name}'" in event_line(src, e)[0] for name in skipped)]
    step_of_age = evfl.event_params(flow, builder.AGE_STEP)

    def ending(at: int, boot: str) -> list[dict]:
        """The map change from node `at`, after a question on Link's age when the two ages end on different maps."""
        def change(age: str) -> dict:
            map_name, point = ends[age]
            return dict(copied(exit_["leave"]), next=None,
                        set={"NextBanc": map_name, "NextStartPos": point, "BootEventName": boot})

        if ends["child"] == ends["adult"]:
            return [change("child")]
        ask = {"actor": "Player_Event", "query": "EventQueryPlayerIsChild", "template": (flow, step_of_age),
               "cases": {0: at + 1, 1: at + 2}}
        return [ask, change("child"), change("adult")]

    # node 0: already completed (the boss fought again)? then only leave
    nodes: list[dict] = [dict(copied(effects["completed"], query=True, of=src))]
    for step in steps:
        if "call" in step:
            nodes += inlined(*step["call"], len(nodes))
        else:
            nodes.append(dict(step, next=len(nodes) + 1))
    for extra in effects.get("only_unless", []):  # a step the game runs only while its question is false
        at = len(nodes)
        nodes += [dict(copied(extra["unless"], query=True, of=src), cases={0: at + 2, 1: at + 1}),
                  dict(copied(extra["do"], of=src), next=at + 2)]
    def visit_over(at: int) -> dict:  # this map shows the room behind its own door again, without the wall
        return {"actor": set_bool[0], "action": set_bool[1], "next": at + 1,
                "template": (setter, evfl.find_action(setter, *set_bool)),
                "set": {"GameDataName": visit_flag(data()["rooms"][guest]["map"]), "Value": 0}}

    def quest_back() -> None:
        nonlocal flow
        room = data()["rooms"][guest]
        if "rewind" in room:
            flow, back = _rewind_nodes(files, flow, room, len(nodes), len(nodes) + 3, leaving=True)
            nodes.extend(back)

    nodes.append(visit_over(len(nodes)))
    quest_back()
    sages = effects.get("all_sages")
    if sages:  # the Temple of Time's count of sages, as the arrival scene moves it
        at = len(nodes)
        end = at + 5
        nodes += [dict(copied(sages["unless"], query=True, of=src), cases={0: end, 1: at + 1}),
                  dict(copied(sages["only_if"], query=True, of=src), cases={0: at + 2, 1: end}),
                  dict(copied(sages["split"], query=True, of=src), cases={0: at + 3, 1: at + 4}),
                  dict(copied(sages["yes"], of=src), next=end),
                  dict(copied(sages["no"], of=src), next=end)]
    end = len(nodes)
    nodes += ending(end, arrival_name(guest))  # Navi names the reward there
    plain = len(nodes)
    nodes.append(visit_over(plain))
    quest_back()
    nodes += ending(len(nodes), "")
    nodes[0]["cases"] = {0: plain, 1: 1}
    first = evfl._flowchart_full(flow)["n_events"]
    before, *others = befores(exit_)
    flow, _ = evfl.insert_flow(flow, None, nodes, before=before)
    for other in others:
        flow, count = evfl.redirect_event(flow, other, first)
        if not count:  # only a warp choice leads there (redirect_event does not see it): the same steps go in front
            flow, _ = evfl.insert_flow(flow, None, copy.deepcopy(nodes), before=other)
    if not evfl.leads_to(flow, first):  # the game would play the vanilla ending
        raise ValueError(f"{exit_['flow']}: nothing leads to step {before}")
    files.write(rel, old, flow)


def write_arrival(builder, out_romfs: Path, name: str, key: str) -> None:
    """The arrival event `name`: Link takes part, the screen comes back, a wait, then Navi's balloon `key` naming the
    reward."""
    raw = builder.codec.decompress(builder.romfs / "Event" / "EventFlow" / f"{ARRIVE_FLOW}.bfevfl.zs")
    flow = evfl.rename_flow(raw, ARRIVE_FLOW, name)
    flow, navi = builder._fast_navi_node(flow, key)

    def copied(step: str) -> dict:
        event = ARRIVE_STEPS[step]
        match = re.match(r"\d+: (\w+)\.(\w+)", event_line(flow, event)[0])
        return {"actor": match[1], "action": match[2], "copy_event": event}

    nodes = [copied("participate"), copied("fade"), dict(copied("wait"), set={"Frames": ARRIVE_FRAMES}), navi,
             copied("camera")]
    for i, node in enumerate(nodes):
        node["next"] = i + 1 if i + 1 < len(nodes) else None
    flow, _ = evfl.insert_flow(flow, ARRIVE_ENTRY, nodes)
    builder.restbl.set(f"Event/EventFlow/{name}.bfevfl",
                       builder.restbl.get(f"Event/EventFlow/{ARRIVE_FLOW}.bfevfl") + max(0, len(flow) - len(raw)))
    path = out_romfs / f"Event/EventFlow/{name}.bfevfl.zs"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(builder.codec.compress(path.name, flow))
