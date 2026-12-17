"""Chests that show their contents (setting `chest_appearance` = contents, "CSMC").

| Look    | Contents                          | Chest                                                   |
|---------|-----------------------------------|---------------------------------------------------------|
| junk    | everything else                   | small, the game's own                                   |
| heart   | Piece of Heart, Heart Container   | small, very pale pink, red straps, a heart              |
| key     | small key                         | small, light grey, black straps, a key                  |
| boss    | boss key                          | the game's boss key chest                               |
| major   | major item                        | big, yellow straps, a Triforce                          |
| ap      | another player's item             | small, the Archipelago colours and logo                 |

The painted looks are built from the player's RomFS at mod build time (no game file in the repository). Per look, a
copy of the chest's model project (`Obj_TBox_A` -> `Obj_TBox_<letter>`, the pot_tint way) with its own textures: the
grey texels of the albedo (the metal) and the others (the wood) take the look's colours and keep the game's shading;
the front ring is replaced by the emblem, a flat extruded shape on the ring's bone (it swings with the lid like the
ring did), coloured by solid squares painted in a part of the atlas no other shape uses.

Each painted chest and the plain one have two colours the player may change (cosmetics.PARTS `chest_<look>_wood` /
`chest_<look>_straps`, the app's Chests tab). The plain chest is only repainted when one of its colours is set; the
boss key chest has its own textures and is never repainted. Ice trap chests keep the game's look.

Painting needs numpy and astc_encoder (like the cosmetic colours).
"""

from __future__ import annotations

import math
import re
import struct
from dataclasses import dataclass

from .formats import bntx
from .formats.nx_res import NxRes

# patch field of a chest's look (patch.chest_changes), read by the builder and tools.verify
LOOK = "__chest_look"
JUNK, HEART, KEY, BOSS, MAJOR, AP = "junk", "heart", "key", "boss", "major", "ap"
MAJOR_SMALL = "major_small"  # a major item in a chest that cannot grow (the Lens of Truth's)
# the big versions of the other looks, for a chest that cannot shrink (KEPT)
BIG = {JUNK: "junk_big", HEART: "heart_big", KEY: "key_big", MAJOR: MAJOR, AP: "ap_big"}


def base_look(look: str) -> str:
    """The look a size variant shows (its colours and emblem)."""
    return MAJOR if look == MAJOR_SMALL else look.removesuffix("_big")

# chests that keep their own actor, whatever they hold: only their model changes (the big one, in the look's colours).
# The Forest Temple boss key chest (Obj_TBox_A_03_NoBake, on the wall of the twisted corridor) turns with its room only
# with its own actor's components: swapped for another chest type it stayed in place (reported 2026-12-07).
KEPT = frozenset({5306318520835485827})

# items that are major without being needed by the logic
UPGRADES = ("Item_Wallet_", "Item_Quiver_", "Item_BulletBag_", "Item_NutBag_", "Item_StickBag_", "Item_FaroreWind",
            "Item_NayruLove", "Item_Sword_Biggoron", "Item_FairyBless_DefenseDouble")
HEARTS = ("Obj_Heart_Piece", "Obj_Heart_Container")


def look_of(item: str, progression: bool, key_kind: str | None) -> str:
    """The look of a chest holding this item. key_kind: keys.parse_item's kind ("small" / "boss") or None."""
    if key_kind:
        return KEY if key_kind == "small" else BOSS
    if item in HEARTS:
        return HEART
    if item != "Obj_Token_Gold" and (progression or item.startswith(UPGRADES)):
        return MAJOR
    return JUNK


@dataclass(frozen=True)
class Skin:
    letter: str  # model project Obj_TBox_<letter>, textures Mt_Obj_TBox_<letter>_0<size>_*
    size: int  # base chest Obj_TBox_A_0<size>
    wood: tuple[int, int, int] | None  # None: kept
    metal: tuple[int, int, int] | None


