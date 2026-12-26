"""Adding nodes to actor AI modules (AINB) with the `ainb` library (fast Bunny Hood, Ice Arrows as Blue Fire), and
to logic modules (Logic/*.ainb: `set_flag_in_room`).

Validated in game (Longshot, 2026-11-14) for `Player.action.walk.module` (fast Bunny Hood). What matters:
- every edited file INSIDE a pack has its own RESTBL entry (the game's margin is only ~0x190 bytes over the file
  size): a bigger .ainb without a bigger entry overwrites memory (black screen, hood no longer equipped). See
  `inner_size_entry`.
- a file shared by several packs (the walk module is in Player_Child, Player_Adult and Player_Base) is edited in
  each of them.
- node templates are deep copies of nodes of other game files (any pack), changed in place; the GUID is new.
- an `Element_BoolSelector` with `CalculateTiming` 1 re-evaluates its input every frame.
- the AI of an armor actor (Armor_Child_Mask_Bunny) only runs for a moment when it is created: it cannot report a
  state every frame. The worn state is read on Link's side instead (GameData).
"""

from __future__ import annotations

import copy
import uuid
from pathlib import Path

from .formats.sarc import read_sarc

IMMEDIATE = 0x800000  # parameter flag: constant value (no source node)
INNER_MARGIN = 0x2000  # RESTBL margin over the size of an edited file inside a pack


def inner_size_entry(restbl, inner: str, new_size: int) -> None:
    restbl.set(inner, max(restbl.get(inner), new_size + INNER_MARGIN))


# logic module nodes copied by set_flag_in_room: {key: (module, node)}
LOGIC_SOURCES = {
    "bool_exp": ("DeathMountainTrail_Adult_Prefab_a3cd", 1, "HoldGameDataGetBoolExpSimple"),
    # sets DungeonInfo.WaterTemple.IsGetCompass: the same GameData struct as the boss keys
    "set_true": ("WaterTemple_Level_Room_03_Prefab_d37d", 14, "TriggerGameDataSetBoolTrue"),
}


def set_flag_in_room(raw: bytes, romfs: Path, bool_exp: str, flag: str) -> bytes:
    """Logic module of a dungeon room: the Bool `flag` becomes true when Link is in the room AND `bool_exp` is true.

    The module must hold a HoldDungeonRoomQueryIsInCurrentRoom node and an OperateAND that reads it (copied). New
    nodes: expression, AND(in room, expression), TriggerGameDataSetBoolTrue driven by the AND (its output True), so
    the trigger sees the AND become true when Link enters the room, as the module's own room clear does. A node
    with several sources has one plug, to the first of its queries (every OperateAND of the game's modules)."""
    import ainb

    script = ainb.AINB.from_binary(raw)
    room = next(n for n in script.nodes if n.name == "HoldDungeonRoomQueryIsInCurrentRoom")
    gate = next(n for n in script.nodes if n.name == "OperateAND" and room.index in n.queries and len(n.queries) == 2)

    def add(source):
        n = copy.deepcopy(source)
        n.index = len(script.nodes)
        n.guid = str(uuid.UUID(int=(0x4F6F5452 << 96) | (0x4000 << 48) | (0x8000 << 32) | (0x2000 + n.index)))
        script.nodes.append(n)
        return n

    def template(key):
        module, index, name = LOGIC_SOURCES[key]
        data = (Path(romfs) / "Logic" / f"{module}.logic.module.ainb").read_bytes()
        n = ainb.AINB.from_binary(data).nodes[index]
        if n.name != name:
            raise ValueError(f"{module}: node {index} is {n.name}, expected {name}")
        return n

    def text(node, name, value):
        next(p for p in node.params.string_inputs if p.name == name).default_value = value

    exp = add(template("bool_exp"))
    text(exp, "GameDataNameBoolExp", bool_exp)
    both = add(gate)
    sources = next(p for p in both.params.bool_inputs if p.name == "BoolMulti").source
    (in_room, other) = sorted(sources, key=lambda s: s.src_node_index != room.index)
    if in_room.src_node_index != room.index:
        raise ValueError("room module: the AND does not read the room")
    other.src_node_index, other.src_output_index = exp.index, 0
    both.queries = [room.index, exp.index]
    plug, = both.generic_plugs
    plug.node_index = room.index
    trigger = add(template("set_true"))
    text(trigger, "GameDataNameBool", flag)
    drive = next(p for p in trigger.params.bool_inputs if p.name == "IsDrive")
    true_output = [p.name for p in both.params.bool_outputs].index("True")
    drive.source.src_node_index, drive.source.src_output_index = both.index, true_output
    trigger.queries = [both.index]
    plug, = trigger.generic_plugs
    plug.node_index = both.index
    return script.to_binary()


