"""Cosmetic colours (`--color PART=#RRGGBB`): Link's tunics, swords, shield, bombs and Bombchus, and the
particle effects around him (spin attack, Navi, magic...), the hearts and the magic meter.

Gear colours are painted in the albedo textures (`Tex/<name>.bntx.zs`), so the mod ships recoloured copies of them:
same format, size and mipmaps, hence the same RESTBL size. Only the pixels of the part are changed (picked by hue,
or by lack of colour for blades): leather, gold trims and buckles keep theirs. The new pixels keep the original
shading: their average brightness over the part becomes the chosen colour.

BC1 / BC3 textures are recoloured through their block endpoints (nothing is re-encoded). ASTC ones are decoded and
only the blocks that changed are encoded again. Needs numpy and astc-encoder-py, imported only when a colour is set.

The hearts and the magic meter are textures too, all inside one large file of the interface (`UI_TEXTURES`).

Effect colours are numbers in the effect files (`formats/vfx.py`), edited in place: same sizes too.

Not part of the settings nor of the seed: two players of the same race can use different colours.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path
import struct

from . import chests, pot_tint
from .formats import bntx, vfx
from .formats.nx_res import NxRes


@dataclass(frozen=True)
class Constant:
    """A colour written in a material of a model (linear RGB floats), which the textures do not set."""

    model: str
    material: str
    offset: int  # in the material's parameter block
    original: tuple[float, float, float]  # checked before writing


@dataclass(frozen=True)
class Region:
    """Where a part is in a texture shared with other parts: the texels the UVs of some shapes of Link's model
    cover (their triangles whose centre is at a height in `y`, metres), see preview3d.uv_mask."""

    age: str  # preview3d.MODELS key
    shapes: tuple[str, ...]  # shape name prefixes
    y: tuple[float, float] = (-10.0, 10.0)


@dataclass(frozen=True)
class Part:
    short: str  # name in the app's list
    label: str
    textures: tuple[str, ...]
    hue: tuple[float, float] | None  # degrees (lo > hi wraps around 0); None: the colourless pixels (blades)
    saturation: float = 0.12  # least saturation of a pixel of the part
    constants: tuple[Constant, ...] = ()
    effects: tuple[tuple[str, tuple[str, ...]], ...] = ()  # (effect file, names of its effect sets)
    ui: tuple[str, ...] = ()  # textures of UI_TEXTURES; the first one sets the reference shade
    regions: tuple[Region, ...] = ()  # in the textures these shapes use, only their texels (others: everywhere)
    chest: bool = False  # a colour of the chests (chests.py paints it, setting chest_appearance): nothing here
    breakable: bool = False  # a colour of the breakables (pot_tint): nothing here either


GREEN, BLUE = (50.0, 175.0), (195.0, 270.0)
LEATHER = (12.0, 45.0)  # brown, not the red wraps nor the yellow fur
CHILD_LEATHER = "Mt_Leather_Player_Child_Alb"  # the child's boots, belts and pouch: one texture


def _effect(short: str, label: str, *patterns: str, also: tuple = ()) -> Part:
    return Part(short, label, (), None, effects=(("static", patterns), *also))

UI_TEXTURES = "UI/Layout2Archive/Common.Product.100.Nin_Ounce_NVN2.bntx.zs"

PARTS = {
    # the cloth (tiled texture, with the hems): cap's tip, sleeves, shirt and skirt; the vest's atlas also paints
    # the top of the cap (adult and child)
    "kokiri_cloth": Part("Kokiri Tunic (cloth)", "Kokiri Tunic: cloth (cap, sleeves, skirt)", (
        "Angin_Tile_A_Alb", "Angin_Tile_A_Dark_Alb", "Mt_Angin_Acs_Player_Adult_Alb",
        "Mt_Cloth_Parts_Player_Child_Alb", "Mt_PantsParts_Player_Child_Alb"), GREEN),
    "kokiri_vest": Part("Kokiri Tunic (vest)", "Kokiri Tunic: vest (and the top of the cap)", (
        "Mt_Vest_Player_Adult_Alb", "Mt_Vest_Player_Child_Alb"), GREEN),
    # with the gauntlets on, Link's gloves are the gauntlets' models (one glove texture for both)
    "gloves": Part("Gloves", "Gloves (adult)", (
        "Mt_Glove_Player_Adult_Alb", "Mt_Glove_Armor_Adult_Gauntlet_Silver_Alb"), LEATHER, 0.15),
    "boots": Part("Boots", "Boots", ("Mt_Boots_Player_Adult_Alb", CHILD_LEATHER), LEATHER, 0.15,
                  regions=(Region("child", ("Boots_Cover",), (-1.0, 0.3)),)),
    "belts": Part("Belts", "Belts and straps (and the red belt)", ("Mt_Leater_Upper_Player_Adult_Alb", CHILD_LEATHER),
                  (340.0, 45.0), 0.15,
                  regions=(Region("child", ("Boots_Cover",), (0.4, 0.75)), Region("child", ("ShoulderBelt",)))),
    "goron_tunic": Part("Goron Tunic", "Goron Tunic", (
        "Mt_Vest_Armor_Adult_Goron_Alb", "Mt_Angin_Armor_Adult_Goron_Alb", "Mt_Inner_Armor_Adult_Goron_Alb"),
        (325.0, 16.0), 0.2),
    "zora_tunic": Part("Zora Tunic", "Zora Tunic", (
        "Mt_Vest_Armor_Adult_Zora_Alb", "Mt_Angin_Armor_Adult_Zora_Alb", "Mt_Angin_Acs_Armor_Adult_Zora_Alb",
        "Mt_Parts_Armor_Adult_Zora_Alb"), BLUE),
    "master_sword_hilt": Part("Master Sword hilt", "Master Sword (hilt and sheath)", (
        "Mt_Weapon_Sword_Master_Alb", "Mt_Weapon_Sheath_Master_Alb"), (50.0, 280.0), 0.25, (
            Constant("Weapon_Sword_Master", "Mt_Weapon_Sword_Master", 0x1B0, (0.0225, 0.3182, 0.4024)),)),
    "master_sword_blade": Part("Master Sword blade", "Master Sword (blade)", ("Mt_Weapon_Sword_Master_Alb",), None),
    "kokiri_sword_blade": Part("Kokiri Sword blade", "Kokiri Sword (blade)", ("Mt_Weapon_Sword_Kokiri_Alb",), None),
    "slingshot": Part("Fairy Slingshot", "Fairy Slingshot (wood)", ("Mt_Weapon_Range_SlingShot_Alb",), (12.0, 50.0),
                      0.25),
    # the boomerang's stripes are its own albedo times a colour constant (dark purple, brown, teal): they follow
    "boomerang": Part("Boomerang", "Boomerang (wood)", ("Mt_Item_Boomerang_Alb",), (12.0, 50.0), 0.25),
    "bow": Part("Fairy Bow", "Fairy Bow (wood)", ("Mt_Weapon_Range_Bow_Alb",), (12.0, 50.0), 0.25),
    "hookshot": Part("Hookshot", "Hookshot and Longshot (purple and blue)", ("Mt_Body_Item_Hookshot_Alb",),
                     (190.0, 335.0), 0.15),
    "hammer": Part("Megaton Hammer", "Megaton Hammer", ("Mt_Item_Hammer_Alb",), (12.0, 50.0), 0.15),
    "skulltula_token": Part("Skulltula Tokens", "Gold Skulltula Tokens", ("Mt_Obj_Token_Gold_Alb",), (10.0, 65.0),
                            0.1),
    # the wood of the Fairy Ocarina Link plays (.00; Saria's own is .01), the blue of the Ocarina of Time: the gem,
    # the silver mouthpiece and the Triforce keep theirs
    "fairy_ocarina": Part("Fairy Ocarina", "Fairy Ocarina (body)", ("Mt_Item_Ocarina_Fairy_Alb.00",), (12.0, 55.0),
                          0.25),
    "ocarina_of_time": Part("Ocarina of Time", "Ocarina of Time (blue body)", ("Mt_Item_Ocarina_Time_Alb",), (170.0, 270.0)),
    "hylian_shield": Part("Hylian Shield", "Hylian Shield (blue field)", ("Mt_Weapon_Shield_Hylian_Alb",), BLUE),
    # the red of the atlas; the mirror face, the leather back and the gold studs keep theirs
    "mirror_shield": Part("Mirror Shield", "Mirror Shield (red parts)", ("Mt_Weapon_Shield_Mirror_Alb",),
                          (340.0, 14.0), 0.4),
    "bomb": Part("Bombs", "Bombs", ("Mt_Obj_Bomb_Alb",), (200.0, 275.0)),
    "bombchu": Part("Bombchu (blue)", "Bombchu (blue)", ("Mt_Item_Bombchu_Alb",), (200.0, 275.0)),
    "bombchu_body": Part("Bombchu (yellow)", "Bombchu (yellow)", ("Mt_Item_Bombchu_Alb",), (30.0, 65.0), 0.4),
    # the Bunny Hood's albedo (its own texture, used by the worn, shop and NPC models): the yellow-green fur and
    # the pale tan edges, then the orange parts (the dark eyes and inner ear keep theirs)
    "bunny_hood": Part("Bunny Hood (fur)", "Bunny Hood: fur", ("Mt_Body_Armor_Child_Mask_Bunny_Alb",), (30.0, 80.0)),
    "bunny_hood_trim": Part("Bunny Hood (orange)", "Bunny Hood: orange parts", ("Mt_Body_Armor_Child_Mask_Bunny_Alb",),
                            (340.0, 29.0), 0.4),
    "spin_attack": _effect("Spin Attack", "Spin Attack (release)", "Ply_Attack_Rotation_*"),
    "spin_charge": _effect("Spin charge", "Spin Attack charge (first level)", "Ply_ChargeLv2_*"),
    "spin_charge_full": _effect("Great Spin charge", "Spin Attack charge (second level)", "Ply_ChargeLv3_*"),
    # Navi's ball is her model (Npc_Navi; Dm_Npc_Navi in cutscenes): the colour constant of its body materials sets
    # it, over a plain pale albedo and a grey fur texture; a red albedo is swapped in by the model's animations (when
    # she targets an enemy?). Her effects (Npc_Navi_Wait_*, Trail_00, Attention_*, Talk_00) only make the light she
    # casts around her: left white (the player's choice)
    "navi": Part("Navi", "Navi", ("Npc_Navi_Body_Alb.00", "Mt_Body_Npc_Navi2_Alb"), None, constants=(
                        Constant("Npc_Navi", "Mt_Body", 0x1C0, (0.731, 0.677, 0.595)),
                        Constant("Npc_Navi", "Mt_Body_AlphaMask", 0x1C0, (0.731, 0.677, 0.595)),
                        Constant("Npc_Navi.Dm_Npc_Navi", "Mt_Body_Dm", 0x1C0, (0.72, 0.67, 0.59)),
                        Constant("Npc_Navi.Dm_Npc_Navi", "Mt_Hair_Dm", 0x1C0, (0.72, 0.67, 0.59)))),
    "navi_target": replace(_effect("Navi on a target", "Navi locked on a target", "Npc_Navi_LockOn_*",
                                   "Npc_Navi_Trail_01", "Npc_Navi_Talk_01"),
                           textures=("Npc_Navi_Body_Alb.01",), hue=(340.0, 20.0)),
    "bomb_fuse": _effect("Bomb fuse", "Lit bomb sparks", "Wpn_Bomb_Lit_*"),
    "bombchu_trail": _effect("Bombchu trail", "Bombchu trail", "Wpn_Trail_Bombchu_*"),
    "dins_fire": _effect("Din's Fire", "Din's Fire", "Ply_Magic_DinFire_*"),
    "farores_wind": _effect("Farore's Wind", "Farore's Wind", "Ply_Magic_FaroreWind_*"),
    "nayrus_love": _effect("Nayru's Love", "Nayru's Love", "Ply_Magic_NayruLove_*", "Chm_Magic_Item_NayruLove_*"),
    "hearts": Part("Hearts", "Hearts", (), (320.0, 45.0), ui=(
        "HeartW_00_ASTC4x4", *(f"HeartGlowW_0{i}" for i in range(5)), *(f"HeartGlowBase_0{i}" for i in range(4)))),
    "magic": Part("Magic meter", "Magic meter", (), (80.0, 180.0), ui=(
        "MpGaugeCenter_00", "MpGaugeGlow_00", "MpGaugeGlow_01", "MpGaugeFlash_00", "MpGaugeFlash_01")),
}

for _look, _name in chests.COLOURED.items():
    for _surface in ("wood", "straps"):
        PARTS[chests.colour_part(_look, _surface)] = Part(f"{_name} {_surface}", f"{_name} chest: {_surface}", (), None,
                                                          chest=True)

for _object, (_plural, _) in pot_tint.OBJECTS.items():
    for _look, _name in pot_tint.COLOURED.items():
        PARTS[pot_tint.colour_part(_object, _look)] = Part(_name, f"{_plural}: {_name}", (), None, breakable=True)

# textures shared with other characters (Mido, Dark Link, the fairy ocarina's holder): Link gets copies under a
# new name of the same length, and his models point to them
PRIVATE_TEXTURES = {"Angin_Tile_A_Alb": "Angin_Tile_Y_Alb", "Angin_Tile_A_Dark_Alb": "Angin_Tile_Y_Dark_Alb"}
PRIVATE_MODELS = ("Player_Adult", "Player_Child", "Player_Child_Op")


RANDOM = "random"  # value of a part whose colour the seed draws (`--color PART=random`)


def parse(entries: list[str] | None) -> dict[str, tuple[int, int, int] | str]:
    """`PART=#RRGGBB` (or `PART=random`) command line values -> {part: (r, g, b) or RANDOM}."""
    colours = {}
    for entry in entries or []:
        part, _, value = entry.partition("=")
        part, value = part.strip(), value.strip().lstrip("#")
        if part not in PARTS:
            raise ValueError(f"unknown part {part!r} (one of: {', '.join(PARTS)})")
        if value.lower() == RANDOM:
            colours[part] = RANDOM
            continue
        if not re.fullmatch(r"[0-9a-fA-F]{6}", value):
            raise ValueError(f"{part}: a colour is written #RRGGBB (or random)")
        colours[part] = tuple(bytes.fromhex(value))
    return colours


def random_colour(seed: int | str, part: str) -> tuple[int, int, int]:
    """The colour the seed draws for a part: a lively one (no grey, no near-black), the same for the same seed;
    its own generator per part, so neither the other parts nor the logic change it."""
    import colorsys
    import random
    rng = random.Random(f"ootrr-colour:{seed}:{part}")
    hue, sat, val = rng.random(), rng.uniform(0.45, 1.0), rng.uniform(0.55, 1.0)
    return tuple(round(c * 255) for c in colorsys.hsv_to_rgb(hue, sat, val))


def resolve(colours: dict, seed: int | str) -> dict[str, tuple[int, int, int]]:
    """Parts set to RANDOM get the colour the seed draws for them."""
    return {part: random_colour(seed, part) if value == RANDOM else value for part, value in colours.items()}


def valid_saved(saved: dict | None) -> dict[str, str]:
    """{part: "#RRGGBB" or "random"} kept from saved colours: unknown parts and bad values are dropped."""
    saved = dict(saved or {})
    if "kokiri_tunic" in saved:  # one colour for the whole Kokiri Tunic before 0.37
        value = saved.pop("kokiri_tunic")
        saved.setdefault("kokiri_cloth", value)
        saved.setdefault("kokiri_vest", value)
    colours = {}
    for part, value in saved.items():
        try:
            parse([f"{part}={value}"])
        except (ValueError, TypeError, AttributeError):
            continue
        colours[part] = RANDOM if value.lower() == RANDOM else value.upper()
    return colours


def app_colours(config: Path | None = None) -> dict[str, str]:
    """The colours chosen in the desktop app's Colours tab: what multiworld and Archipelago builds use."""
    if config is None:
        from .tools.longshot_support import app_data_dir
        config = app_data_dir() / "OoTRR" / "longshot_app.json"
    try:
        saved = json.loads(config.read_text(encoding="utf-8")).get("colours")
        return valid_saved(saved)
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def player_colours(player: str, entries: list[str] | None = None) -> dict[str, tuple[int, int, int]]:
    """One player's colours in a multiworld or Archipelago build: the app's, then `entries` (`--color` values).
    `player` names the game and the slot: it draws the random parts, so each player gets their own."""
    chosen = parse([f"{part}={value}" for part, value in app_colours().items()])
    chosen.update(parse(entries))
    return resolve(chosen, player)