SKINS = {
    JUNK: Skin("J", 1, None, None),  # only with a colour of the player's: the ring stays
    HEART: Skin("H", 1, (238, 190, 204), (184, 52, 66)),
    KEY: Skin("K", 1, (192, 195, 200), (34, 34, 38)),
    MAJOR: Skin("T", 2, None, (228, 182, 44)),
    MAJOR_SMALL: Skin("M", 1, None, (228, 182, 44)),
    AP: Skin("P", 1, (112, 120, 184), (202, 148, 194)),
}
SIZES = {BOSS: 3, **{look: skin.size for look, skin in SKINS.items() if look != MAJOR_SMALL}}
SKINS.update({BIG[look]: Skin(letter, 2, SKINS[look].wood, SKINS[look].metal)
              for look, letter in ((JUNK, "B"), (HEART, "C"), (KEY, "D"), (AP, "E"))})

# the maps' chests (not the treasure chest game's Obj_HrlCity_Shop_TBox_*), and the builder's conditional copies
CHEST_ACTOR = re.compile(r"^(Obj_TBox_(GlassTruth_)?A_0[12346](_NoBake)?(_memo\d+)?|Obj_OoTRR_TBox(C|3)_.+)$")


def is_chest(actor: str) -> bool:
    return bool(CHEST_ACTOR.match(actor))


def size_of(actor: str) -> int:
    """1 small, 2 big, 3 boss key chest."""
    found = re.search(r"_A_0([123])(_NoBake)?(_memo\d+)?$", actor)
    return int(found[1]) if found else 1  # A_04, A_06 and their copies are small


def resized(actor: str, look: str) -> str:
    """The chest actor of the look's size for a chest of the map: itself when it already has that size, or is a
    Lens of Truth chest (only a small one exists), else the plain chest of that size, `_NoBake` kept. An ice trap
    chest (A_04) holds no item: always replaced."""
    if not actor.startswith("Obj_TBox_A_04") and ("GlassTruth" in actor or size_of(actor) == SIZES[look]):
        return actor
    return f"Obj_TBox_A_0{SIZES[look]}" + ("_NoBake" if actor.endswith("_NoBake") else "")


def skin_for(actor: str, look: str, colours: dict | None = None, kept: bool = False) -> str | None:
    """The painted look (SKINS key) of a chest actor of its final size, None for the game's own. kept (KEPT): the
    big model of the look on the chest's own actor; a boss key stays the boss key chest."""
    if kept:
        return BIG.get(look)
    if look not in SKINS or (look == JUNK and palette(look, colours) == (None, None)):
        return None
    return MAJOR_SMALL if look == MAJOR and size_of(actor) != SKINS[MAJOR].size else look


def skinned_actor(actor: str, look: str) -> str:
    return f"{actor}_Csmc{SKINS[look].letter}"


def project(look: str) -> str:
    return f"Obj_TBox_{SKINS[look].letter}"


def model_name(look: str) -> str:
    return f"Obj_TBox_A_0{SKINS[look].size}"


def model_file(look: str, vanilla: bool = False) -> str:
    return f"Model/{'Obj_TBox_A' if vanilla else project(look)}.{model_name(look)}.bfres"


def anim_file(look: str, vanilla: bool = False) -> str:
    return f"Model/{'Obj_TBox_A' if vanilla else project(look)}.anim.bfres"


TEXTURE_KINDS = ("Alb", "Nrm", "Rgh", "AO", "Mtl")


def texture_name(look: str, kind: str, vanilla: bool = False) -> str:
    size = SKINS[look].size
    # the big chest's textures have variants (.00 / .01, picked by a model animation the copy leaves out)
    variant = ".00" if size == 2 and kind in ("Alb", "Nrm", "Rgh") else ""
    return f"Mt_Obj_TBox_{'A' if vanilla else SKINS[look].letter}_0{size}_{kind}{variant}"


# the looks whose colours can be changed, as the app names them
COLOURED = {JUNK: "Junk", HEART: "Heart", KEY: "Small key", MAJOR: "Major", AP: "Archipelago"}


def colour_part(look: str, surface: str) -> str:
    """cosmetics.PARTS key of a chest colour. surface: "wood" or "straps"."""
    return f"chest_{base_look(look)}_{surface}"