def open_goron_cell(raw: bytes, romfs: Path, source: str, flag: str) -> bytes:
    """Logic module of a Fire Temple cell chest: it is unlocked when `flag` (the Goron was freed) is true OR the
    temple is completed. A completed temple deletes the captive Gorons (their own module, `source`: flag OR
    SageOfFire_IsCompleted_Exp), so a Goron not freed before the boss fight never sets the flag.

    Every reader of the flag node now reads a new OR(completed, flag); both new nodes are copied from `source`."""
    import ainb

    script = ainb.AINB.from_binary(raw)
    freed = next(n for n in script.nodes if n.name == "HoldGameDataGetBoolSimple"
                 and any(p.default_value == flag for p in n.params.string_inputs))
    goron = ainb.AINB.from_binary((Path(romfs) / "Logic" / f"{source}.logic.module.ainb").read_bytes()).nodes
    templates = {n.name: n for n in goron}

    def add(name):
        n = copy.deepcopy(templates[name])
        n.index = len(script.nodes)
        n.guid = str(uuid.UUID(int=(0x4F6F5452 << 96) | (0x4000 << 48) | (0x8000 << 32) | (0x3000 + n.index)))
        script.nodes.append(n)
        return n

    done = add("HoldGameDataGetBoolExpSimple")
    exp, = (p.default_value for p in done.params.string_inputs)
    if exp != "SageOfFire_IsCompleted_Exp":
        raise ValueError(f"{source}: unexpected condition {exp}")
    either = add("OperateOR")
    true_output = [p.name for p in either.params.bool_outputs].index("True")
    readers = 0
    for node in script.nodes[:done.index]:
        inputs = [s for p in node.params.bool_inputs
                  for s in (p.source if isinstance(p.source, list) else [p.source])
                  if s.src_node_index == freed.index]
        if not inputs:
            continue
        for s in inputs:
            s.src_node_index, s.src_output_index = either.index, true_output
        node.queries = [either.index if q == freed.index else q for q in node.queries]
        for plug in node.generic_plugs:
            if plug.node_index == freed.index:
                plug.node_index = either.index
        readers += 1
    if not readers:
        raise ValueError(f"{script.filename}: nothing reads {flag}")
    sources = next(p for p in either.params.bool_inputs if p.name == "BoolMulti").source
    for s, node in zip(sources, (done, freed)):
        s.src_node_index, s.src_output_index = node.index, 0
    either.queries = [done.index, freed.index]
    plug, = either.generic_plugs
    plug.node_index = done.index
    return script.to_binary()


class Templates:
    """Nodes copied from the game's own AI files (looked up once)."""

    SOURCES = {
        "bool_selector": ("Obj_RedIce_A_02", "AI/Obj_RedIce_A_01.root.ainb", 28),
        "dummy": ("Obj_RedIce_A_02", "AI/Obj_RedIce_A_01.root.ainb", 38),
        "and": ("Obj_RedIce_A_02", "AI/Obj_RedIce_A_01.root.ainb", 21),
        "string_equal": ("Obj_RedIce_A_02", "AI/Obj_RedIce_A_01.root.ainb", "QueryStringIsEqual"),
        "get_bool_exp": ("Land_Goron_EmissionProp_Base", None, "QueryGetNonStructGameDataBoolExp"),
        "get_string64": ("Animal_Epona_Adult", None, "QueryGetNonStructGameDataString64"),
        "get_forward_speed": ("Enemy_BabyDodongo", None, "QueryPhysicsCctGetForwardSpeedMps"),
        "mul_f32": ("Obj_BlueFire_A_03", None, "QueryMathMulF32"),
        "set_forward_speed": ("Player_Child", None, "ExecutePhysicsCctSetForwardSpeedMps"),
        # blue_fire_arrows
        "simultaneous": ("Obj_RedIce_A_02", "AI/Obj_RedIce_A_01.root.ainb", 14),
        "or": ("Obj_RedIce_A_02", "AI/Obj_RedIce_A_01.root.ainb", "QueryLogicalDisjunction"),
        "get_int": ("Dm_Poe_Amy", None, "QueryGetNonStructGameDataInt"),
        "add_int": ("Land_Gerudo_HorsebackArcheryTarget_A_01", None, "OneShotAddNonStructGameDataInt"),
        "set_int": ("Dm_Sword_Master", "AI/Weapon_Sword_Master.event.root.ainb", "OneShotSetNonStructGameDataInt"),
        "blackboard_s32": ("DungeonRoomArea", None, "QueryBlackboardGetS32NoError"),
        "equal_s32": ("Animal_Cow", None, "QueryMathEqualS32"),
        "less_s32": ("Animal_Cucco", None, "QueryMathLessS32"),
        "less_f32": ("Animal_Cow", None, "QueryMathLessF32"),
        "select_s32": ("Animal_Cucco", None, "QuerySelectS32ByBool"),
        "shootable_state": ("Octorok_Bullet", None, "QueryShootableGetState"),
        "camera": ("Dm_Npc_Base", None, "QueryCameraGetGameCameraWorldPosition"),
        "actor_position": ("Obj_BlueFire_A_03", None, "QueryActorGetPosition"),
        "add_vec": ("Animal_Cow", None, "QueryMathAddVector3f"),
        "sub_vec": ("Obj_BlueFire_A_03", None, "QueryMathSubVector3f"),
        "normalize": ("Obj_BlueFire_A_03", None, "QueryMathNormalizeVector"),
        "dot": ("Animal_Horse", None, "QueryMathDotVector"),
        "distance": ("Animal_Cucco", None, "QueryMathCalcVectorDistance"),
        # navi_return: Link's AI asks for an event by name (as the game does for the NaviTips_Gauntlet events)
        "request_event": ("Player_Adult", "AI/Player.action.grabpushpull.module.ainb",
                          "OneShotEventPerformerRequestEventByEventName"),
        "map_path": ("GameSystemActor", "AI/GameSystemActor.event.root.ainb", "QueryGetCurrentNormalizedBancName"),
        "file_name": ("GameSystemActor", "AI/GameSystemActor.event.root.ainb", "QueryGetFileName"),
        "add_f32": ("Obj_RedIce_A_02", "AI/Obj_RedIce_A_01.root.ainb", "QueryMathAddF32"),
    }

    def __init__(self, romfs: Path, codec) -> None:
        self.romfs = Path(romfs)
        self.codec = codec
        self._cache: dict[str, object] = {}

    def __getitem__(self, key: str):
        if key not in self._cache:
            import ainb

            actor, inner, which = self.SOURCES[key]
            files = read_sarc(self.codec.decompress(self.romfs / "Pack" / "Actor" / f"{actor}.pack.zs"))
            found = None
            for fn, data in files.items():
                if not fn.endswith(".ainb") or (inner and fn != inner):
                    continue
                if isinstance(which, str) and which.encode() not in data:
                    continue
                nodes = ainb.AINB.from_binary(data).nodes
                if isinstance(which, int):
                    found = nodes[which]
                else:
                    found = next((n for n in nodes if n.name == which), None)  # first one, as tested in game
                if found is not None:
                    break
            if found is None:
                raise KeyError(f"AINB template {key} not found in {actor}")
            if key == "bool_selector":
                for p in found.properties.int_properties:
                    if p.name == "CalculateTiming":
                        p.default_value = 1
            self._cache[key] = found
        return self._cache[key]


