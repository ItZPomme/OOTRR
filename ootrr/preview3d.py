"""3D preview of Link with the cosmetic colours (the desktop app's Colours tab).

Reads Link's model (`Model/Player_Adult` or `Player_Child`) and its albedo textures from the RomFS, recolours the
textures the way `cosmetics` does (on decoded pixels of a small mipmap), and draws the bind pose with a small
software rasteriser (numpy: z-buffer, interpolated UVs and normals, one light). Nothing is written.

Vertices of smooth-skinned shapes (skin count > 1) are stored in model space; those of rigid shapes (skin count 1:
the eyes) in their bone's space, placed with the skeleton's bind pose. The shapes the game hides on Link
(`HIDDEN`) are left out. BC7 textures (hair, the child's face) are not decoded: a plain colour stands in.

Skeleton (FSKL @u64(fmdl + 0x18)): bones @+0x10 (0x58 each: name, u16 parent @+0x22, u32 flags @+0x2C, bit 12 =
Euler rotation, scale @+0x30, rotation @+0x3C (4 floats), translation @+0x4C), u16 bone count @+0x38. A rigid
shape's bones: u16 list @FSHP+0x20, u16 count @+0x58 (the eyes: Eyeball_L, Eyeball_R), picked per vertex by `_i0`.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from pathlib import Path

from . import cosmetics
from .formats import bntx
from .formats.nx_res import NxRes

MODELS = {"adult": "Player_Adult", "child": "Player_Child"}
# shapes the game does not show with the Kokiri Tunic (other boots and gloves' parts, alternate eyelids)
HIDDEN = ("Boots_Far_", "Boots_Metal_", "Glove_Arm_Metal_", "Eye_Outer", "EyeShadow", "Eyelid_U__Mt_Face_Eyelid")
PLAIN = {"Mt_Hairs_Player_Adult_Alb": (196, 150, 74), "Player_Child_Hairs_Alb": (214, 170, 84),
         "Player_Child_Face_Alb": (236, 192, 160)}  # textures not decoded (BC7) or absent
# the eyeball's texture is only the iris: the game's shader shrinks it in the white (scale guessed from screenshots)
IRIS = {"Eye_Inner_Iris_CmnTex_Chara_Eye_Alb": 2.4}
SCLERA = (236, 234, 228)
TEXTURE_SIZE = 256  # the mipmap read: the first at most this wide
LIGHT = (-0.45, 0.55, 0.70)


def romfs_files() -> set[str]:
    """The files the preview reads (kept from a Longshot install, see longshot_profile.extra_assets)."""
    return {f"Model/{m}.{m}.bfres.zs" for m in MODELS.values()} | {f"Tex/{t}.bntx.zs" for t in TEXTURES}


# albedo textures of both models (python -m ootrr.preview3d --list ROMFS prints them)
TEXTURES = (
    "Angin_Tile_A_Alb", "Angin_Tile_A_Dark_Alb", "Eye_Inner_Iris_CmnTex_Chara_Eye_Alb", "Eyebrow_CmnTex_Chara_Alb",
    "Eyelash_CmnTex_Chara_Alb", "Mt_Angin_Acs_Player_Adult_Alb", "Mt_Boots_Player_Adult_Alb",
    "Mt_Cloth_Parts_Player_Child_Alb", "Mt_Face_Player_Adult_Alb", "Mt_Feather_Player_Adult_Alb",
    "Mt_Feather_Player_Child_Alb", "Mt_Glove_Player_Adult_Alb", "Mt_Hand_Player_Adult_Alb", "Mt_Inner_Player_Adult_Alb",
    "Mt_Leater_Upper_Player_Adult_Alb", "Mt_Leather_Player_Child_Alb", "Mt_PantsParts_Player_Child_Alb",
    "Mt_Vest_Player_Adult_Alb", "Mt_Vest_Player_Child_Alb", "Player_Child_Eyelashes_01_Alb",
    "Player_Child_Eyelashes_02_Alb", "Player_Child_Eyeshadow_01_Alb", "Player_Child_Skin_Alb",
    "Teeth_CmnTex_Chara_Teeth_Alb", "Teeth_Child_CmnTex_Chara_Teeth_Alb")


@dataclass
class Draw:
    positions: object  # (n, 3) float32, model space
    normals: object  # (n, 3)
    uvs: object  # (n, 2)
    triangles: object  # (m, 3) int64
    texture: str
    shape: str = ""


# ---- model ----------------------------------------------------------------------------------------------------------

def _attribute(raw, fmt: int, offset: int, width: int):
    """(n, width) floats of a vertex attribute."""
    import numpy as np
    n = len(raw)
    kind, num = fmt >> 8, fmt & 0xFF
    if kind == 0x18 and num == 5:  # 32_32_32 float
        return raw[:, offset:offset + 12].copy().view("<f4")[:, :width]
    if kind == 0x15 and num == 5:  # 16_16_16_16 float
        return raw[:, offset:offset + 8].copy().view("<f2").astype(np.float32)[:, :width]
    if kind == 0x12:  # 16_16
        word = raw[:, offset:offset + 4].copy()
        if num == 5:
            return word.view("<f2").astype(np.float32)
        if num == 2:
            return word.view("<i2").astype(np.float32) / 32767
        return word.view("<u2").astype(np.float32) / 65535
    if kind == 0x0E:  # 10_10_10_2 snorm
        v = raw[:, offset:offset + 4].copy().view("<u4")[:, 0].astype(np.int64)
        out = np.stack([(v >> s) & 0x3FF for s in (0, 10, 20)], 1)
        return (np.where(out >= 512, out - 1024, out) / 511).astype(np.float32)
    if kind == 0x0B:  # 8_8_8_8 unorm
        return raw[:, offset:offset + 4].astype(np.float32)[:, :width] / 255
    raise ValueError(f"vertex format {fmt:#06x}")


def _euler(x: float, y: float, z: float):
    import numpy as np
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return rz @ ry @ rx


def _quaternion(x: float, y: float, z: float, w: float):
    import numpy as np
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _bones(res: NxRes, skeleton: int) -> list:
    """Bind-pose model matrices (4 x 4) of the bones."""
    import numpy as np
    bones, count = res.u64(skeleton + 0x10), res.u16(skeleton + 0x38)
    out = []
    for i in range(count):
        b = bones + 0x58 * i
        parent = res.u16(b + 0x22)
        sx, sy, sz, rx, ry, rz, rw, tx, ty, tz = struct.unpack_from("<10f", res.data, b + 0x30)
        rot = _euler(rx, ry, rz) if res.u32(b + 0x2C) & 0x1000 else _quaternion(rx, ry, rz, rw)
        local = np.eye(4)
        local[:3, :3] = rot * np.array([sx, sy, sz])
        local[:3, 3] = (tx, ty, tz)
        out.append(out[parent] @ local if parent != 0xFFFF and parent < i else local)
    return out


def load(romfs: Path, age: str, codec, hidden: bool = False) -> list[Draw]:
    """The visible shapes of Link's model (`hidden`: every shape), first LOD."""
    name = MODELS[age]
    return load_model(codec.decompress(Path(romfs) / "Model" / f"{name}.{name}.bfres.zs"), hidden)