def model_file(name: str) -> str:
    """File of a model in Model/: `<name>.<name>`, or `<project>.<model>` when the name has a dot."""
    return f"{name if '.' in name else f'{name}.{name}'}.bfres.zs"


def romfs_files() -> set[str]:
    """Every file a colour can read (kept from a Longshot install, see longshot_profile.extra_assets)."""
    names = {f"Tex/{t}.bntx.zs" for p in PARTS.values() for t in p.textures}
    models = {*PRIVATE_MODELS, *(c.model for p in PARTS.values() for c in p.constants)}
    names |= {effect_file(e) for p in PARTS.values() for e, _ in p.effects}
    names.add(UI_TEXTURES)
    return names | {f"Model/{model_file(m)}" for m in models}


# ---- pixels ---------------------------------------------------------------------------------------------------------

LUMA = (0.299, 0.587, 0.114)


def mask_of(rgb, part: Part):
    """Which of the pixels (float array (..., 3), 0-255) belong to the part."""
    import numpy as np
    top, low = rgb.max(-1), rgb.min(-1)
    span = top - low
    sat = span / np.maximum(top, 1.0)
    if part.hue is None:
        return (sat < 0.22) & (top > 110)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    safe = np.maximum(span, 1e-6)
    hue = np.where(top == r, (g - b) / safe % 6, np.where(top == g, (b - r) / safe + 2, (r - g) / safe + 4)) * 60
    lo, hi = part.hue
    inside = (hue >= lo) & (hue <= hi) if lo <= hi else (hue >= lo) | (hue <= hi)
    return inside & (sat >= part.saturation) & (span > 6)