def still_floor(raw: bytes, selector: int, support: int, message: int) -> bytes:
    """Falling floor AI that never starts to fall: the selector that waits for Link on the floor
    (QueryPhysicsIsSpreadSupportActive, node `support`) reads the "fall" message query (node `message`) instead.
    The messages are only sent by floors that start to fall, so it stays false: the floor stays as if untouched."""
    import ainb

    script = ainb.AINB.from_binary(raw)
    node = script.nodes[selector]
    names = (script.nodes[support].name, script.nodes[message].name)
    if (node.type != ainb.NodeType.Element_BoolSelector or node.queries != [support] or names !=
            ("QueryPhysicsIsSpreadSupportActive", "QueryInsideTheDekuFallingFloorReceiveFallMessage")):
        raise ValueError(f"{script.filename}: unexpected falling floor nodes ({names}, queries {node.queries})")
    source = node.params.bool_inputs[0].source
    plug, = node.generic_plugs
    if source.src_node_index != support or plug.node_index != support:
        raise ValueError(f"{script.filename}: unexpected input of node {selector}")
    source.src_node_index = plug.node_index = message
    node.queries = [message]
    return script.to_binary()


class Graph:
    def __init__(self, raw: bytes, templates: Templates) -> None:
        import ainb

        self.ainb = ainb
        self.s = ainb.AINB.from_binary(raw)
        self.nodes = self.s.nodes
        self.t = templates

    def to_binary(self) -> bytes:
        return self.s.to_binary()

    def root(self):
        return self.nodes[self.s.commands[0].root_node_index]

    def add(self, key: str):
        n = copy.deepcopy(self.t[key])
        n.index = len(self.nodes)
        n.guid = str(uuid.UUID(int=(0x4F6F5452 << 96) | (0x4000 << 48) | (0x8000 << 32) | (0x1000 + n.index)))
        n.queries = []
        self.nodes.append(n)
        return n

    @staticmethod
    def _link(param, node=None, value=None) -> None:
        """Feeds a parameter from a node output (index 0), or makes it a constant."""
        if node is not None:
            param.source.src_node_index, param.source.src_output_index = node.index, 0
            param.source.flags = type(param.source.flags)(0)
        else:
            param.default_value = value
            param.source.src_node_index, param.source.src_output_index = -1, 0
            param.source.flags = type(param.source.flags)(IMMEDIATE)

    def child(self, node):
        from ainb.node import ChildPlug

        plug = ChildPlug()
        plug.node_index = node.index
        plug.name = ""
        return plug

    def gamedata(self, key: str, name: str):
        q = self.add(key)
        for p in q.params.string_inputs:
            if p.name == "GameDataFullName":
                self._link(p, value=name)
        return q

    def string_equal(self, node, constant: str):
        eq = self.add("string_equal")
        a, b = sorted(eq.params.string_inputs, key=lambda p: p.name)
        self._link(a, node)
        self._link(b, value=constant)
        eq.queries = [node.index]
        return eq

    def logical_and(self, a, b):
        n = self.add("and")
        x, y = n.params.bool_inputs
        self._link(x, a)
        self._link(y, b)
        n.queries = [a.index, b.index]
        return n

    def selector(self, query, on_true, on_false):
        sel = self.add("bool_selector")
        sel.flags = type(sel.flags)(0)
        sel.queries = [query.index]
        self._link(sel.params.bool_inputs[0], query)
        for plug in sel.child_plugs:
            plug.node_index = on_true.index if plug.name == "True" else on_false.index
        return sel

    def scale_forward_speed(self, factor: float):
        """Forward speed = current forward speed x factor (follows the stick)."""
        get = self.add("get_forward_speed")
        mul = self.add("mul_f32")
        a, b = sorted(mul.params.float_inputs, key=lambda p: p.name)
        self._link(a, get)
        self._link(b, value=float(factor))
        b.source.flags = type(b.source.flags)(0)
        mul.queries = [get.index]
        out = self.add("set_forward_speed")
        self._link(out.params.float_inputs[0], mul)
        out.queries = [mul.index]
        return out


