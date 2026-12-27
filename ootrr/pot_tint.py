"""Yellow pots (setting `unchecked_tint`): the pots that still hold a seed item are drawn yellow.

A shuffled pot is switched to a copy of its actor (`<pot>_Tint`) that uses a copy of the pot's model whose albedo
texture is one solid yellow colour. The copies keep the size of the originals, the names change by one letter
(`Obj_Pot_A` -> `Obj_Pot_Y` for the model project, `Rock_Pot_A_*` -> `Rock_Pot_Y_*` for the texture) so that no
string of the model changes length. Breaking the pot removes the actor, and with it the tint.
"""

from __future__ import annotations

import re
import struct

POT_ACTOR = re.compile(r"^Obj_Pot_A_0[1-8](_Respawn)?$")
# the families whose copies are not told apart by their preview actor
FAMILIES = {"rock": r"Obj_LiftRock_A_0[13]", "grass": r"Obj_Plant_Grass_A_0(1(_Respawn)?|3)", "boulder": r"Obj_BrokenRock_A_0[12]", "hive": r"Obj_Kokiri_Beehive_A_01",
            "palm": r"Obj_Gerudo_PalmFruit_A_01",
            "tree": r"Obj_(Tree_A_0[12]|Tree_Tutorial_A_01|Gerudo_PalmTree_A_01)",
            "ice": r"Obj_BrokenIcePillar_A_0[1-4]"}
# every actor a shuffle can turn into a respawning copy
BREAKABLE_ACTOR = re.compile(r"^(Obj_Pot_A_0[1-8](_Respawn)?|Obj_BrokenBox_A_01|"
                             r"Obj_IronKnuckle_Pillar_A_01|" + "|".join(FAMILIES.values()) + r")$")
# a map's own drop making a plain tuft hide a bug (the Lost Woods grotto)
BUG_DROP = "Animal_Insect"
# the rock and the tuft hiding bugs
BUG_ACTOR = "Obj_(LiftRock|Plant_Grass)_A_03"
# the game's own tuft and pots that grow back
REGROWING_ACTOR = "Obj_(Plant_Grass_A_01|Pot_A_0[1-8])_Respawn"
# a tree, a regrowing tuft or pot, and a rock or tuft hiding bugs, stays once its item is taken: the vanilla actor takes the place of the
# copy (ModBuilder)
KEPT_ACTOR = re.compile(f"^({FAMILIES['tree']}|{BUG_ACTOR}|{REGROWING_ACTOR})$")
# actors without a drop component of their own: their copy gets the empty one of DROP_DONOR
# (the bug rock and tuft drop bugs through their own component, so their copy gets that one too)
NO_DROP_ACTOR = re.compile(f"^({FAMILIES['ice']}|{BUG_ACTOR})$")
DROP_DONOR = "Obj_BrokenRock_A_01"
DROP_REF = "?Component/DropParam/Drop_Default.game__component__DropParam.bgyml"
SUFFIX = "_Tint"
PROJECT = ("Obj_Pot_A", "Obj_Pot_Y")
YELLOW = (0xFFFF, 0xDC00, 0x2000)  # R, G, B on 16 bits (sRGB texture)

# setting breakable_appearance = contents ("CSMC" of the breakables): look of a pot, crate, grass or rock (chests.look_of) -> (letter of its copy, colour
# on 16 bits). Letters no vanilla model or texture of these uses; colours apart from the yellow of the unchecked pots
LOOKS = {
    "heart": ("H", (0xFFFF, 0x8800, 0xBB00)),  # pink
    "key": ("K", (0xC800, 0xCC00, 0xD600)),  # silver
    "boss": ("B", (0x6600, 0x1800, 0x9000)),  # purple
    "major": ("R", (0xE000, 0x1800, 0x1400)),  # red
    "ap": ("P", (0x3000, 0x6000, 0xE000)),  # blue: another player's item
    "junk": ("J", YELLOW),  # only with a colour of the player's
}