def recolour(rgb, edits):
    """`edits`: (part, target colour, reference luma[, where: bool array shaped like the pixels, the part's
    region]). Returns (new pixels, changed mask)."""
    import numpy as np
    out = rgb.copy()
    changed = np.zeros(rgb.shape[:-1], bool)
    for part, target, reference, *where in edits:
        mask = mask_of(rgb, part) & ~changed
        if where and where[0] is not None:
            mask &= where[0]
        shade = (rgb[mask] @ np.array(LUMA, np.float32)) / max(reference, 1.0)
        out[mask] = np.clip(shade[:, None] * np.array(target, np.float32), 0, 255)
        changed |= mask
    return out, changed


def _expand565(v):
    import numpy as np
    r, g, b = v >> 11 & 31, v >> 5 & 63, v & 31
    return np.stack((r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2), -1).astype(np.float32)


def _pack565(rgb):
    import numpy as np
    r, g, b = (np.rint(rgb[..., i] * s / 255).astype(np.uint16) for i, s in ((0, 31), (1, 63), (2, 31)))
    return r << 11 | g << 5 | b


def recolour_bc1(blocks, edits, always_four: bool):
    """Recolour the endpoints of BC1 colour blocks (uint8 array (n, 8)). `always_four`: the colour half of BC3,
    which has no 3-colour mode. The order of the two endpoints picks the mode in BC1, so it is kept."""
    import numpy as np
    ends = blocks[:, :4].copy().view("<u2")
    index = blocks[:, 4:].copy().view("<u4")[:, 0]
    new, changed = recolour(_expand565(ends), edits)
    packed = np.where(changed, _pack565(new), ends)
    c0, c1 = packed[:, 0], packed[:, 1]
    # BC3 is meant to be 4-colour whatever the order, but not every decoder agrees: keep c0 > c1 there too
    four = (ends[:, 0] > ends[:, 1]) | always_four
    swap = np.where(four, c0 < c1, c0 > c1)
    low = np.uint32(0x55555555)
    # 4 colours: 0<->1 and 2<->3. 3 colours: 0<->1 only (2 is the middle, 3 is transparent)
    flip = np.where(four, low, ~(index >> np.uint32(1)) & low)
    index = np.where(swap, index ^ flip, index)
    index = np.where(four & (c0 == c1), np.uint32(0), index)
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    out = np.empty_like(blocks)
    out[:, :4] = np.stack((c0, c1), 1).astype("<u2").view(np.uint8)
    out[:, 4:] = index.astype("<u4")[:, None].view(np.uint8)
    keep = ~changed.any(1)
    out[keep] = blocks[keep]
    return out