class Logic(Graph):
    """Helpers for AIs that keep running (blue_fire_arrows). Validated in game (Longshot, 2026-11-15): a selector
    added beside the original tree of such an AI is only evaluated on its first frame, so conditions are turned
    into numbers (QuerySelectS32ByBool) feeding ExecuteEveryFrame actions, or ORed into the AI's own selectors."""

    @staticmethod
    def _from(param, node, out: int = 0) -> None:
        param.source.src_node_index, param.source.src_output_index = node.index, out
        param.source.flags = type(param.source.flags)(0)

    @staticmethod
    def _const(param, value) -> None:
        param.default_value = value
        param.source.src_node_index, param.source.src_output_index = -1, 0
        param.source.flags = type(param.source.flags)(IMMEDIATE)

    @staticmethod
    def _param(node, kind: str, name: str):
        return next(p for p in getattr(node.params, f"{kind}_inputs") if p.name == name)

    def query(self, key: str, *sources):
        """New node; its OutputOnlyOnEnter property is cleared; `sources` are listed as its queries."""
        n = self.add(key)
        for p in n.properties.bool_properties:
            if p.name == "OutputOnlyOnEnter":
                p.default_value = False
        n.queries = [s.index for s in sources]
        return n

    def feed(self, node, kind: str, name: str, value, out: int = 0) -> None:
        """Input `name` from a node (its output `out`) or a constant."""
        param = self._param(node, kind, name)
        if hasattr(value, "params"):
            self._from(param, value, out)
            if value.index not in node.queries:
                node.queries.append(value.index)
        else:
            self._const(param, value)

    def group(self, *children):
        box = self.add("simultaneous")
        box.flags = type(box.flags)(0)
        box.child_plugs.clear()
        box.child_plugs.extend(self.child(c) for c in children)
        return box

    def int_data(self, key: str, name: str):
        """GameData Int node (get / add), every frame."""
        n = self.query(key)
        self._const(self._param(n, "string", "GameDataFullName"), name)
        for p in n.properties.bool_properties:
            if p.name == "ExecuteEveryFrame":
                p.default_value = True
        return n

    def add_by(self, name: str, query, if_true: int, out: int = 0):
        """Int `name` += if_true on every frame where `query` is true."""
        value = self.query("select_s32")
        self.feed(value, "bool", "Bool", query, out)
        self.feed(value, "int", "TrueValue", int(if_true))
        self.feed(value, "int", "FalseValue", 0)
        add = self.int_data("add_int", name)
        self.feed(add, "int", "Value", value)
        return add

    def compare(self, key: str, kind: str, a, b, a_out: int = 0, b_out: int = 0):
        """QueryMathLess* = (a < b): inputs (S32 / F32, S32Base / F32Base); also EqualS32."""
        n = self.query(key)
        first, base = ("S32", "S32Base") if kind == "int" else ("F32", "F32Base")
        self.feed(n, kind, first, a, a_out)
        self.feed(n, kind, base, b, b_out)
        return n

    def both(self, key: str, a, b, a_out: int = 0, b_out: int = 0):
        """QueryLogicalConjunction ("and") / QueryLogicalDisjunction ("or")."""
        n = self.query(key)
        x, y = n.params.bool_inputs
        self._from(x, a, a_out)
        self._from(y, b, b_out)
        n.queries = [a.index, b.index]
        return n

    def vec(self, key: str, a, b, a_out: int = 0, b_out: int = 0):
        """Two-vector node (add / sub / dot / distance): first two vec3f inputs, in order."""
        n = self.query(key)
        x, y = n.params.vec3f_inputs[:2]
        for param, value, out in ((x, a, a_out), (y, b, b_out)):
            if hasattr(value, "params"):
                self._from(param, value, out)
                n.queries.append(value.index)
            else:
                self._const(param, tuple(float(v) for v in value))
        return n

    def wrap_root(self, extra) -> None:
        """New root = Simultaneous[old root, extra]."""
        cmd = self.s.commands[0]
        old = self.nodes[cmd.root_node_index]
        root = self.group(old, extra)
        root.flags = type(old.flags)(int(old.flags))
        old.flags = type(old.flags)(0)
        cmd.root_node_index = root.index


AIM_MEMORY = 60   # frames of aim kept by a red ice slot (it gains 4 per aimed frame and loses 1 per frame)
ARMED_FRAMES = 10   # red ice only reacts once the timer is below `value - ARMED_FRAMES` (it is held at `value` until then)
FIRED_FRAMES = 20   # the 2 frames after the release set the timer to `value - FIRED_FRAMES`: the melt window starts at once