def letter(tint: bool | str) -> str:
    """Letter of a tinted copy: `tint` is True (yellow) or a look of LOOKS."""
    return LOOKS[tint][0] if isinstance(tint, str) else "Y"


# the colours the player may change (cosmetics.PARTS), as the app names them. "junk": the other shuffled objects, their
# usual look unless a colour is chosen (yellow with the setting unchecked_tint)
COLOURED = {"junk": "Junk", "heart": "Heart", "key": "Small key", "boss": "Boss key", "major": "Major",
            "ap": "Archipelago"}
JUNK_LOOK = "junk"
# the breakable objects, each with colours of its own, as the app names them: key -> (name, actor the preview shows)
OBJECTS = {"pot": ("Pots", "Obj_Pot_A_02"), "crate": ("Crates", "Obj_BrokenBox_A_01"),
           "grass": ("Grass", "Obj_Plant_Grass_A_01"), "rock": ("Small Rocks", "Obj_LiftRock_A_01"),
           "pillar": ("Spirit Pillars", "Obj_IronKnuckle_Pillar_A_01"),
           "boulder": ("Big Rocks", "Obj_BrokenRock_A_01"), "hive": ("Beehives", "Obj_Kokiri_Beehive_A_01"),
           "palm": ("Palm Fruits", "Obj_Gerudo_PalmFruit_A_01"), "tree": ("Trees", "Obj_Tree_A_01"),
           "ice": ("Ice Pillars", "Obj_BrokenIcePillar_A_01")}


def object_of(actor: str) -> str:
    """Key of OBJECTS of a tintable actor."""
    family = next((key for key, pattern in FAMILIES.items() if re.fullmatch(pattern, actor)), None)
    return family or next((key for key, (_, shown) in OBJECTS.items() if shown == actor), "pot")


def colour_part(obj: str, look: str) -> str:
    return f"breakable_{obj}_{look}"


def default_colour(look: str) -> tuple[int, int, int] | None:
    """8-bit (r, g, b) of a key of COLOURED; None: the object's own look."""
    return None if look == JUNK_LOOK else tuple(c >> 8 for c in LOOKS[look][1])


def colour(tint: bool | str, colours: dict | None = None, obj: str = "pot") -> tuple[int, int, int]:
    """16-bit colour of a tinted copy (`tint`: True = yellow, or a look), the player's choice (8-bit, `colours` by
    cosmetics part) over a look's default."""
    if not isinstance(tint, str):
        return YELLOW
    chosen = (colours or {}).get(colour_part(obj, tint))
    return tuple(c * 257 for c in chosen) if chosen else LOOKS[tint][1]


RESPAWN_SUFFIX = "_Rup"  # a pot whose rupee drop comes back each time the area is entered (AlwaysRespawn)
RESPAWN_PACK = "Obj_Pot_A_02_Respawn"
RESPAWN_SETTING = "?Component/ActorGameDataSetting/AlwaysRespawn.game__component__ActorGameDataSetting.bgyml"
RESPAWN_DEATH = ("?Component/DeathParam/Obj_AllowDeathDuringEventIfNotAffiliationAIGroup_AlwaysRespawn."
                 "game__component__DeathParam.bgyml")


def tinted_actor(actor: str) -> str:
    return actor + SUFFIX


def variant_actor(actor: str, tint: bool | str, respawn: bool) -> str:
    look = letter(tint) if isinstance(tint, str) else ""
    return actor + (SUFFIX + look if tint else "") + (RESPAWN_SUFFIX if respawn else "")


GRASS_DRAWING = "Obj_Plant_Grass_A_04"  # the tuft drawn for a cuttable grass actor, linked from it


def presence(flag: str, negation: bool) -> dict:
    return {"FlagName": flag, "IsCheckLazy": False, "IsNegation": negation}