def palette(look: str, colours: dict | None = None):
    """(wood, straps) colours of a look, the player's choices over the defaults; None: the game's."""
    skin, colours = SKINS[look], colours or {}
    return (colours.get(colour_part(look, "wood"), skin.wood), colours.get(colour_part(look, "straps"), skin.metal))


def unskinned(actor: str) -> str:
    return re.sub(r"_Csmc[A-Z]$", "", actor)


def missing_library() -> str | None:
    """The library painting needs that is not installed, if any."""
    try:
        import astc_encoder  # noqa: F401
        import numpy  # noqa: F401
    except ImportError as exc:
        return exc.name
    return None


def romfs_files() -> set[str]:
    """The RomFS files the painted chests read outside the actor packs (a Longshot RomFS cache must keep them)."""
    files = set()
    for look in SKINS:
        files.add(f"{model_file(look, True)}.zs")
        files.add(f"{anim_file(look, True)}.zs")
        files.update(f"Tex/{texture_name(look, kind, True)}.bntx.zs" for kind in TEXTURE_KINDS)
    return files


# ---- emblems --------------------------------------------------------------------------------------------------------
# A part: (outline points anticlockwise in the XY plane, centre, colour index). Metres, around (0, 0).

# squares of the albedo atlas no shape but the ring uses (u0, v0, u1, v1), per chest size
FREE = {1: (0.640, 0.004, 0.762, 0.125), 2: (0.144, 0.644, 0.211, 0.711)}
# per chest size: emblem height on the chest (y), its width, depth of its back and front faces
PLACE = {1: (0.335, 0.27, 0.290, 0.356), 2: (0.615, 0.46, 0.520, 0.610)}