def ice_arrow_ai(base: bytes, templates: Templates, filename: str, timer: str, value: int, ice_type: int,
                 debug: dict | None = None) -> bytes:
    """AI for NormalArrow (it has none), built in the root file of another actor (`base`, whose own tree never runs).

    Validated in game (Longshot, 2026-11-15): the AI runs while the arrow is nocked and 2 frames after the shot
    (QueryShootableGetState > 1); the blackboard S32 ShootableArrow_ArrowType is 2 for an Ice Arrow.
    The first version only wrote the timer on those 2 frames after the shot and melted the ice about one shot in
    five: the AI frame after the release is not reliable. It now HOLDS the saved Int `timer` at `value` on every
    frame where an Ice Arrow is nocked (state 1; Set with QuerySelectS32ByBool, as roizora6) and sets it to
    `value - FIRED_FRAMES` on the frames after the release (state > 1). Red ice only melts while the timer is below
    `value - ARMED_FRAMES`: at once after the release, or ARMED_FRAMES frames later if the AI missed those frames
    (the first try waited 5 frames and the aim camera had often moved: 4 shots out of 5 missed). On the other frames
    the arrow takes 1 from the timer while it is > 0 (red ice does the same)."""
    g = Logic(base, templates)
    g.s.filename = filename
    old = g.nodes[g.s.commands[0].root_node_index]
    kind = g.query("blackboard_s32")
    for p in kind.properties.string_properties:
        if p.name == "BlackboardKey":
            p.default_value = "ShootableArrow_ArrowType"
    for p in kind.properties.int_properties:
        if p.name == "BlackboardType":
            p.default_value = 1
    never = g.compare("equal_s32", "int", 99, kind)
    state = g.query("shootable_state")
    ice = g.compare("equal_s32", "int", ice_type, kind)
    held = g.both("and", ice, g.compare("less_s32", "int", 0, state))        # 0 < state: nocked (1) or released (2)
    fired = g.both("and", ice, g.compare("less_s32", "int", 1, state))       # 1 < state: released
    # timer = value while an Ice Arrow is nocked, value - FIRED_FRAMES just after the release, else unchanged
    after = g.query("select_s32")
    g.feed(after, "bool", "Bool", fired)
    g.feed(after, "int", "TrueValue", int(value) - FIRED_FRAMES)
    g.feed(after, "int", "FalseValue", int(value))
    keep = g.query("select_s32")
    g.feed(keep, "bool", "Bool", held)
    g.feed(keep, "int", "TrueValue", after)
    g.feed(keep, "int", "FalseValue", g.int_data("get_int", timer))
    put = g.int_data("set_int", timer)
    g.feed(put, "int", "Value", keep)
    # every other frame of an arrow counts the timer down, so a shot far from any red ice (which also counts
    # it down) is forgotten once the bow is drawn again
    left = g.compare("less_s32", "int", 0, g.int_data("get_int", timer))
    drain = g.query("select_s32")
    g.feed(drain, "bool", "Bool", left)
    g.feed(drain, "int", "TrueValue", -1)
    g.feed(drain, "int", "FalseValue", 0)
    step = g.query("select_s32")
    g.feed(step, "bool", "Bool", held)
    g.feed(step, "int", "TrueValue", 0)
    g.feed(step, "int", "FalseValue", drain)
    add = g.int_data("add_int", timer)
    g.feed(add, "int", "Value", step)
    extra = []
    if debug:   # temporary counters (OOTRR_ICE_DEBUG), read back from progress.sav
        nocked = g.both("and", ice, g.compare("equal_s32", "int", 1, state))
        extra = [g.add_by(debug["nocked"], nocked, 1), g.add_by(debug["fired"], fired, 1)]
    root = g.group(g.selector(never, old, g.add("dummy")), add, put, *extra)
    root.flags = type(old.flags)(int(old.flags))
    old.flags = type(old.flags)(0)
    g.s.commands[0].root_node_index = root.index
    return g.to_binary()


def _separating_line(points: list[tuple]) -> tuple[float, float, list[float]]:
    """Direction (cx, cz) in the ground plane on which the points are the furthest apart, and the cut values between
    them in order (a point's index = how many cuts are below its coordinate)."""
    import math

    best = None
    for step in range(32):
        angle = math.pi * step / 32
        cx, cz = math.cos(angle), math.sin(angle)
        values = sorted(x * cx + z * cz for x, z in points)
        gap = min((b - a for a, b in zip(values, values[1:])), default=1.0)
        if best is None or gap > best[0] + 1e-9:
            best = (gap, cx, cz, values)
    _, cx, cz, values = best
    return cx, cz, [(a + b) / 2 for a, b in zip(values, values[1:])]