def load_model(model: bytes, hidden: bool = False) -> list[Draw]:
    """The shapes of a BFRES model that have an albedo texture, first LOD."""
    import numpy as np
    res = NxRes(model)
    fm = res.u64(0x28)
    shapes, mats, skeleton = res.u64(fm + 0x28), res.u64(fm + 0x38), res.u64(fm + 0x18)
    _, n_shape, _ = struct.unpack_from("<HHH", res.data, fm + 0x68)
    pool = res.u64(res.u64(0xB0) + 8)
    bones = None
    draws = []
    for i in range(n_shape):
        sh = shapes + 0x60 * i
        shape_name = res.ptr_string(sh + 8)
        if not hidden and any(h in shape_name for h in HIDDEN):
            continue
        mat = mats + 0xB0 * res.u16(sh + 0x52)
        names = [res.ptr_string(res.u64(mat + 0x20) + 8 * j) for j in range(res.data[mat + 0xA3])]
        texture = next((t for t in names if t.endswith(("_Alb", "_Alb.00"))), None)  # .00: the big chest
        if texture is None:
            continue
        vb = res.u64(sh + 0x10)
        n, stride = res.u32(vb + 0x50), res.u32(res.u64(vb + 0x38))
        at = pool + res.u32(vb + 0x48)
        raw = np.frombuffer(bytes(res.data[at:at + n * stride]), np.uint8).reshape(n, stride)
        attribs = res.u64(vb + 8)
        attr = {res.ptr_string(attribs + 16 * k): (res.u16(attribs + 16 * k + 8), res.u16(attribs + 16 * k + 12))
                for k in range(res.data[vb + 0x4C])}
        pos = _attribute(raw, *attr["_p0"], 3).astype(np.float64)
        nrm = _attribute(raw, *attr["_n0"], 3).astype(np.float64) if "_n0" in attr else None
        uv = _attribute(raw, *attr["_u0"], 2) if "_u0" in attr else np.zeros((n, 2), np.float32)
        skin = res.data[sh + 0x5A]
        if skin <= 1:  # rigid: bone space
            if bones is None:
                bones = _bones(res, skeleton)
            # the shape's bone list (@+0x20, u16); a vertex's index (u8 _i0) picks one, in the same order
            listed = [res.u16(res.u64(sh + 0x20) + 2 * j) for j in range(res.u16(sh + 0x58))]
            listed = listed or [res.u16(sh + 0x54)]  # no list: the shape's own bone (chests)
            if skin == 0 or "_i0" not in attr:
                index = np.full(n, listed[0])
            else:
                values = raw[:, attr["_i0"][1]].astype(np.int64)
                rank = np.searchsorted(np.unique(values), values)
                index = np.array(listed)[np.minimum(rank, len(listed) - 1)]
            world = np.stack([bones[b] for b in index])
            pos = np.einsum("nij,nj->ni", world[:, :3, :3], pos) + world[:, :3, 3]
            if nrm is not None:
                nrm = np.einsum("nij,nj->ni", world[:, :3, :3], nrm)
        meshes = res.u64(sh + 0x18)
        ib, prim, fmt, count, first = struct.unpack_from("<IIIII", res.data, meshes + 0x20)
        if prim != 3:
            continue
        dtype, size = ("<u2", 2) if fmt == 1 else ("<u4", 4)
        tris = np.frombuffer(bytes(res.data[pool + ib:pool + ib + size * count]), dtype).astype(np.int64)
        tris = tris.reshape(-1, 3) + first
        draws.append(Draw(pos.astype(np.float32), None if nrm is None else nrm.astype(np.float32),
                          uv.astype(np.float32), tris, texture, shape_name))
    return draws


