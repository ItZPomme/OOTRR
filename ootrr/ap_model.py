"""The Archipelago logo as a game model: the look of another game's item in an Archipelago seed.

Built from the player's RomFS at mod build time (no game file in the repository): the model and textures of a
plain one-material item (`DONOR`, the Claim Check: one shape, one "field_ground" material with albedo, normal,
roughness and AO textures) are copied, renamed and refilled:
- the model (`Model/Obj_Archipelago.Obj_Archipelago.bfres`): the donor's names "Item_ClaimCheck" become
  "Obj_Archipelago" (same length: renamed in place, dictionaries rebuilt; the material and shape keep their names)
  and its shape's mesh, every LOD, is the logo of `tools.make_ap_model` (vertex and index buffers added at the end
  of the GPU buffer region, bounding boxes recomputed);
- its four textures (`Tex/Mt_Obj_Archipelago_{Alb,Nrm,Rgh,AO}.bntx`): the donor's, solid blocks of one colour
  (albedo: one stripe per logo colour, the UVs of each piece in its stripe; flat normal; plain roughness; no AO);
- an actor-pack-like set of files (`pack`): an ActorParam whose ModelInfo names the new model, and the donor's
  AnimationParam (common item animations), used by `ModBuilder._use_item_model` like a real item's pack.

Vertex layout (the donor's, stride 24): _p0 half x4 (w = 1), _n0 / _t0 10-10-10-2 SNORM (w = 1), _u0 UNORM16 x2,
_i0 4 x u8 (bone 0). Index buffers u16, triangle lists.

The mesh is computed by `tools.make_ap_model` (numpy) and stored in `assets/archipelago/logo_mesh.bin`
(`python -m ootrr.tools.make_ap_model` rewrites it): building a mod needs no numpy (the desktop app, Archipelago's
client).
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from .formats import bntx
from .formats.byml import byml_version, read_byml, write_byml
from .formats.nx_res import NxRes
from .formats.sarc import read_sarc

ACTOR = "Obj_Archipelago"  # name of the model, of its textures and of the pseudo actor `_use_item_model` reads
DONOR = "Item_ClaimCheck"  # same length as ACTOR: every renamed string keeps its size
HEIGHT = 0.42  # metres (the Claim Check is 0.44 m tall, a Piece of Heart 0.40 m)
TEXTURES = ("Alb", "Nrm", "Rgh", "AO")
ROUGHNESS = 115  # 0-255
STRIDE = 24
MESH_FILE = Path(__file__).resolve().parent / "assets" / "archipelago" / "logo_mesh.bin"
MESH_MAGIC = b"APLM"


def model_path(name: str = ACTOR) -> str:
    return f"Model/{name}.{name}.bfres"


def texture_path(kind: str, name: str = ACTOR) -> str:
    return f"Tex/Mt_{name}_{kind}.bntx"


def _stripes(colours: list[tuple[int, int, int]]) -> list[tuple[int, int, int]]:
    """Albedo stripes: the colours then the same in reverse, so a piece's colour is the same whether U runs
    left to right or the other way."""
    return colours + colours[::-1]


@dataclass
class LogoMesh:
    vertices: bytes  # STRIDE bytes per vertex
    indices: bytes  # u16 triangle list
    lo: tuple[float, float, float]  # bounding box of the positions
    hi: tuple[float, float, float]
    radius: float  # from the box's centre
    stripes: list[tuple[int, int, int]]  # albedo stripe colours

    @property
    def vertex_count(self) -> int:
        return len(self.vertices) // STRIDE

    @property
    def index_count(self) -> int:
        return len(self.indices) // 2

    def to_bytes(self) -> bytes:
        head = struct.pack("<II7dI", self.vertex_count, self.index_count, *self.lo, *self.hi, self.radius,
                           len(self.stripes))
        body = head + bytes(c for rgb in self.stripes for c in rgb) + self.vertices + self.indices
        return MESH_MAGIC + zlib.compress(body, 9)

    @classmethod
    def from_bytes(cls, data: bytes) -> "LogoMesh":
        if not data.startswith(MESH_MAGIC):
            raise ValueError("not a logo mesh file")
        body = zlib.decompress(data[len(MESH_MAGIC):])
        n_vtx, n_idx, *floats, n_stripes = struct.unpack_from("<II7dI", body)
        at = struct.calcsize("<II7dI")
        stripes = [tuple(body[at + 3 * i:at + 3 * i + 3]) for i in range(n_stripes)]
        at += 3 * n_stripes
        vertices = body[at:at + n_vtx * STRIDE]
        indices = body[at + n_vtx * STRIDE:at + n_vtx * STRIDE + 2 * n_idx]
        return cls(vertices, indices, tuple(floats[0:3]), tuple(floats[3:6]), floats[6], stripes)


def compute_mesh(height: float = HEIGHT) -> LogoMesh:
    """The logo of `tools.make_ap_model` in the donor's vertex layout (needs numpy)."""
    import numpy as np

    from .tools.make_ap_model import build

    def snorm10(v):
        q = np.clip(np.round(v * 511), -511, 511).astype(np.int64) & 0x3FF
        return (q[:, 0] | (q[:, 1] << 10) | (q[:, 2] << 20) | (1 << 30)).astype(np.uint32)

    meshes = build(height)
    stripes = _stripes([rgb for _, rgb, *_ in meshes])
    pos, nrm, uv, tris = [], [], [], []
    base = 0
    for i, (_, _, p, n, t) in enumerate(meshes):
        pos.append(p)
        nrm.append(n)
        uv.append(np.tile([(i + 0.5) / len(stripes), 0.5], (len(p), 1)))
        tris.append(t + base)
        base += len(p)
    pos, nrm, uv, tris = (np.concatenate(a) for a in (pos, nrm, uv, tris))
    if base > 0xFFFF:
        raise ValueError("the logo has too many vertices for u16 indices")
    # tangent: perpendicular to the normal, along X where possible
    tan = np.cross(np.array([0.0, 1.0, 0.0]), nrm)
    weak = np.linalg.norm(tan, axis=1) < 1e-3
    tan[weak] = np.cross(np.array([0.0, 0.0, 1.0]), nrm[weak])
    tan /= np.linalg.norm(tan, axis=1, keepdims=True)
    out = np.zeros((base, STRIDE), np.uint8)
    out[:, 0:8] = np.concatenate([pos, np.ones((base, 1))], 1).astype(np.float16).view(np.uint8).reshape(base, 8)
    out[:, 8:12] = snorm10(nrm).view(np.uint8).reshape(base, 4)
    out[:, 12:16] = snorm10(tan).view(np.uint8).reshape(base, 4)
    out[:, 16:20] = np.round(np.clip(uv, 0, 1) * 65535).astype(np.uint16).view(np.uint8).reshape(base, 4)
    lo, hi = pos.min(0), pos.max(0)
    radius = float(np.linalg.norm(pos - (lo + hi) / 2, axis=1).max())
    return LogoMesh(out.tobytes(), tris.astype("<u2").tobytes(), tuple(map(float, lo)), tuple(map(float, hi)),
                    radius, [tuple(map(int, c)) for c in stripes])