def red_ice_melt(raw: bytes, templates: Templates, timer: str, centre: tuple, radius: float,
                 dot_min: float = 0.85, max_dist: float = 15.0, armed: int | None = None,
                 slots: list[str] | None = None, points: list[tuple] | None = None,
                 debug: dict | None = None) -> bytes:
    """AI/Obj_RedIce_A_01.root.ainb: melts on the Blue Fire message OR (0 < `timer` < `armed` AND the camera aims at
    the ice). `armed` (None: no upper limit) is below the value the arrow holds the timer at while it is drawn, so the
    ice only melts after the release.
    `slots` / `points` (needs `armed`): measured in game (2026-12-06, counters in progress.sav) the aim test is true
    while the bow is drawn and never after the release (the camera leaves the ice at once), so each ice remembers it.
    `points` are the (x, z) of every placed ice of this actor in the game, `slots` one saved Int per point. An ice
    finds which point it is (nearest on a line chosen to separate them: nested QuerySelectS32ByBool on its position)
    and only ever writes its own slot, by additions (+4 per aimed frame while the bow is drawn, -1 otherwise, so they
    commute: a shared Set was overwritten by the other ices of the pack in the same frame, 1 melt out of 3 arrows).
    It melts when the timer has fallen below `armed` and its own slot is > 0.

    Aim: the actor position + `centre` (its Tgt shape centre) is within 15 m of the camera and either at most
    ~30 degrees from its forward axis (DIrZ) or within `radius` of its ray. The ice decrements `timer` every frame
    while it is > 0. Validated in game (Longshot, 2026-11-15): Ice Cavern red ice and King Zora's ice (Zora Tunic)."""
    g = Logic(raw, templates)
    n = g.nodes
    if n[51].name != "QueryMessageBlueFireReceiveMessage" or n[48].name != "QueryLogicalDisjunction":
        raise ValueError("red ice AI: unexpected nodes")
    active = g.compare("less_s32", "int", 0, g.int_data("get_int", timer))
    cam = g.query("camera")
    outs = [p.name for p in cam.params.vec3f_outputs]
    at, ahead = outs.index("Position"), outs.index("DIrZ")
    middle = g.vec("add_vec", g.query("actor_position"), centre)
    # cone around the centre
    norm = g.query("normalize")
    to = g.vec("sub_vec", middle, cam, b_out=at)
    g._from(norm.params.vec3f_inputs[0], to)
    norm.queries = [to.index]
    in_cone = g.compare("less_f32", "float", float(dot_min), g.vec("dot", norm, cam, b_out=ahead))
    near = g.compare("less_f32", "float", g.vec("distance", middle, cam, b_out=at), float(max_dist))
    # ray: with v = centre - camera and t = v . DIrZ: |v|^2 < t^2 + radius^2 and t > 0
    along = g.vec("dot", g.vec("sub_vec", middle, cam, b_out=at), cam, b_out=ahead)
    square = g.query("mul_f32")
    for p in square.params.float_inputs:
        g._from(p, along)
    square.queries = [along.index]
    limit = g.query("add_f32")
    g.feed(limit, "float", "InputA", square)
    g.feed(limit, "float", "InputB", float(radius) ** 2)
    d2 = g.vec("distance", middle, cam, b_out=at)
    for p in d2.properties.bool_properties:
        if p.name == "IsCalcSquareDistance":
            p.default_value = True
    on_ray = g.both("and", g.compare("less_f32", "float", d2, limit), g.compare("less_f32", "float", 0.0, along))
    aimed = g.both("and", g.both("or", in_cone, on_ray), near)
    released = g.both("and", active, g.compare("less_s32", "int", g.int_data("get_int", timer), int(armed)))         if armed is not None else active
    extra = []
    if slots:
        seen = g.both("and", aimed, g.compare("less_s32", "int", int(armed), g.int_data("get_int", timer)))
        cx, cz, cuts = _separating_line(points)
        own = g.vec("dot", g.query("actor_position"), (cx, 0.0, cz))
        index = 0
        for i, cut in enumerate(cuts):
            step = g.query("select_s32")
            g.feed(step, "bool", "Bool", g.compare("less_f32", "float", float(cut), own))
            g.feed(step, "int", "TrueValue", i + 1)
            g.feed(step, "int", "FalseValue", index)
            index = step

        def pick(cond, yes, no):
            sel = g.query("select_s32")
            g.feed(sel, "bool", "Bool", cond)
            g.feed(sel, "int", "TrueValue", yes)
            g.feed(sel, "int", "FalseValue", no)
            return sel

        mark = 0
        for j, name in reversed(list(enumerate(slots))):
            have = g.int_data("get_int", name)
            mine = g.compare("equal_s32", "int", j, index)
            grow = g.both("and", g.both("and", seen, mine), g.compare("less_s32", "int", have, AIM_MEMORY))
            fade = pick(mine, pick(g.compare("less_s32", "int", 0, have), -1, 0), 0)
            add = g.int_data("add_int", name)
            g.feed(add, "int", "Value", pick(grow, 4, fade))
            extra.append(add)
            mark = pick(mine, have, mark)
        melt = g.both("and", released, g.compare("less_s32", "int", 0, mark))
    else:
        melt = g.both("and", released, aimed)
    for sel_index, (src, out) in ((28, (51, 1)), (45, (48, 0))):   # the selectors waiting for the Blue Fire message
        sel = n[sel_index]
        inp = sel.params.bool_inputs[0]
        if (inp.source.src_node_index, inp.source.src_output_index) != (src, out):
            raise ValueError("red ice AI: unexpected selector input")
        either = g.both("or", n[src], melt, a_out=out)
        g._from(inp, either)
        sel.queries = [either.index]
    # With slots the ices no longer count the timer down: each of the n loaded ices took 1 per frame, so the 40 left by
    # a shot ran out in 40 / n frames, too short for the original selectors to read the melt condition (2 to 4
    # arrows per ice in game). The window is now the ice's own memory slot (60 frames), the arrow counts the timer down.
    adds = ([] if slots else [g.add_by(timer, active, -1)]) + extra
    if debug:   # temporary counters (OOTRR_ICE_DEBUG), read back from progress.sav
        adds += [g.add_by(debug["aim"], aimed, 1), g.add_by(debug["melt"], melt, 1), g.add_by(debug["active"], active, 1)]
        # while the timer is running (after a shot): which part of the aim test holds
        for key, cond in (("near", near), ("cone", in_cone), ("ray", on_ray)):
            adds.append(g.add_by(debug[key], g.both("and", active, cond), 1))
    g.wrap_root(g.group(*adds))
    return g.to_binary()


def navi_return(raw: bytes, templates: Templates) -> bytes:
    """Link's AI, command "call Navi" (Player.sp.action `Summon`, D-pad right): whether Navi can be called or the module
    shows "cannot call Navi", it asks for the event named after the current map (`FireTemple`...: rows written by
    ModBuilder._write_navi_return; nothing happens on a map without a row). Validated in game (2026-11-25)."""
    g = Graph(raw, templates)
    blocked = next(n for n in g.nodes if n.name == "ExecuteNaviOpenUICannotCallNavi")
    area = next(n for n in g.nodes if n.name == "QueryIsNaviAreaHint")
    both = next(n for n in g.nodes if [p.node_index for p in n.child_plugs][:1] == [blocked.index]
                and n.type == g.ainb.NodeType.Element_Simultaneous)
    choice = next(n for n in g.nodes if n.type == g.ainb.NodeType.Element_BoolSelector and n.queries == [area.index])
    path, name, ask = g.add("map_path"), g.add("file_name"), g.add("request_event")
    g._link(next(p for p in name.params.string_inputs if p.name == "FilePath"), path)
    g._link(next(p for p in ask.params.string_inputs if p.name == "EventName"), name)
    name.queries, ask.queries = [path.index], [name.index]
    for p in ask.properties.bool_properties:
        if p.name == "ExecuteEveryFrame":
            p.default_value = False
    both.child_plugs[0].node_index = ask.index
    for plug in choice.child_plugs:
        plug.node_index = both.index
    # Navi can be called (QueryNaviIsNaviFlag): the module does nothing itself, the call is handled elsewhere
    flag = next(n for n in g.nodes if n.name == "QueryNaviIsNaviFlag")
    call = next(n for n in g.nodes if n.type == g.ainb.NodeType.Element_BoolSelector and n.queries == [flag.index])
    plug = next(p for p in call.child_plugs if p.name == "True")
    calling = g.add("simultaneous")
    calling.child_plugs[:] = [g.child(g.nodes[plug.node_index]), g.child(ask)]
    plug.node_index = calling.index
    return g.to_binary()