def uv_mask(draw: Draw, triangles, size: int = 256, grow: int = 2):
    """(size, size) bool: the texels the given triangles of a draw cover (row = v, column = u, as sampled),
    grown by `grow` texels (seams, mipmaps)."""
    import numpy as np
    mask = np.zeros((size, size), bool)
    uv = (draw.uvs % 1.0) * size
    for t in draw.triangles[triangles]:
        u, v = uv[t, 0], uv[t, 1]
        x0, x1 = int(max(u.min() - 1, 0)), int(min(u.max() + 2, size))
        y0, y1 = int(max(v.min() - 1, 0)), int(min(v.max() + 2, size))
        if x1 <= x0 or y1 <= y0:
            continue
        cx, cy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        area = (u[1] - u[0]) * (v[2] - v[0]) - (u[2] - u[0]) * (v[1] - v[0])
        if abs(area) < 1e-9:
            continue
        w0 = ((u[1] - cx) * (v[2] - cy) - (u[2] - cx) * (v[1] - cy)) / area
        w1 = ((u[2] - cx) * (v[0] - cy) - (u[0] - cx) * (v[2] - cy)) / area
        inside = (w0 >= -0.05) & (w1 >= -0.05) & (1 - w0 - w1 >= -0.05)
        mask[y0:y1, x0:x1] |= inside
    for _ in range(grow):
        grown = mask.copy()
        grown[1:] |= mask[:-1]
        grown[:-1] |= mask[1:]
        grown[:, 1:] |= mask[:, :-1]
        grown[:, :-1] |= mask[:, 1:]
        mask = grown
    return mask