def logo_mesh(height: float = HEIGHT) -> LogoMesh:
    """The stored mesh (`MESH_FILE`) at the default height, else computed (numpy)."""
    if height == HEIGHT and MESH_FILE.exists():
        return LogoMesh.from_bytes(MESH_FILE.read_bytes())
    return compute_mesh(height)


# ---- model
VERTEX_LAYOUT = [("_p0", 0x1505, 0), ("_n0", 0x0E02, 8), ("_t0", 0x0E02, 12), ("_u0", 0x1201, 16), ("_i0", 0x0203, 20)]


def _check_donor(res: NxRes) -> tuple[int, int, int]:
    """(model, vertex buffer, shape) offsets, after checking the donor is the expected one-shape model."""
    model = res.u64(0x28)
    vb, shape = res.u64(model + 0x20), res.u64(model + 0x28)
    counts = struct.unpack_from("<HHH", res.data, model + 0x68)
    if counts != (1, 1, 1) or res.data[vb:vb + 4] != b"FVTX" or res.data[shape:shape + 4] != b"FSHP":
        raise ValueError(f"{DONOR}: not a one-shape model ({counts})")
    attribs = res.u64(vb + 8)
    layout = [(res.ptr_string(attribs + 16 * i), res.u16(attribs + 16 * i + 8), res.u16(attribs + 16 * i + 12))
              for i in range(res.data[vb + 0x4C])]
    stride = res.u32(res.u64(vb + 0x38))
    if layout != VERTEX_LAYOUT or stride != STRIDE or res.data[vb + 0x4D] != 1:
        raise ValueError(f"{DONOR}: unexpected vertex layout {layout}, stride {stride}")
    return model, vb, shape