def fit(where, rows: int, cols: int):
    """A texture-space mask resampled (nearest) to rows x cols; None stays None."""
    import numpy as np
    if where is None:
        return None
    r = np.minimum((np.arange(rows) + 0.5) * where.shape[0] / rows, where.shape[0] - 1).astype(np.int64)
    c = np.minimum((np.arange(cols) + 0.5) * where.shape[1] / cols, where.shape[1] - 1).astype(np.int64)
    return where[r][:, c]


def region_masks(romfs: Path, codec, part: Part, cache: dict | None = None) -> dict[str, object]:
    """Texture name -> texel mask of the part's regions in it (textures without a region are not listed)."""
    import numpy as np
    from . import preview3d
    cache = {} if cache is None else cache
    masks: dict[str, object] = {}
    for region in part.regions:
        if region.age not in cache:
            cache[region.age] = preview3d.load(romfs, region.age, codec, hidden=True)
        for draw in cache[region.age]:
            if not draw.shape.startswith(region.shapes) or draw.texture not in part.textures:
                continue
            height = draw.positions[draw.triangles].mean(1)[:, 1]
            pick = np.nonzero((height >= region.y[0]) & (height <= region.y[1]))[0]
            mask = preview3d.uv_mask(draw, pick)
            masks[draw.texture] = masks[draw.texture] | mask if draw.texture in masks else mask
    return masks