def _circle(x: float, y: float, r: float, n: int = 20):
    return [(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def _rect(x0: float, y0: float, x1: float, y1: float):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _offset(points, d: float):
    """The outline moved outward by d (mitred)."""
    out = []
    n = len(points)
    for i, (x, y) in enumerate(points):
        normals = []
        for a, b in ((points[i - 1], (x, y)), ((x, y), points[(i + 1) % n])):
            ex, ey = b[0] - a[0], b[1] - a[1]
            length = math.hypot(ex, ey) or 1.0
            normals.append((ey / length, -ex / length))
        (ax, ay), (bx, by) = normals
        scale = d / max(1 + ax * bx + ay * by, 0.5)
        out.append((x + (ax + bx) * scale, y + (ay + by) * scale))
    return out


def _heart():
    points = []
    for i in range(40):
        t = 2 * math.pi * i / 40
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        points.append((x / 34, (y + 2.5) / 34))
    return points[::-1]  # anticlockwise


def emblem(look: str):
    """(back parts, front parts, colours): the back is the dark rim, the front sits a little further out."""
    look = base_look(look)
    if look == JUNK:  # the ring stays
        return [], [], []
    if look == HEART:
        shape = _heart()
        parts = [(shape, (0.0, 0.0), 1)]
        return [(_offset(shape, 0.07), (0.0, 0.0), 0)], parts, [(96, 16, 30), (236, 40, 76)]
    if look == KEY:  # a round bow above, the shaft down, two teeth
        parts = []
        for i in range(14):
            a, b = 2 * math.pi * i / 14, 2 * math.pi * (i + 1) / 14
            quad = [(r * math.cos(t), 0.24 + r * math.sin(t)) for r, t in ((0.11, a), (0.25, a), (0.25, b), (0.11, b))]
            parts.append((quad, (0.18 * math.cos((a + b) / 2), 0.24 + 0.18 * math.sin((a + b) / 2)), 1))
        for x0, y0, x1, y1 in ((-0.065, -0.50, 0.065, 0.02), (0.065, -0.50, 0.25, -0.39), (0.065, -0.30, 0.20, -0.19)):
            parts.append((_rect(x0, y0, x1, y1), ((x0 + x1) / 2, (y0 + y1) / 2), 1))
        rim = [(_offset(p, 0.06), c, 0) for p, c, _ in parts]
        return rim, parts, [(18, 18, 22), (236, 238, 244)]
    if look in (MAJOR, MAJOR_SMALL):
        h = 0.433  # half the height of a triangle of side 1
        big = [(-0.5, -h), (0.5, -h), (0.0, h)]
        parts = []
        for cx, cy in ((-0.25, -h / 2), (0.25, -h / 2), (0.0, h / 2)):
            tri = [(cx - 0.25, cy - h / 2), (cx + 0.25, cy - h / 2), (cx, cy + h / 2)]
            centre = (cx, cy - h / 6)
            parts.append(([(centre[0] + (x - centre[0]) * 0.92, centre[1] + (y - centre[1]) * 0.92) for x, y in tri],
                          centre, 1))
        return [(_offset(big, 0.06), (0.0, -h / 3), 0)], parts, [(92, 60, 6), (255, 216, 62)]
    if look == AP:  # the logo's six discs (tools.make_ap_model's colours)
        colours = [(201, 118, 130), (238, 227, 145), (117, 194, 117), (118, 126, 189), (202, 148, 194),
                   (217, 160, 125)]  # red, yellow, green, blue, pink, orange
        angles = {0: 90, 2: 30, 5: -30, 3: -90, 4: -150, 1: 150}
        parts, rim = [], []
        for i, angle in angles.items():
            x, y = 0.33 * math.cos(math.radians(angle)), 0.33 * math.sin(math.radians(angle))
            parts.append((_circle(x, y, 0.158), (x, y), i + 1))
            rim.append((_circle(x, y, 0.205), (x, y), 0))
        return rim, parts, [(36, 32, 60), *colours]
    raise ValueError(f"no emblem for {look}")


def emblem_mesh(look: str, to_bone):
    """(vertex bytes, u16 index bytes, lo, hi, radius) in the ring's bone space. to_bone: the inverse of the bone's
    bind matrix (4x4)."""
    import numpy as np

    size = SKINS[look].size
    y_at, width, z_back, z_front = PLACE[size]
    back, front, colours = emblem(look)
    u0, v0, u1, v1 = FREE[size]
    pos, nrm, tan, uv, tris = [], [], [], [], []

    def vertex(p, n, colour):
        pos.append(p)
        nrm.append(n)
        tan.append((1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0))
        uv.append((u0 + (colour + 0.5) / len(colours) * (u1 - u0), (v0 + v1) / 2))
        return len(pos) - 1

    def extrude(points, centre, colour, z):
        def at(p, depth):
            return (p[0] * width, y_at + p[1] * width, depth)

        middle = vertex(at(centre, z), (0.0, 0.0, 1.0), colour)
        cap = [vertex(at(p, z), (0.0, 0.0, 1.0), colour) for p in points]
        for i in range(len(points)):
            a, b = points[i], points[(i + 1) % len(points)]
            tris.append((middle, cap[i], cap[(i + 1) % len(points)]))
            ex, ey = b[0] - a[0], b[1] - a[1]
            length = math.hypot(ex, ey) or 1.0
            n = (ey / length, -ex / length, 0.0)
            q = [vertex(at(a, z_back), n, colour), vertex(at(b, z_back), n, colour), vertex(at(b, z), n, colour),
                 vertex(at(a, z), n, colour)]
            tris.extend([(q[0], q[1], q[2]), (q[0], q[2], q[3])])

    # the outline's colour is darker: its face sits behind the coloured one
    for points, centre, colour in back:
        extrude(points, centre, colour, z_front - 0.012)
    for points, centre, colour in front:
        extrude(points, centre, colour, z_front)

    m = np.asarray(to_bone, np.float64)
    pos = np.asarray(pos) @ m[:3, :3].T + m[:3, 3]
    nrm = np.asarray(nrm) @ m[:3, :3].T
    tan = np.asarray(tan) @ m[:3, :3].T
    n = len(pos)

    def snorm10(v):
        q = np.clip(np.round(v * 511), -511, 511).astype(np.int64) & 0x3FF
        return (q[:, 0] | (q[:, 1] << 10) | (q[:, 2] << 20) | (1 << 30)).astype(np.uint32)

    out = np.zeros((n, STRIDE), np.uint8)
    out[:, 0:8] = np.concatenate([pos, np.ones((n, 1))], 1).astype(np.float16).view(np.uint8).reshape(n, 8)
    out[:, 8:12] = snorm10(nrm).view(np.uint8).reshape(n, 4)
    out[:, 12:16] = snorm10(tan).view(np.uint8).reshape(n, 4)
    out[:, 16:20] = np.round(np.asarray(uv) * 65535).astype(np.uint16).view(np.uint8).reshape(n, 4)
    lo, hi = pos.min(0), pos.max(0)
    radius = float(np.linalg.norm(pos - (lo + hi) / 2, axis=1).max())
    return (out.tobytes(), np.asarray(tris, "<u2").tobytes(), tuple(map(float, lo)), tuple(map(float, hi)), radius)


# ---- model ----------------------------------------------------------------------------------------------------------

STRIDE = 20
VERTEX_LAYOUT = [("_p0", 0x1505, 0), ("_n0", 0x0E02, 8), ("_t0", 0x0E02, 12), ("_u0", 0x1201, 16)]
RING = "Ring_01__"


def _ring(res: NxRes) -> tuple[int, int]:
    """(vertex buffer, shape) offsets of the front ring."""
    model = res.u64(0x28)
    shapes = res.u64(model + 0x28)
    for i in range(struct.unpack_from("<HHH", res.data, model + 0x68)[1]):
        shape = shapes + 0x60 * i
        if res.ptr_string(shape + 8).startswith(RING):
            vb = res.u64(shape + 0x10)
            attribs = res.u64(vb + 8)
            layout = [(res.ptr_string(attribs + 16 * k), res.u16(attribs + 16 * k + 8), res.u16(attribs + 16 * k + 12))
                      for k in range(res.data[vb + 0x4C])]
            if layout != VERTEX_LAYOUT or res.u32(res.u64(vb + 0x38)) != STRIDE or res.data[shape + 0x5A] != 0:
                raise ValueError(f"chest ring: unexpected vertex layout {layout}")
            return vb, shape
    raise ValueError("chest ring not found")


def build_model(donor: bytes, look: str) -> bytes:
    """The chest's BFRES under the look's project name and textures, its front ring replaced by the emblem."""
    import numpy as np

    from . import preview3d

    res = NxRes(donor)
    if base_look(look) != JUNK:
        _replace_ring(res, look)
    names = {texture_name(look, kind, vanilla=True) for kind in TEXTURE_KINDS}
    full = f"Obj_TBox_A.{model_name(look)}"
    if full not in res.rename("Obj_TBox_A.", f"{project(look)}.", only=lambda s: s == full):
        raise ValueError(f"{full}: model name not found")
    size = SKINS[look].size
    renamed = res.rename(f"Mt_Obj_TBox_A_0{size}", f"Mt_{project(look)}_0{size}", only=lambda s: s in names)
    if texture_name(look, "Alb", vanilla=True) not in renamed:
        raise ValueError(f"{full}: albedo texture not found")
    return bytes(res.data)


def _replace_ring(res: NxRes, look: str) -> None:
    import numpy as np

    from . import preview3d

    vb, shape = _ring(res)
    bone = preview3d._bones(res, res.u64(res.u64(0x28) + 0x18))[res.u16(shape + 0x54)]
    vtx, idx, lo, hi, radius = emblem_mesh(look, np.linalg.inv(np.asarray(bone, np.float64)))
    count = len(idx) // 2
    pool = res.u64(0xB0)
    pool_size, pool_start = res.u32(pool + 4), res.u64(pool + 8)
    vtx_at = pool_size
    idx_at = vtx_at + (-(-len(vtx) // 0x1000)) * 0x1000
    grow = (-(-(idx_at + len(idx) - pool_size) // 0x1000)) * 0x1000
    res.insert(pool_start + pool_size, grow)
    res.put("I", pool + 4, pool_size + grow)
    res.data[pool_start + vtx_at:pool_start + vtx_at + len(vtx)] = vtx
    res.data[pool_start + idx_at:pool_start + idx_at + len(idx)] = idx
    res.put("I", vb + 0x48, vtx_at)
    res.put("I", vb + 0x50, len(vtx) // STRIDE)
    res.put("I", res.u64(vb + 0x30), len(vtx))
    centre = tuple((a + b) / 2 for a, b in zip(lo, hi))
    extent = tuple((b - a) / 2 for a, b in zip(lo, hi))
    meshes, lods = res.u64(shape + 0x18), res.data[shape + 0x5B]
    for i in range(lods):
        mesh = meshes + 0x38 * i
        if res.u32(mesh + 0x24) != 3 or res.u32(mesh + 0x28) != 1 or res.u16(mesh + 0x34) != 1:
            raise ValueError(f"chest ring: LOD {i} is not one u16 triangle list")
        res.put("IIIII", mesh + 0x20, idx_at, 3, 1, count, 0)
        res.put("II", res.u64(mesh), 0, count)
        res.put("I", res.u64(mesh + 0x18), len(idx))
    bounds = res.u64(shape + 0x38)
    for i in range(lods * 2):
        res.put("6f", bounds + 24 * i, *centre, *extent)
    res.put("4f", res.u64(shape + 0x40), *centre, radius)


# ---- textures -------------------------------------------------------------------------------------------------------

def _paint_colour(rgb, wood, straps):
    """(h, w, 3) float albedo pixels in these colours (None: kept): straps = the grey texels, wood = the others;
    each keeps the game's light and dark around the part's mean."""
    import numpy as np

    top = rgb.max(-1)
    saturation = (top - rgb.min(-1)) / np.maximum(top, 1)
    metal = np.clip((0.40 - saturation) / 0.15, 0, 1)[..., None]
    luma = rgb @ np.array((0.299, 0.587, 0.114), np.float32)
    out = rgb.copy()
    for colour, weight in ((wood, 1 - metal), (straps, metal)):
        if colour is None:
            continue
        flat = weight[..., 0] > 0.5
        mean = float(luma[flat].mean()) if flat.any() else 128.0
        ratio = (luma / max(mean, 1.0))[..., None]
        painted = np.clip(np.asarray(colour, np.float32) * (1 + (ratio - 1) * 0.6), 0, 255)
        out = out * (1 - weight) + painted * weight
    return out


def albedo_pixels(rgba, look: str, colours: dict | None, u_size: int, v_size: int):
    """The albedo of a mip (h, w, 4) in the look's colours, with the emblem's colour stripes painted in its square."""
    import numpy as np

    rgba = rgba.copy()
    wood, straps = palette(look, colours)
    rgba[..., :3] = np.rint(_paint_colour(rgba[..., :3].astype(np.float32), wood, straps)).astype(np.uint8)
    stripes = emblem(look)[2]
    if stripes:
        x0, x1, y0, y1 = _square(look, u_size, v_size)
        u0, _, u1, _ = FREE[SKINS[look].size]
        for x in range(x0, x1):
            stripe = int(((x + 0.5) / u_size - u0) / (u1 - u0) * len(stripes))
            rgba[y0:y1, x] = (*stripes[min(max(stripe, 0), len(stripes) - 1)], 255)
    return rgba


def _square(look: str, width: int, height: int) -> tuple[int, int, int, int]:
    """Texels (x0, x1, y0, y1) of the emblem's square in a mip."""
    u0, v0, u1, v1 = FREE[SKINS[look].size]
    x0, y0 = int(u0 * width), int(v0 * height)
    return (x0, min(max(int(math.ceil(u1 * width)), x0 + 1), width),
            y0, min(max(int(math.ceil(v1 * height)), y0 + 1), height))


def build_texture(donor: bytes, look: str, kind: str, colours: dict | None = None) -> bytes:
    """One of the chest's textures: renamed, the albedo recoloured, and the emblem's square painted (colour stripes,
    flat normal, plain roughness, no metal, no occlusion)."""
    import numpy as np

    from .cosmetics import Image

    size = SKINS[look].size
    res = NxRes(donor)
    res.rename(f"Mt_Obj_TBox_A_0{size}", f"Mt_{project(look)}_0{size}")
    image = Image(res)
    stamped = base_look(look) != JUNK  # the emblem's square; the plain chest has none
    u0, v0, u1, v1 = FREE[size]
    for mip in image.tex.mips:
        if kind != "Alb" and not stamped:
            break
        where = image.offsets(mip)
        blocks = image.data[where]
        if image.kind == bntx.BC4:  # roughness, occlusion, metal: one value per block
            bw, bh = image.tex.block
            x0, x1 = int(u0 * mip.width) // bw, -(-int(math.ceil(u1 * mip.width)) // bw)
            y0, y1 = int(v0 * mip.height) // bh, -(-int(math.ceil(v1 * mip.height)) // bh)
            value = {"Rgh": 150, "AO": 255, "Mtl": 0}[kind]
            square = np.zeros((mip.blocks_y, mip.blocks_x), bool)
            square[y0:y1, x0:x1] = True
            new = blocks.copy()
            new[square.ravel()] = np.array([value, value, 0, 0, 0, 0, 0, 0], np.uint8)
            image.data[where] = new
            continue
        if image.kind not in bntx.ASTC:
            raise ValueError(f"chest {kind} texture: unexpected format {image.tex.format:#06x}")
        rgba = image.pixels(mip, blocks)
        if kind == "Alb":
            rgba = albedo_pixels(rgba, look, colours, mip.width, mip.height)
        else:
            rgba = rgba.copy()
            x0, x1, y0, y1 = _square(look, mip.width, mip.height)
            rgba[y0:y1, x0:x1] = (128, 128, 255, 128)  # flat normal: X in red, Y in alpha
        from astc_encoder import ASTCImage, ASTCType
        context, swizzle = image._astc()
        picture = ASTCImage(ASTCType.U8, mip.width, mip.height, 1, rgba.tobytes())
        image.data[where] = np.frombuffer(context.compress(picture, swizzle), np.uint8).reshape(blocks.shape)
    return bytes(res.data)


# ---- preview --------------------------------------------------------------------------------------------------------

class Preview:
    """The five chests side by side with the player's colours (the app's Chests tab). Models and textures are read
    once; nothing is encoded."""

    def __init__(self, romfs, codec) -> None:
        self.romfs, self.codec = romfs, codec
        self.models: dict = {}
        self.textures: dict = {}

    def _read(self, rel: str) -> bytes:
        return self.codec.decompress(self.romfs / f"{rel}.zs")

    def _draws(self, look: str):
        if look not in self.models:
            from . import preview3d
            self.models[look] = preview3d.load_model(build_model(self._read(model_file(look, True)), look))
        return self.models[look]

    def _albedo(self, look: str):
        """The game's albedo of the look's size, at most 512 wide."""
        size = SKINS[look].size
        if size not in self.textures:
            from .cosmetics import Image
            image = Image(self._read(f"Tex/{texture_name(look, 'Alb', True)}.bntx"))
            mip = next((m for m in image.tex.mips if m.width <= 512), image.tex.mips[-1])
            self.textures[size] = image.pixels(mip, image.data[image.offsets(mip)]).copy()
        return self.textures[size]

    def render(self, colours: dict, width: int, height: int):
        """(height, width, 4) uint8: the chests of COLOURED, left to right."""
        import numpy as np

        from . import preview3d

        out = np.zeros((height, width, 4), np.uint8)
        each = width // len(COLOURED)
        for i, look in enumerate(COLOURED):
            raw = self._albedo(look)
            albedo = albedo_pixels(raw, look, colours, raw.shape[1], raw.shape[0])
            draws = self._draws(look)
            picture = preview3d.rasterise(draws, {d.texture: albedo for d in draws}, 22, each * 2, height * 2, 1)
            out[:, i * each:(i + 1) * each] = preview3d.shrink(picture, 2)
        return out