def fast_walk(raw: bytes, templates: Templates, bool_exp: str, head_flag: str, head_actor: str,
              factor: float) -> bytes:
    """Player.action.walk.module: while `bool_exp` is true AND the String64 `head_flag` equals `head_actor`, the
    forward speed is multiplied by `factor` (new child of the root Element_Simultaneous)."""
    g = Graph(raw, templates)
    root = g.root()
    if root.type != g.ainb.NodeType.Element_Simultaneous:
        raise ValueError("walk module: unexpected root node")
    worn = g.gamedata("get_bool_exp", bool_exp)
    head = g.string_equal(g.gamedata("get_string64", head_flag), head_actor)
    cond = g.logical_and(worn, head)
    root.child_plugs.append(g.child(g.selector(cond, g.scale_forward_speed(factor), g.add("dummy"))))
    return g.to_binary()


# Conditional chest AI (AI/Obj_TBox_A_06.root.ainb, see GAME_KNOWLEDGE "Conditional chest AI"): the nodes read
# by three_step_chest, checked by name before any change.
TBOX_NODES = {"create_sub": (11, "OneShotActorHolderTryRequestCreateActorWithActorFileName"),
              "creators": (7, ""), "box": (13, "TreasureBox.module"),
              "count": (16, "QueryGetPouchContentNumByActorName"), "key": (25, "QuerySelectStringByBool"),
              "less": (30, "QueryMathLessS32"), "or": (59, "QueryLogicalDisjunction")}
TBOX_THIRD_HOLDER = "SubContent2"


def three_step_chest(raw: bytes, filename: str, steps: list[list[str]]) -> bytes:
    """Conditional chest for a 3-step chain: the AI of Obj_TBox_A_06 gets a third actor holder (`SubContent2`,
    created at once with the other two, the chain's last step) and picks the holder opened by the chest from the
    pouch, so the chest shows and gives the right step. steps = [[step, pouch name]] x 3; the map gives
    Drop__DropActor = step 1, Drop__DropActor_Substitute = step 2, Drop__CheckActor = pouch name of step 1, so the
    vanilla key (node 25: step 1 owned -> "SubContent", else "Content") stays the 2-step answer.
    - a weapon first (pouch name Weapon_*: bow, slingshot; it stays with its bags): no weapon -> step 1; weapon and
      step 2 or 3 -> step 3; weapon only -> step 2.
    - steps that replace each other (bombs, strength): step 2 or 3 owned -> step 3; else the vanilla key.
    QuerySelectStringByBool gives A when its Bool is true (node 25: Bool = not owned -> A = "Content")."""
    import ainb

    s = ainb.AINB.from_binary(raw)
    nodes = s.nodes
    for key, (i, name) in TBOX_NODES.items():
        if i >= len(nodes) or nodes[i].name != name:
            raise ValueError(f"{s.filename}: node {i} is not {name or 'the creators group'} ({key})")
    if nodes[TBOX_NODES["box"][0]].queries != [15, TBOX_NODES["key"][0]]:
        raise ValueError(f"{s.filename}: unexpected inputs of the chest module")
    if len(steps) != 3:
        raise ValueError(f"three_step_chest: 3 steps expected, got {steps}")

    def copy_of(key: str):
        n = copy.deepcopy(nodes[TBOX_NODES[key][0]])
        n.index = len(nodes)
        n.guid = str(uuid.UUID(int=(0x4F6F5452 << 96) | (0x4000 << 48) | (0x8000 << 32) | (0x2000 + n.index)))
        n.queries = []
        nodes.append(n)
        return n

    param = Logic._param
    create = copy_of("create_sub")
    Logic._const(param(create, "string", "ActorFileName"), steps[2][0])
    Logic._const(param(create, "string", "Key"), TBOX_THIRD_HOLDER)
    from ainb.node import ChildPlug
    plug = ChildPlug()
    plug.node_index, plug.name = create.index, ""
    nodes[TBOX_NODES["creators"][0]].child_plugs.append(plug)

    def owns(pouch_name: str):
        count = copy_of("count")
        Logic._const(param(count, "string", "ActorName"), pouch_name)
        less = copy_of("less")  # 0 < count
        Logic._from(param(less, "int", "S32Base"), count)
        less.queries = [count.index]
        return less

    def select(cond, if_true, if_false):
        n = copy_of("key")
        Logic._from(param(n, "bool", "Bool"), cond)
        n.queries = [cond.index]
        for name, value in (("A", if_true), ("B", if_false)):
            if hasattr(value, "params"):
                Logic._from(param(n, "string", name), value)
                n.queries.append(value.index)
            else:
                Logic._const(param(n, "string", name), value)
        return n

    higher = copy_of("or")
    a, b = higher.params.bool_inputs
    second, third = owns(steps[1][1]), owns(steps[2][1])
    Logic._from(a, second)
    Logic._from(b, third)
    higher.queries = [second.index, third.index]
    vanilla = nodes[TBOX_NODES["key"][0]]
    if steps[0][1].startswith("Weapon_"):
        upgrades = select(higher, TBOX_THIRD_HOLDER, "SubContent")
        key = select(owns(steps[0][1]), upgrades, "Content")
    else:
        key = select(higher, TBOX_THIRD_HOLDER, vanilla)
    box = nodes[TBOX_NODES["box"][0]]
    Logic._from(param(box, "string", "HolderKey"), key)
    box.queries = [15, key.index]
    s.filename = filename
    return s.to_binary()