# ---- textures -------------------------------------------------------------------------------------------------------

def _decode_bc1(blocks, alpha_blocks=None):
    """RGBA (n, 16, 4) of BC1 colour blocks (n, 8); BC3 when `alpha_blocks` (n, 8) are given."""
    import numpy as np
    ends = blocks[:, :4].copy().view("<u2")
    c = cosmetics._expand565(ends)  # (n, 2, 3)
    c0, c1 = c[:, 0], c[:, 1]
    four = (ends[:, 0] > ends[:, 1]) | (alpha_blocks is not None)
    palette = np.stack([c0, c1, np.where(four[:, None], (2 * c0 + c1) / 3, (c0 + c1) / 2),
                        np.where(four[:, None], (c0 + 2 * c1) / 3, 0)], 1)
    index = blocks[:, 4:].copy().view("<u4")[:, 0]
    sel = (index[:, None] >> (2 * np.arange(16, dtype=np.uint32))) & 3
    rgb = np.take_along_axis(palette, sel[:, :, None].astype(np.int64).repeat(3, 2), 1)
    alpha = np.where((~four[:, None]) & (sel == 3), 0, 255).astype(np.float32)
    if alpha_blocks is not None:
        a0, a1 = alpha_blocks[:, 0].astype(np.float32), alpha_blocks[:, 1].astype(np.float32)
        bits = np.zeros(len(alpha_blocks), np.uint64)
        for k in range(6):
            bits |= alpha_blocks[:, 2 + k].astype(np.uint64) << np.uint64(8 * k)
        codes = ((bits[:, None] >> (3 * np.arange(16, dtype=np.uint64))) & np.uint64(7)).astype(np.int64)
        steps = np.arange(8)
        eight = np.where(steps[None] == 0, a0[:, None], np.where(steps[None] == 1, a1[:, None],
                         ((8 - steps[None]) * a0[:, None] + (steps[None] - 1) * a1[:, None]) / 7))
        six = np.where(steps[None] == 0, a0[:, None], np.where(steps[None] == 1, a1[:, None],
                       ((6 - steps[None]) * a0[:, None] + (steps[None] - 1) * a1[:, None]) / 5))
        six[:, 6], six[:, 7] = 0, 255
        table = np.where((a0 > a1)[:, None], eight, six)
        alpha = np.take_along_axis(table, codes, 1)
    return np.concatenate([rgb, alpha[:, :, None]], 2)


def texture_pixels(raw: bytes):
    """RGBA float pixels of a small mipmap of a BNTX texture, or None if its format is not decoded."""
    import numpy as np
    try:
        image = cosmetics.Image(raw)
    except ValueError:  # BC7 and other formats bntx does not lay out
        return None
    mips = image.tex.mips
    mip = next((m for m in mips if m.width <= TEXTURE_SIZE), mips[-1])
    blocks = image.data[image.offsets(mip)]
    if image.kind in bntx.ASTC:
        return image.pixels(mip, blocks).astype(np.float32)
    if image.kind == bntx.BC1:
        px = _decode_bc1(blocks)
    elif image.kind == bntx.BC3:
        px = _decode_bc1(blocks[:, 8:], blocks[:, :8])
    else:
        return None
    w, h = image.tex.block
    px = px.reshape(mip.blocks_y, mip.blocks_x, 4, 4, 4).transpose(0, 2, 1, 3, 4)
    return px.reshape(mip.blocks_y * 4, mip.blocks_x * 4, 4)[:mip.height, :mip.width]