# ---- textures -------------------------------------------------------------------------------------------------------

ASTC_QUALITY = 60.0  # astcenc "medium"


class Image:
    """A BNTX texture, its blocks readable and writable row by row."""

    def __init__(self, raw: bytes | NxRes, at: int | None = None):
        """`at`: which texture, in a file holding several (bntx.textures), given as an NxRes they share."""
        import numpy as np
        self.res = raw if isinstance(raw, NxRes) else NxRes(raw)
        self.tex = bntx.layout(self.res, at)
        self.kind, self.srgb = self.tex.format >> 8, (self.tex.format & 0xFF) == 6
        self.data = np.frombuffer(self.res.data, np.uint8)

    def offsets(self, mip: bntx.Mip):
        """(blocks, block bytes) indices into the file, blocks row by row."""
        import numpy as np
        size = self.tex.block_bytes
        gobs_x = -(-mip.blocks_x * size // 64)
        starts = np.array([mip.offset + bntx.gob_offset(x * size, y, gobs_x, mip.block_height)
                           for y in range(mip.blocks_y) for x in range(mip.blocks_x)])
        return starts[:, None] + np.arange(size)

    def _astc(self):
        from astc_encoder import ASTCConfig, ASTCContext, ASTCProfile, ASTCSwizzle
        profile = ASTCProfile.LDR_SRGB if self.srgb else ASTCProfile.LDR
        config = ASTCConfig(profile, *self.tex.block, 1, ASTC_QUALITY)
        return ASTCContext(config), ASTCSwizzle.from_str("RGBA")

    def pixels(self, mip: bntx.Mip, blocks):
        """RGBA pixels of ASTC blocks."""
        import numpy as np
        from astc_encoder import ASTCImage, ASTCType
        context, swizzle = self._astc()
        image = ASTCImage(ASTCType.U8, mip.width, mip.height, 1)
        context.decompress(blocks.tobytes(), image, swizzle)
        return np.frombuffer(image.data, np.uint8).reshape(mip.height, mip.width, 4)

    def reference(self, part: Part, where=None) -> tuple[float, int]:
        """(sum of the lumas, count) of the part's pixels in the first mip (in `where`, a texel mask)."""
        import numpy as np
        mip = self.tex.mips[0]
        blocks = self.data[self.offsets(mip)]
        if self.kind in bntx.ASTC:
            rgb = self.pixels(mip, blocks)[..., :3].astype(np.float32)
        else:
            rgb = _expand565(blocks[:, -8:-4].copy().view("<u2"))
        mask = mask_of(rgb, part)
        if where is not None:
            mask &= (fit(where, mip.height, mip.width) if self.kind in bntx.ASTC
                     else fit(where, mip.blocks_y, mip.blocks_x).reshape(-1, 1))
        return float((rgb[mask] @ np.array(LUMA, np.float32)).sum()), int(mask.sum())

    def apply(self, edits) -> None:
        import numpy as np
        if self.kind not in bntx.ASTC and self.kind not in (bntx.BC1, bntx.BC3):
            raise ValueError(f"texture format {self.tex.format:#06x} cannot be recoloured")
        for mip in self.tex.mips:
            where = self.offsets(mip)
            blocks = self.data[where]
            if self.kind in bntx.ASTC:
                mip_edits = [(p, t, r, fit(w[0] if w else None, mip.height, mip.width)) for p, t, r, *w in edits]
            else:
                mip_edits = [(p, t, r, None if not w or w[0] is None else
                              fit(w[0], mip.blocks_y, mip.blocks_x).reshape(-1, 1)) for p, t, r, *w in edits]
            if self.kind == bntx.BC1:
                new = recolour_bc1(blocks, mip_edits, False)
            elif self.kind == bntx.BC3:
                new = blocks.copy()
                new[:, 8:] = recolour_bc1(blocks[:, 8:], mip_edits, True)
            else:
                new = self._recolour_astc(mip, blocks, mip_edits)
            self.data[where] = new

    def _recolour_astc(self, mip: bntx.Mip, blocks, edits):
        import numpy as np
        from astc_encoder import ASTCImage, ASTCType
        rgba = self.pixels(mip, blocks).copy()
        rgb, changed = recolour(rgba[..., :3].astype(np.float32), edits)
        if not changed.any():
            return blocks
        rgba[..., :3] = np.rint(rgb).astype(np.uint8)
        context, swizzle = self._astc()
        image = ASTCImage(ASTCType.U8, mip.width, mip.height, 1, rgba.tobytes())
        encoded = np.frombuffer(context.compress(image, swizzle), np.uint8).reshape(blocks.shape)
        width, height = self.tex.block
        padded = np.zeros((mip.blocks_y * height, mip.blocks_x * width), bool)
        padded[:mip.height, :mip.width] = changed
        touched = padded.reshape(mip.blocks_y, height, mip.blocks_x, width).any((1, 3)).ravel()
        return np.where(touched[:, None], encoded, blocks)


# ---- models ---------------------------------------------------------------------------------------------------------

def linear(colour: tuple[int, int, int]) -> tuple[float, ...]:
    """sRGB 0-255 -> linear 0-1, as material parameters are written."""
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c / 255 for c in colour))