# Gold Skulltula drops of the progressive chains (ModBuilder._write_progressive_drops).
DROP_TEMPLATES = {
    "pouch_count": ("Obj_TBox_A_06", "AI/Obj_TBox_A_06.root.ainb", 16),
    "select_string": ("Obj_TBox_A_06", "AI/Obj_TBox_A_06.root.ainb", 25),
    # reads a string of the actor's blackboard by name (BlackboardType 1), with no entry in the file's blackboard
    "get_blackboard_string": ("Npc_Hylia_Dampe_001", "AI/Npc_Hylia_Dampe_001.event.root.ainb",
                              "QueryBlackboardGetString"),
    # the Like Like's own write of Drop__DropTableOverWrite (BlackboardType 1)
    "set_drop_table": ("Enemy_LikeLike", "AI/Enemy_LikeLike.utility.root.ainb", 7),
}
Templates.SOURCES.update(DROP_TEMPLATES)
DROP_TABLE_KEY = "Drop__DropTable"
DROP_OVERWRITE_KEY = "Drop__DropTableOverWrite"


def _fix_plugs(node) -> None:
    """Input plugs of a copied node follow its inputs: the plug of an input fed by a node points to that node, the
    plug of a constant input is dropped."""
    inputs = {}
    for kind in ("bool", "int", "float", "string", "vec3f", "ptr"):
        for p in getattr(node.params, f"{kind}_inputs", None) or []:
            inputs[p.name] = p
    for kind in ("generic_plugs", "string_plugs", "int_plugs"):
        plugs = getattr(node, kind)
        keep = []
        for plug in plugs:
            p = inputs.get(plug.name)
            if p is not None and p.source.src_node_index >= 0:
                plug.node_index = p.source.src_node_index
                keep.append(plug)
        plugs[:] = keep


def progressive_drop_ai(raw: bytes, templates: Templates, drops: list[dict], enter: int) -> bytes:
    """Brain AI of the Gold Skulltula: when it starts (its Enter group, node `enter`, beside the brain's own
    blackboard writes), Drop__DropTableOverWrite = the drop table of the step Link gets next, for a Skulltula whose
    map gives Drop__DropTable = a chain's marker table (patch.progressive_drops); "" (no overwrite) for the others.
    The step is read from the pouch like the 3-step chests (three_step_chest), the weapon first.
    Found in game (2026-11-28): writing Drop__DropActor (an instance parameter) crashed the game when a Skulltula
    loaded, even a constant write and wherever it was added; Drop__DropTableOverWrite (written by the Like Like) is
    fine, but a map's Drop__DropActor beats it. drops = [{"marker": table, "steps": [[pickup, pouch, table], ...]}]."""
    g = Logic(raw, templates)
    first_new = len(g.nodes)
    group = g.nodes[enter]
    root = g.root()
    if group.type != g.ainb.NodeType.Element_Simultaneous or \
            not any(p.node_index == enter and p.name == "Enter" for p in root.child_plugs):
        raise ValueError(f"{g.s.filename}: node {enter} is not the Enter group of the root")
    current = g.query("get_blackboard_string")
    for p in current.properties.string_properties:
        if p.name == "BlackboardKey":
            p.default_value = DROP_TABLE_KEY
    for p in current.properties.int_properties:
        if p.name == "BlackboardType":
            p.default_value = 1

    def owns(pouch_name: str):
        count = g.query("pouch_count")
        g.feed(count, "string", "ActorName", pouch_name)
        return g.compare("less_s32", "int", 0, count)  # 0 < count

    def select(cond, if_true, if_false):
        n = g.query("select_string")
        g.feed(n, "bool", "Bool", cond)
        g.feed(n, "string", "A", if_true)
        g.feed(n, "string", "B", if_false)
        return n

    def is_marker(table: str):
        eq = g.query("string_equal")
        a, b = sorted(eq.params.string_inputs, key=lambda p: p.name)
        g._from(a, current)
        eq.queries = [current.index]
        g._const(b, table)
        return eq

    value: object = ""
    for drop in drops:
        tables, pouch = [s[2] for s in drop["steps"]], [s[1] for s in drop["steps"]]
        weapon = pouch[0].startswith("Weapon_")
        low = 1 if weapon else 0
        chosen: object = tables[low]
        for i in range(low, len(tables) - 1):  # the highest step owned wins
            chosen = select(owns(pouch[i]), tables[i + 1], chosen)
        chosen = select(owns(pouch[-1]), tables[-1], chosen)
        if weapon:
            chosen = select(owns(pouch[0]), chosen, tables[0])
        value = select(is_marker(drop["marker"]), chosen, value)
    setter = g.query("set_drop_table")
    for p in setter.properties.string_properties:
        if p.name == "BlackboardKey":
            p.default_value = DROP_OVERWRITE_KEY
    g.feed(setter, "string", "String", value)
    for node in g.nodes[first_new:]:  # templates from other files keep the plugs of their own graph
        _fix_plugs(node)
    group.child_plugs.append(g.child(setter))
    return g.to_binary()