def build_model(donor: bytes, height: float = HEIGHT) -> tuple[bytes, list[tuple[int, int, int]]]:
    """The Archipelago model from the donor's BFRES. Returns (file, albedo stripe colours)."""
    res = NxRes(donor)
    _, vb, shape = _check_donor(res)
    logo = logo_mesh(height)
    stripes = logo.stripes
    # the old buffers stay (unused); the new ones go at the end of the GPU buffer region
    pool = res.u64(0xB0)
    pool_size, pool_start = res.u32(pool + 4), res.u64(pool + 8)
    vtx, idx = logo.vertices, logo.indices
    vtx_at = pool_size  # region-relative, 0x1000 aligned (the region's size is)
    idx_at = vtx_at + (-(-len(vtx) // 0x1000)) * 0x1000
    grow = (-(-(idx_at + len(idx) - pool_size) // 0x1000)) * 0x1000
    res.insert(pool_start + pool_size, grow)
    res.put("I", pool + 4, pool_size + grow)
    res.data[pool_start + vtx_at:pool_start + vtx_at + len(vtx)] = vtx
    res.data[pool_start + idx_at:pool_start + idx_at + len(idx)] = idx
    # vertex buffer: region offset, vertex count, buffer size; the skinning index (_i0) stays bone 0
    res.put("I", vb + 0x48, vtx_at)
    res.put("I", vb + 0x50, logo.vertex_count)
    res.put("I", res.u64(vb + 0x30), len(vtx))
    # every LOD of the shape draws the whole logo
    lo, hi, radius = logo.lo, logo.hi, logo.radius
    centre = tuple((a + b) / 2 for a, b in zip(lo, hi))
    extent = tuple((b - a) / 2 for a, b in zip(lo, hi))
    meshes, count = res.u64(shape + 0x18), res.data[shape + 0x5B]  # u8 mesh (LOD) count
    for i in range(count):
        mesh = meshes + 0x38 * i
        if res.u32(mesh + 0x24) != 3 or res.u32(mesh + 0x28) != 1 or res.u16(mesh + 0x34) != 1:
            raise ValueError(f"{DONOR}: LOD {i} is not one u16 triangle list")
        res.put("IIIII", mesh + 0x20, idx_at, 3, 1, logo.index_count, 0)
        res.put("II", res.u64(mesh), 0, logo.index_count)  # its sub-mesh
        res.put("I", res.u64(mesh + 0x18), len(idx))  # index buffer size
    bounds = res.u64(shape + 0x38)
    for i in range(count * 2):  # each LOD: its sub-mesh and the whole mesh
        res.put("6f", bounds + 24 * i, *centre, *extent)
    res.put("4f", res.u64(shape + 0x40), *centre, radius)
    # the model's and file's names and the textures; the material and the shape keep theirs
    renamed = res.rename(DONOR, ACTOR, only=lambda s: s in (DONOR, f"{DONOR}.{DONOR}") or s.startswith(f"Mt_{DONOR}_"))
    if f"{DONOR}.{DONOR}" not in renamed:
        raise ValueError(f"{DONOR}: model names not found")
    return bytes(res.data), stripes


def build_texture(donor: bytes, kind: str, stripes: list[tuple[int, int, int]]) -> bytes:
    res = NxRes(donor)
    res.rename(DONOR, ACTOR)
    if kind == "Alb":
        bntx.fill(res, lambda u, v: (*stripes[min(int(u * len(stripes)), len(stripes) - 1)], 255))
    elif kind == "Nrm":
        bntx.fill(res, lambda u, v: (128, 128, 255, 128))  # X in red, Y in alpha: flat
    elif kind == "Rgh":
        bntx.fill(res, lambda u, v: (ROUGHNESS,) * 4)
    else:
        bntx.fill(res, lambda u, v: (255, 255, 255, 255))
    return bytes(res.data)


@dataclass
class ApModel:
    files: dict[str, bytes]  # game path (without .zs) -> decompressed content, to write into the mod
    pack: dict[str, bytes]  # pseudo actor pack: ActorParam, ModelInfo, AnimationParam
    donor_sizes: dict[str, tuple[str, int]] = field(default_factory=dict)  # path -> (donor path, donor size)


def romfs_files() -> set[str]:
    """The RomFS files `build` reads outside the actor packs (a Longshot 4 RomFS cache must keep them,
    `longshot_profile.extract`)."""
    return {f"{model_path(DONOR)}.zs"} | {f"{texture_path(kind, DONOR)}.zs" for kind in TEXTURES}


def actor_param_path(name: str = ACTOR) -> str:
    return f"Actor/{name}.engine__actor__ActorParam.bgyml"


def build(romfs: Path | str, codec) -> ApModel:
    """Every file of the Archipelago model, from the RomFS (codec: formats.zs.ZsCodec)."""
    romfs = Path(romfs)
    files: dict[str, bytes] = {}
    sizes: dict[str, tuple[str, int]] = {}
    donor = codec.decompress(romfs / f"{model_path(DONOR)}.zs")
    files[model_path()], stripes = build_model(donor)
    sizes[model_path()] = (model_path(DONOR), len(donor))
    for kind in TEXTURES:
        raw = codec.decompress(romfs / f"{texture_path(kind, DONOR)}.zs")
        files[texture_path(kind)] = build_texture(raw, kind, stripes)
        sizes[texture_path(kind)] = (texture_path(kind, DONOR), len(raw))
    # the donor's ModelInfo (renamed) and AnimationParam, under the pseudo actor's paths
    sarc = read_sarc(codec.decompress(romfs / "Pack" / "Actor" / f"{DONOR}.pack.zs"))
    info_src = f"Component/ModelInfo/{DONOR}.engine__component__ModelInfo.bgyml"
    anim_src = f"Component/AnimationParam/{DONOR}.engine__component__AnimationParam.bgyml"
    info = read_byml(sarc[info_src])
    if info.get("ModelProjectName") != DONOR or info.get("FmdbName") != DONOR:
        raise ValueError(f"{DONOR}: unexpected ModelInfo {info}")
    info.update(ModelProjectName=ACTOR, FmdbName=ACTOR)
    version = byml_version(sarc[info_src])
    info_path = f"Component/ModelInfo/{ACTOR}.engine__component__ModelInfo.bgyml"
    anim_path = f"Component/AnimationParam/{ACTOR}.engine__component__AnimationParam.bgyml"
    param = {"Components": {"ModelInfoRef": "?" + info_path, "AnimationRef": "?" + anim_path}}
    pack = {actor_param_path(): write_byml(param, version), info_path: write_byml(info, version),
            anim_path: sarc[anim_src]}
    return ApModel(files, pack, sizes)