def set_constant(model: bytes, constant: Constant, colour: tuple[int, int, int]) -> bytes:
    """Same model with the colour of one material parameter replaced (same size)."""
    res = NxRes(model)
    fmdl = res.u64(0x28)
    first, count = res.u64(fmdl + 0x38), res.u16(fmdl + 0x6C)
    for i in range(count):
        material = first + 0xB0 * i  # FMAT: name @0x08, parameter values @0x58
        if res.ptr_string(material + 8) != constant.material:
            continue
        at = res.u64(material + 0x58) + constant.offset
        found = struct.unpack_from("<3f", res.data, at)
        if any(abs(a - b) > 0.001 for a, b in zip(found, constant.original)):
            break
        struct.pack_into("<3f", res.data, at, *linear(colour))
        return bytes(res.data)
    raise ValueError(f"{constant.model}: unexpected material {constant.material} (another version of the game?)")


# ---- effects --------------------------------------------------------------------------------------------------------

def effect_file(name: str) -> str:
    return f"Effect/{name}.Nin_Ounce_NVN2.vsetb.byml.zs"


def _write_effects(romfs: Path, out_romfs: Path, codec, colours) -> None:
    files: dict[str, bytearray] = {}
    for part_name, target in colours.items():
        for name, patterns in PARTS[part_name].effects:
            if name not in files:
                files[name] = bytearray(codec.decompress(romfs / effect_file(name)))
            at = files[name].find(b"BFFH")
            if at < 0 or not vfx.recolour(memoryview(files[name])[at:], patterns, linear(target)):
                raise ValueError(f"{part_name}: no colour of this effect found (another version of the game?)")
    for name, data in files.items():
        _save(out_romfs / effect_file(name), bytes(data), codec)


