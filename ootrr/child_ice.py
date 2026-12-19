"""Child Link on ice floors.

The child's animation graph (AS/Player_Child.root.asb) asks for the same ice clips as the adult's, but no child
animation file has them: on an ice floor (Ice Cavern) he hangs in a static pose instead of walking. Each ice clip
name is rewritten in place to the closest clip the child has (same file size, so no RESTBL change).
"""
from __future__ import annotations

CHILD_ANIM_GRAPH = "AS/Player_Child.root.asb.zs"

# ice clip -> clip of Player_Child_02_Animation (never longer than the name it replaces)
ICE_CLIPS = {
    **{f"Move_{gait}{ice}{turn}": f"Move_{gait}{turn}"
       for gait in ("Walk", "Run") for ice in ("_Ice", "_To_Ice")
       for turn in ("", "_Curve_L180", "_Curve_R180")},
    **{f"Move_{gait}_Ice_Ed_F_Foot{side}": f"Move_{gait}_Ed_Foot{side}"
       for gait in ("Walk", "Run") for side in ("L", "R")},
    "Move_Walk_Ice_Ed_L": "Move_Walk_Ed_FootL",
    "Move_Walk_Ice_Ed_R": "Move_Walk_Ed_FootR",
    "Move_Walk_Ice_Ed_Caution_L": "Move_Walk_Ed_Caution_FootL",
    "Move_Walk_Ice_Ed_Caution_R": "Move_Walk_Ed_Caution_FootR",
    "Move_Run_Ice_Ed_Caution_To_Caution": "Move_Run_Ed_Caution_FootL",
    "Move_Run_Ice_Slide_L": "Move_Run",
    "Move_Run_Ice_Slide_R": "Move_Run",
}


def replace_ice_clips(graph: bytes) -> bytes:
    """The animation graph with every ice clip name of ICE_CLIPS replaced, same length."""
    out = bytearray(graph)
    for old, new in ICE_CLIPS.items():
        key = b"\0" + old.encode() + b"\0"
        at = graph.find(key)
        if at < 0 or graph.find(key, at + 1) >= 0:
            raise ValueError(f"{CHILD_ANIM_GRAPH}: expected one string {old}")
        out[at + 1:at + 1 + len(old)] = new.encode().ljust(len(old), b"\0")
    return bytes(out)