# non-pot actors that can be tinted: (model project, model name, albedo texture). Every name changes by one letter
# (A -> Y) in the tinted copy.
OTHER_MODELS = {
    "Obj_BrokenBox_A_01": ("Obj_BrokenBox_A", "Obj_BrokenBox_A_04", "Obj_BrokenBox_A_04_Alb"),
    "Obj_LiftRock_A_01": ("Obj_Rock_A", "Obj_LiftRock_A_01", "MT_Rock_LiftRock_A_01_Alb"),
    # the rock hiding bugs shares the small rock's model
    "Obj_LiftRock_A_03": ("Obj_Rock_A", "Obj_LiftRock_A_01", "MT_Rock_LiftRock_A_01_Alb"),
    "Obj_Plant_Grass_A_01": ("Obj_Plant_A", "Obj_Plant_Grass_A_02", "Plant_LiftGrass_A_02_Alb"),
    "Obj_Plant_Grass_A_01_Respawn": ("Obj_Plant_A", "Obj_Plant_Grass_A_02", "Plant_LiftGrass_A_02_Alb"),
    "Obj_Plant_Grass_A_03": ("Obj_Plant_A", "Obj_Plant_Grass_A_02", "Plant_LiftGrass_A_02_Alb"),
    # the pieces of a broken pillar come from another model and keep their stone look
    "Obj_IronKnuckle_Pillar_A_01": ("Obj_IronKnuckle_A", "Obj_IronKnuckle_Pillar_A_01",
                                    "Obj_IronKnuckle_Pillar_A_01_Alb"),
    **{f"Obj_BrokenRock_A_0{i}": ("Obj_BrokenRock_A", f"Obj_BrokenRock_A_0{i}", f"Obj_BrokenRock_A_0{i}_A_Alb")
       for i in (1, 2)},
    "Obj_Kokiri_Beehive_A_01": ("Obj_Kokiri_Beehive_A", "Obj_Kokiri_Beehive_A_01", "Obj_HidingHole_Beehive_A_Alb"),
    "Obj_Gerudo_PalmFruit_A_01": ("Obj_Gerudo_PalmFruit_A", "Obj_Gerudo_PalmFruit_A_01",
                                  "Tree_Gerudo_PalmFruit_A_Alb"),
    # the field tree: its leaves (near and far), cut out by the texture's alpha; the palm tree: its trunk
    **{name: ("Obj_Tree_A", "Obj_Tree_A_01", "Tree_SpruceLeaf_A_01_Alb")
       for name in ("Obj_Tree_A_01", "Obj_Tree_A_02", "Obj_Tree_Tutorial_A_01")},
    "Obj_Gerudo_PalmTree_A_01": ("Obj_Gerudo_PalmTree_A", "Obj_Gerudo_PalmTree_A_01",
                                 "Obj_Gerudo_PalmTree_A_trunk_Alb"),
    **{f"Obj_BrokenIcePillar_A_0{i}": ("Obj_BrokenIcePillar_A", f"Obj_BrokenIcePillar_A_0{i}",
                                       "Obj_BrokenIcePillar_A_01_Alb") for i in range(1, 5)},
}
# other albedo textures of the same model file
EXTRA_ALBEDO = {**{f"Obj_Plant_Grass_A_0{i}": ("Obj_Plant_A_BillBoard_Alb",) for i in ("1", "1_Respawn", "3")},
                **{name: ("Obj_Tree_A_Billboard_01_Alb",)
                   for name in ("Obj_Tree_A_01", "Obj_Tree_A_02", "Obj_Tree_Tutorial_A_01")}}


def albedos(actor: str) -> tuple[str, ...]:
    return (model_info(actor)[2], *EXTRA_ALBEDO.get(actor, ()))


def can_tint(actor: str) -> bool:
    return bool(POT_ACTOR.match(actor)) or actor in OTHER_MODELS


def model_info(actor: str) -> tuple[str, str, str]:
    """(model project, model name, albedo texture) of a tintable actor."""
    if actor in OTHER_MODELS:
        return OTHER_MODELS[actor]
    base = actor.removesuffix("_Respawn")  # a respawning pot is drawn with its plain pot's model
    return PROJECT[0], base, albedo_name(base)