class Preview:
    """Link's model and textures for one RomFS, recoloured on demand."""

    def __init__(self, romfs: Path, codec) -> None:
        self.romfs, self.codec = Path(romfs), codec
        self.models: dict[str, list[Draw]] = {}
        self.textures: dict[str, object] = {}

    def model(self, age: str) -> list[Draw]:
        if age not in self.models:
            self.models[age] = load(self.romfs, age, self.codec)
        return self.models[age]

    def texture(self, name: str):
        if name not in self.textures:
            path = self.romfs / "Tex" / f"{name}.bntx.zs"
            self.textures[name] = texture_pixels(self.codec.decompress(path)) if path.is_file() else None
        return self.textures[name]

    def coloured(self, colours: dict[str, tuple[int, int, int]]) -> dict[str, object]:
        """Texture name -> RGBA pixels with the gear colours applied (as cosmetics.write would)."""
        import numpy as np
        out, edits = {}, {}
        if not hasattr(self, "_hidden"):
            self._hidden: dict = {}
        for part_name, target in colours.items():
            part = cosmetics.PARTS.get(part_name)
            if part is None or not part.textures:
                continue
            where = cosmetics.region_masks(self.romfs, self.codec, part, self._hidden)
            total, count = 0.0, 0
            for name in part.textures:
                px = self.texture(name)
                if px is None:
                    continue
                mask = cosmetics.mask_of(px[..., :3], part)
                if name in where:
                    mask &= cosmetics.fit(where[name], *px.shape[:2])
                total += float((px[..., :3][mask] @ np.array(cosmetics.LUMA, np.float32)).sum())
                count += int(mask.sum())
            for name in part.textures:
                px = self.texture(name)
                if count and px is not None:
                    edits.setdefault(name, []).append(
                        (part, target, total / count, cosmetics.fit(where.get(name), *px.shape[:2])))
        for name, edit in edits.items():
            px = self.texture(name)
            rgb, _ = cosmetics.recolour(px[..., :3], edit)
            out[name] = np.concatenate([rgb, px[..., 3:]], -1)
        return out

    def render(self, age: str, colours: dict[str, tuple[int, int, int]], yaw: float, width: int, height: int,
               supersample: int = 2):
        """(height, width, 4) uint8 RGBA picture of Link turned by `yaw` degrees, transparent around him."""
        draws = self.model(age)
        key = tuple(sorted(colours.items()))
        if getattr(self, "_coloured_key", None) != key:
            self._coloured, self._coloured_key = self.coloured(colours), key
        textures = {d.texture: self._coloured.get(d.texture, self.texture(d.texture)) for d in draws}
        return shrink(rasterise(draws, textures, yaw, width, height, supersample), supersample)


def shrink(image, factor: int):
    """Box filter: each factor x factor square averaged (colour weighted by alpha)."""
    import numpy as np
    if factor == 1:
        return image
    h, w = image.shape[0] // factor, image.shape[1] // factor
    block = image[:h * factor, :w * factor].astype(np.float32).reshape(h, factor, w, factor, 4)
    alpha = block[..., 3:].sum((1, 3))
    rgb = (block[..., :3] * block[..., 3:]).sum((1, 3)) / np.maximum(alpha, 1)
    return np.concatenate([rgb, alpha / factor ** 2], -1).round().astype(np.uint8)


def ppm(image, background: tuple[int, int, int]) -> bytes:
    """Binary PPM of an RGBA picture laid on a plain background (tkinter.PhotoImage reads it)."""
    import numpy as np
    a = image[..., 3:].astype(np.float32) / 255
    rgb = (image[..., :3] * a + np.array(background, np.float32) * (1 - a)).round().astype(np.uint8)
    return f"P6 {rgb.shape[1]} {rgb.shape[0]} 255 ".encode() + rgb.tobytes()