# ---- interface ------------------------------------------------------------------------------------------------------

def _write_ui(romfs: Path, out_romfs: Path, codec, colours) -> None:
    wanted = [(name, PARTS[name], target) for name, target in colours.items() if PARTS[name].ui]
    if not wanted:
        return
    res = NxRes(codec.decompress(romfs / UI_TEXTURES))
    found = bntx.textures(res)
    for part_name, part, target in wanted:
        if any(t not in found for t in part.ui):
            raise ValueError(f"{part_name}: interface texture missing (another version of the game?)")
        images = [Image(res, found[t]) for t in part.ui]
        total, count = images[0].reference(part)
        if not count:
            raise ValueError(f"{part_name}: no pixel of this part found (another version of the game?)")
        for image in images:
            image.apply([(part, target, total / count)])
    # a quarter of a gigabyte: a lighter compression than the small files
    _save(out_romfs / UI_TEXTURES, bytes(res.data), codec, 6)


# ---- mod files ------------------------------------------------------------------------------------------------------

def write(romfs: Path, out_romfs: Path, codec, restbl, colours: dict[str, tuple[int, int, int]]) -> list[str]:
    """Write the recoloured textures and the models that change with them. Returns report lines."""
    if not colours:
        return []
    images: dict[str, Image] = {}
    edits: dict[str, list] = {}
    link_models: dict = {}  # preview3d draws of Link's models, read once for the regions
    for part_name, target in colours.items():
        part = PARTS[part_name]
        where = region_masks(romfs, codec, part, link_models)
        total, count = 0.0, 0
        for name in part.textures:
            if name not in images:
                images[name] = Image(codec.decompress(romfs / "Tex" / f"{name}.bntx.zs"))
            luma, pixels = images[name].reference(part, where.get(name))
            total, count = total + luma, count + pixels
        if part.textures and not count:
            raise ValueError(f"{part_name}: no pixel of this part found (another version of the game?)")
        for name in part.textures:
            edits.setdefault(name, []).append((part, target, total / count, where.get(name)))
    _write_effects(romfs, out_romfs, codec, colours)
    _write_ui(romfs, out_romfs, codec, colours)
    renamed = {}
    for name, image in images.items():
        new_name = PRIVATE_TEXTURES.get(name, name)
        image.apply(edits[name])
        _save(out_romfs / "Tex" / f"{new_name}.bntx.zs", bytes(image.res.data), codec)
        if new_name != name:
            renamed[name] = new_name
            restbl.set(f"Tex/{new_name}.bntx", restbl.get(f"Tex/{name}.bntx"))
    models: dict[str, bytes] = {}

    def model(name: str) -> bytes:
        if name not in models:
            rel = Path("Model") / model_file(name)
            source = out_romfs / rel if (out_romfs / rel).is_file() else romfs / rel
            models[name] = codec.decompress(source)
        return models[name]

    for name in PRIVATE_MODELS if renamed else ():
        raw = model(name)
        for old, new in renamed.items():
            raw = raw.replace(old.encode() + b"\0", new.encode() + b"\0")
        models[name] = raw
    for part_name, target in colours.items():
        for constant in PARTS[part_name].constants:
            models[constant.model] = set_constant(model(constant.model), constant, target)
    for name, raw in models.items():
        _save(out_romfs / "Model" / model_file(name), raw, codec)
    return [f"Colours: {', '.join(f'{n} #{bytes(c).hex().upper()}' for n, c in colours.items())}"]


def _save(path: Path, data: bytes, codec, level: int = 16) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(codec.compress(path.name, data, level))