def tinted_project(project: str, tint: bool | str = True) -> str:
    return project[:-1] + letter(tint)


def albedo_name(actor: str) -> str:
    """Albedo texture of a pot actor: Obj_Pot_A_01 uses the one without a number."""
    number = actor.rsplit("_", 1)[1]
    return "Rock_Pot_A_Alb" if number == "01" else f"Rock_Pot_A_{number}_Alb"


def tinted_texture(name: str, tint: bool | str = True) -> str:
    """Same name, one letter changed: the first `_A` (or `_A_`) of the name becomes `_Y` (or the look's letter)."""
    return re.sub(r"_A(?=_|$)", "_" + letter(tint), name, count=1)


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
    """Same BNTX with all texel data (the BRTD block) replaced by solid blocks: same size, so same RESTBL entry.
    BC3 (leaves): only the colour half of each block, the alpha keeps the shape."""
    at = raw.find(b"BRTD")
    if at < 0:
        raise ValueError("BRTD block not found")
    size = struct.unpack_from("<Q", raw, at + 8)[0]
    start, end = at + 0x10, at + size
    fmt = struct.unpack_from("<I", raw, raw.find(b"BRTI") + 0x1c)[0] >> 8
    if fmt == 0x1c:
        texels = bytearray(raw[start:end])
        for at in range(0, len(texels) - 15, 16):
            texels[at + 8:at + 16] = solid_bc1_block(rgb)
        return raw[:start] + bytes(texels) + raw[end:]
    block = solid_bc1_block(rgb) if fmt == 0x1a else solid_astc_block(rgb)
    if (end - start) % len(block):
        raise ValueError("texel data is not a whole number of blocks")
    return raw[:start] + block * ((end - start) // len(block)) + raw[end:]


def tint_model(raw: bytes, actor: str, tint: bool | str = True) -> bytes:
    """The actor's BFRES pointing to the tinted textures and named after the new model project."""
    project, model, _ = model_info(actor)
    old_name = f"{project}.{model}".encode()
    new_name = f"{tinted_project(project, tint)}.{model}".encode()
    for albedo in albedos(actor):
        if albedo.encode() not in raw:
            raise ValueError(f"{actor}: unexpected model (texture {albedo} not found)")
        raw = raw.replace(albedo.encode(), tinted_texture(albedo, tint).encode())
    if old_name not in raw:
        raise ValueError(f"{actor}: unexpected model (name {old_name.decode()} not found)")
    return raw.replace(old_name, new_name)


# ---- preview --------------------------------------------------------------------------------------------------------

def _drawn_crate():
    """(draws, textures) of a plank box: the crate's model file holds no vertex buffer (its mesh is elsewhere)."""
    import numpy as np

    from . import preview3d

    positions, normals, uvs, triangles = [], [], [], []
    for axis in range(3):
        for side in (-1.0, 1.0):
            u, v = [a for a in range(3) if a != axis]
            if axis == 0:
                u, v = v, u  # planks lie flat on the four sides
            start = len(positions)
            for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
                point = [0.0, 0.0, 0.0]
                point[axis], point[u], point[v] = side * 0.5, du - 0.5, 0.5 - dv
                point[1] += 0.5  # standing on the ground, as the models
                positions.append(point)
                normals.append([side if a == axis else 0.0 for a in range(3)])
                uvs.append([du, dv])
            triangles += [[start, start + 1, start + 2], [start, start + 2, start + 3]]
    draw = preview3d.Draw(np.array(positions, np.float32), np.array(normals, np.float32), np.array(uvs, np.float32),
                          np.array(triangles, np.int64), "crate", "crate")
    wood = np.full((64, 64, 4), (176, 124, 70, 255), np.float32)
    return [draw], {"crate": wood}


def _planks(texture):
    """The crate's texture with its frame and the gaps between planks darker."""
    import numpy as np
    out = np.resize(texture, (64, 64, 4)).copy() if texture.shape[0] < 64 else texture.copy()
    for rows in (slice(0, 6), slice(58, 64), slice(21, 23), slice(41, 43)):
        out[rows, :, :3] *= 0.6
    out[:, :6, :3] *= 0.6
    out[:, 58:, :3] *= 0.6
    return out


def _drawn_pillar(sides: int = 24):
    """(draws, textures) of a stone column: like the crate, the pillar's model file holds no mesh to draw."""
    import numpy as np

    from . import preview3d

    positions, normals, uvs, triangles = [], [], [], []
    for i in range(sides):
        start = len(positions)
        for j, y in ((i, 0.0), (i + 1, 0.0), (i + 1, 1.0), (i, 1.0)):
            angle = 2 * np.pi * j / sides
            x, z = np.cos(angle), np.sin(angle)
            positions.append([0.18 * x, y, 0.18 * z])
            normals.append([x, 0.0, z])
            uvs.append([j / sides, 1.0 - y])
        triangles += [[start, start + 2, start + 1], [start, start + 3, start + 2]]
    draw = preview3d.Draw(np.array(positions, np.float32), np.array(normals, np.float32), np.array(uvs, np.float32),
                          np.array(triangles, np.int64), "pillar", "pillar")
    stone = np.full((64, 64, 4), (168, 150, 122, 255), np.float32)
    return [draw], {"pillar": stone}


class Preview:
    """An object in each colour, side by side (the app's Breakables pages). Models and textures are read once."""

    def __init__(self, romfs, codec) -> None:
        self.romfs, self.codec = romfs, codec
        self._loaded: dict = {}

    def _load(self, actor: str):
        if actor == OBJECTS["crate"][1]:
            return _drawn_crate()
        if actor == OBJECTS["pillar"][1]:
            return _drawn_pillar()
        if actor not in self._loaded:
            from . import preview3d
            project, model, _ = model_info(actor)
            draws = preview3d.load_model(self.codec.decompress(self.romfs / f"{model_file(project, model)}.zs"))
            vanilla = {}
            for name in {d.texture for d in draws}:
                path = self.romfs / "Tex" / f"{name}.bntx.zs"
                vanilla[name] = preview3d.texture_pixels(self.codec.decompress(path)) if path.is_file() else None
            self._loaded[actor] = draws, vanilla
        return self._loaded[actor]

    def render(self, obj: str, colours: dict, yellow: bool, width: int, height: int):
        """(height, width, 4) uint8: the object `obj` in the colours of COLOURED, left to right. yellow: setting
        unchecked_tint."""
        import numpy as np

        from . import preview3d

        actor = OBJECTS[obj][1]
        draws, vanilla = self._load(actor)
        out = np.zeros((height, width, 4), np.uint8)
        each = width // len(COLOURED)
        for i, look in enumerate(COLOURED):
            rgb = colours.get(colour_part(obj, look)) or default_colour(look)
            if rgb is None and yellow:
                rgb = tuple(c >> 8 for c in YELLOW)
            textures = dict(vanilla)
            if rgb:
                solid = np.full((4, 4, 4), (*rgb, 255), np.float32)
                textures.update({name: solid for name in textures if obj in ("crate", "pillar") or name in albedos(actor)})
                if obj == "tree":  # the leaves keep their shape
                    for name in albedos(actor):
                        if vanilla.get(name) is not None:
                            textures[name] = vanilla[name].copy()
                            textures[name][..., :3] = rgb
            if obj == "crate":
                textures = {name: _planks(np.resize(t, (64, 64, 4)) if t.shape[0] < 64 else t)
                            for name, t in textures.items()}
            picture = preview3d.rasterise(draws, textures, 22, each * 2, height * 2, 1)
            out[:, i * each:(i + 1) * each] = preview3d.shrink(picture, 2)
        return out
