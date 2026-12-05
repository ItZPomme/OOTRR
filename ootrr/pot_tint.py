"""Yellow pots (setting `unchecked_tint`): the pots that still hold a seed item are drawn yellow.

A shuffled pot is switched to a copy of its actor (`<pot>_Tint`) that uses a copy of the pot's model whose albedo
texture is one solid yellow colour. The copies keep the size of the originals, the names change by one letter
(`Obj_Pot_A` -> `Obj_Pot_Y` for the model project, `Rock_Pot_A_*` -> `Rock_Pot_Y_*` for the texture) so that no
string of the model changes length. Breaking the pot removes the actor, and with it the tint.
"""

from __future__ import annotations

import re
import struct

POT_ACTOR = re.compile(r"^Obj_Pot_A_0[1-8]$")
# every actor a shuffle can turn into a respawning copy: the pots, the wooden crate, the cuttable grass, the small rock
BREAKABLE_ACTOR = re.compile(r"^(Obj_Pot_A_0[1-8]|Obj_BrokenBox_A_01|Obj_Plant_Grass_A_01|Obj_LiftRock_A_01)$")
SUFFIX = "_Tint"
PROJECT = ("Obj_Pot_A", "Obj_Pot_Y")
YELLOW = (0xFFFF, 0xDC00, 0x2000)  # R, G, B on 16 bits (sRGB texture)


RESPAWN_SUFFIX = "_Rup"  # a pot whose rupee drop comes back each time the area is entered (AlwaysRespawn)
RESPAWN_PACK = "Obj_Pot_A_02_Respawn"
RESPAWN_SETTING = "?Component/ActorGameDataSetting/AlwaysRespawn.game__component__ActorGameDataSetting.bgyml"
RESPAWN_DEATH = ("?Component/DeathParam/Obj_AllowDeathDuringEventIfNotAffiliationAIGroup_AlwaysRespawn."
                 "game__component__DeathParam.bgyml")


def tinted_actor(actor: str) -> str:
    return actor + SUFFIX


def variant_actor(actor: str, tint: bool, respawn: bool) -> str:
    return actor + (SUFFIX if tint else "") + (RESPAWN_SUFFIX if respawn else "")


def presence(flag: str, negation: bool, lazy: bool = False) -> dict:
    """lazy: the flag is only read when the area loads (the empty object that comes back once the item is taken must
    not appear at once, while Link is still next to the pickup)."""
    return {"FlagName": flag, "IsCheckLazy": lazy, "IsNegation": negation}


# non-pot actors that can be tinted: (model project, model name, albedo texture). Every name changes by one letter
# (A -> Y) in the tinted copy.
OTHER_MODELS = {
    "Obj_BrokenBox_A_01": ("Obj_BrokenBox_A", "Obj_BrokenBox_A_04", "Obj_BrokenBox_A_04_Alb"),
    "Obj_LiftRock_A_01": ("Obj_Rock_A", "Obj_LiftRock_A_01", "MT_Rock_LiftRock_A_01_Alb"),
    "Obj_Plant_Grass_A_01": ("Obj_Plant_A", "Obj_Plant_Grass_A_02", "Plant_LiftGrass_A_02_Alb"),
}
# other albedo textures of the same model file
EXTRA_ALBEDO = {"Obj_Plant_Grass_A_01": ("Obj_Plant_A_BillBoard_Alb",)}


def albedos(actor: str) -> tuple[str, ...]:
    return (model_info(actor)[2], *EXTRA_ALBEDO.get(actor, ()))


def can_tint(actor: str) -> bool:
    return bool(POT_ACTOR.match(actor)) or actor in OTHER_MODELS


def model_info(actor: str) -> tuple[str, str, str]:
    """(model project, model name, albedo texture) of a tintable actor."""
    if actor in OTHER_MODELS:
        return OTHER_MODELS[actor]
    return PROJECT[0], actor, albedo_name(actor)


def tinted_project(project: str) -> str:
    return project[:-1] + "Y"


def albedo_name(actor: str) -> str:
    """Albedo texture of a pot actor: Obj_Pot_A_01 uses the one without a number."""
    number = actor.rsplit("_", 1)[1]
    return "Rock_Pot_A_Alb" if number == "01" else f"Rock_Pot_A_{number}_Alb"


def tinted_texture(name: str) -> str:
    """Same name, one letter changed: the first `_A` (or `_A_`) of the name becomes `_Y`."""
    return re.sub(r"_A(?=_|$)", "_Y", name, count=1)


def model_file(project: str, model: str) -> str:
    return f"Model/{project}.{model}.bfres"


def solid_astc_block(rgb: tuple[int, int, int] = YELLOW, alpha: int = 0xFFFF) -> bytes:
    """ASTC LDR void-extent block (2D, no extent): one colour whatever the block footprint."""
    return b"\xfc\xfd" + b"\xff" * 6 + struct.pack("<4H", *rgb, alpha)


def solid_bc1_block(rgb: tuple[int, int, int] = YELLOW) -> bytes:
    """BC1 block of one opaque colour (both endpoints equal, all indices 0)."""
    r, g, b = (c >> 8 for c in rgb)
    color = (r >> 3) << 11 | (g >> 2) << 5 | b >> 3
    return struct.pack("<HHI", color, color, 0)


def tint_bntx(raw: bytes, rgb: tuple[int, int, int] = YELLOW) -> bytes:
    """Same BNTX with all texel data (the BRTD block) replaced by solid blocks: same size, so same RESTBL entry."""
    at = raw.find(b"BRTD")
    if at < 0:
        raise ValueError("BRTD block not found")
    size = struct.unpack_from("<Q", raw, at + 8)[0]
    start, end = at + 0x10, at + size
    fmt = struct.unpack_from("<I", raw, raw.find(b"BRTI") + 0x1c)[0] >> 8
    block = solid_bc1_block(rgb) if fmt == 0x1a else solid_astc_block(rgb)
    if (end - start) % len(block):
        raise ValueError("texel data is not a whole number of blocks")
    return raw[:start] + block * ((end - start) // len(block)) + raw[end:]


def tint_model(raw: bytes, actor: str) -> bytes:
    """The actor's BFRES pointing to the tinted textures and named after the new model project."""
    project, model, _ = model_info(actor)
    old_name = f"{project}.{model}".encode()
    new_name = f"{tinted_project(project)}.{model}".encode()
    for albedo in albedos(actor):
        if albedo.encode() not in raw:
            raise ValueError(f"{actor}: unexpected model (texture {albedo} not found)")
        raw = raw.replace(albedo.encode(), tinted_texture(albedo).encode())
    if old_name not in raw:
        raise ValueError(f"{actor}: unexpected model (name {old_name.decode()} not found)")
    return raw.replace(old_name, new_name)