# ---- rasteriser -----------------------------------------------------------------------------------------------------

def rasterise(draws: list[Draw], textures: dict, yaw: float, width: int, height: int, supersample: int = 2):
    """(H, W, 4) uint8: orthographic view, Link standing in the middle, turned by `yaw` degrees."""
    import numpy as np
    W, H = width * supersample, height * supersample
    pos = np.concatenate([d.positions for d in draws])
    lo, hi = pos.min(0), pos.max(0)
    centre = (lo + hi) / 2
    a = math.radians(yaw)
    rot = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
    pitch = math.radians(-6)
    tilt = np.array([[1, 0, 0], [0, math.cos(pitch), -math.sin(pitch)], [0, math.sin(pitch), math.cos(pitch)]])
    view = tilt @ rot
    scale = 0.92 * min(H / max(hi[1] - lo[1], 1e-3), W / max(np.linalg.norm((hi - lo)[[0, 2]]), 1e-3))
    light = np.array(LIGHT) / np.linalg.norm(LIGHT)

    # every triangle of every draw: screen coordinates, depth, UVs, normals, texture index
    sx, sy, sz, uvs, nrms, tex_of = [], [], [], [], [], []
    names = list(dict.fromkeys(d.texture for d in draws))
    for d in draws:
        p = (d.positions - centre) @ view.T
        x = W / 2 + p[:, 0] * scale
        y = H / 2 - p[:, 1] * scale
        t = d.triangles
        sx.append(x[t]), sy.append(y[t]), sz.append(p[:, 2][t]), uvs.append(d.uvs[t])
        if d.normals is not None:
            n = d.normals @ view.T
        else:
            n = np.zeros_like(p)
        nrms.append(n[t])
        tex_of.append(np.full(len(t), names.index(d.texture)))
    sx, sy, sz = np.concatenate(sx), np.concatenate(sy), np.concatenate(sz)
    uvs, nrms, tex_of = np.concatenate(uvs), np.concatenate(nrms), np.concatenate(tex_of)
    # face normals where a draw has none
    face = np.cross(np.stack([sx[:, 1] - sx[:, 0], -(sy[:, 1] - sy[:, 0]), sz[:, 1] - sz[:, 0]], 1),
                    np.stack([sx[:, 2] - sx[:, 0], -(sy[:, 2] - sy[:, 0]), sz[:, 2] - sz[:, 0]], 1))
    flat = np.abs(nrms).sum((1, 2)) == 0
    nrms[flat] = (face[flat] / np.maximum(np.linalg.norm(face[flat], axis=1, keepdims=True), 1e-9))[:, None]

    zbuf = np.full(H * W, -np.inf)
    frag_pix, frag_tri, frag_w, frag_z = [], [], [], []
    x0, y0 = np.floor(sx.min(1)).astype(np.int64), np.floor(sy.min(1)).astype(np.int64)
    span = np.maximum(np.ceil(sx.max(1)) - x0, np.ceil(sy.max(1)) - y0).astype(np.int64) + 1
    area = (sx[:, 1] - sx[:, 0]) * (sy[:, 2] - sy[:, 0]) - (sx[:, 2] - sx[:, 0]) * (sy[:, 1] - sy[:, 0])
    usable = np.abs(area) > 1e-9
    k = 1
    while True:
        group = np.nonzero(usable & (span <= k) & (span > k // 2 if k > 1 else True))[0]
        if len(group):
            dx, dy = np.meshgrid(np.arange(k), np.arange(k))
            px = x0[group, None] + dx.ravel()[None]
            py = y0[group, None] + dy.ravel()[None]
            cx, cy = px + 0.5, py + 0.5
            X, Y = sx[group], sy[group]
            w0 = ((X[:, 1, None] - cx) * (Y[:, 2, None] - cy) - (X[:, 2, None] - cx) * (Y[:, 1, None] - cy))
            w1 = ((X[:, 2, None] - cx) * (Y[:, 0, None] - cy) - (X[:, 0, None] - cx) * (Y[:, 2, None] - cy))
            w0, w1 = w0 / area[group, None], w1 / area[group, None]
            w2 = 1 - w0 - w1
            inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0) & (px >= 0) & (px < W) & (py >= 0) & (py < H)
            ti, fi = np.nonzero(inside)
            tri = group[ti]
            w = np.stack([w0[ti, fi], w1[ti, fi], w2[ti, fi]], 1)
            z = (w * sz[tri]).sum(1)
            frag_pix.append(py[ti, fi] * W + px[ti, fi])
            frag_tri.append(tri)
            frag_w.append(w)
            frag_z.append(z)
        if k > span[usable].max():
            break
        k *= 2
    pix, tri, w, z = (np.concatenate(a) for a in (frag_pix, frag_tri, frag_w, frag_z))

    # texture colour and alpha test before the depth test (cut-out hair, cords)
    uv = (w[:, :, None] * uvs[tri]).sum(1)
    colour = np.zeros((len(tri), 4), np.float32)
    for i, name in enumerate(names):
        sel = tex_of[tri] == i
        px = textures.get(name)
        if px is None:
            colour[sel, :3] = PLAIN.get(name, (180, 180, 180))
            colour[sel, 3] = 255
            continue
        th, tw = px.shape[:2]
        tuv = uv[sel]
        if name in IRIS:
            tuv = (tuv - 0.5) * IRIS[name] + 0.5
        u = (tuv[:, 0] % 1.0) * tw
        v = (tuv[:, 1] % 1.0) * th
        colour[sel] = px[np.clip(v.astype(np.int64), 0, th - 1), np.clip(u.astype(np.int64), 0, tw - 1)]
        if name in IRIS:
            white = np.hypot(tuv[:, 0] - 0.5, tuv[:, 1] - 0.5) > 0.5
            colour[np.nonzero(sel)[0][white]] = (*SCLERA, 255)
    keep = colour[:, 3] >= 128
    pix, tri, w, z, colour = pix[keep], tri[keep], w[keep], z[keep], colour[keep]
    np.maximum.at(zbuf, pix, z)
    front = z >= zbuf[pix]
    pix, tri, w, colour = pix[front], tri[front], w[front], colour[front]
    normal = (w[:, :, None] * nrms[tri]).sum(1)
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
    shade = 0.45 + 0.65 * np.abs(normal @ light)
    rgb = np.clip(colour[:, :3] * shade[:, None], 0, 255)
    out = np.zeros((H * W, 4), np.uint8)
    out[pix, :3] = rgb.astype(np.uint8)
    out[pix, 3] = 255
    return out.reshape(H, W, 4)


def main(argv: list[str] | None = None) -> int:
    """python -m ootrr.preview3d ROMFS [adult|child] [YAW] [PART=#RRGGBB ...]: writes output/preview.ppm;
    --list ROMFS prints the albedo textures of both models."""
    import sys
    from .formats.zs import ZsCodec
    from .longshot_profile import resolve_romfs
    args = list(sys.argv[1:] if argv is None else argv)
    listing = "--list" in args
    if listing:
        args.remove("--list")
    romfs = resolve_romfs(args[0])
    codec = ZsCodec(romfs)
    if listing:
        print(sorted({d.texture for age in MODELS for d in load(romfs, age, codec)}))
        return 0
    age = args[1] if len(args) > 1 else "adult"
    yaw = float(args[2]) if len(args) > 2 else 20.0
    colours = cosmetics.parse(args[3:])
    out = Path("output") / "preview.ppm"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(ppm(Preview(romfs, codec).render(age, colours, yaw, 360, 480), (40, 30, 20)))
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
