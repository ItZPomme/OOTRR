"""3D model of the Archipelago logo, for "another game's item" in an Archipelago multiworld.

The logo is six coloured discs; each disc is cut where a disc in front of it overlaps, with a gap around the
front disc (circles, gap and colours measured on the 2D logo). Each piece becomes a rounded slab: its outline
is the cut disc, its edge a half circle, and the discs further down the logo are thicker (they are "in front").

Writes into ootrr/assets/archipelago/:
  archipelago.glb      glTF 2.0 binary (one node + one material per piece), Y up, logo facing +Z, metres
  archipelago.obj/.mtl the same as Wavefront OBJ (for tools without glTF import)
  archipelago.png      a preview render
  logo_mesh.bin        the mesh in the game's vertex layout, at `ap_model.HEIGHT` (`ap_model.LogoMesh`): the mod
                       builder reads it, so building a mod needs no numpy

These files are the source asset (for viewing and other tools); the mod builder converts logo_mesh.bin, the same
mesh (`build`), to the game's format itself: `ootrr/ap_model.py` (docs/ARCHIPELAGO.md). Rerun this tool after
changing the logo.

    python -m ootrr.tools.make_ap_model [--height 0.5] [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import math
import struct
from pathlib import Path

import numpy as np

# measured on the 2D logo (130 x 135 px): centre x, centre y (y down), radius; sRGB colour
PIECES = [
    ("Red",    (64.7, 24.7, 23.6), (201, 118, 130)),
    ("Yellow", (25.9, 43.5, 21.4), (238, 227, 145)),
    ("Green",  (103.7, 43.5, 21.6), (117, 194, 117)),
    ("Blue",   (25.6, 85.0, 24.7), (118, 126, 189)),
    ("Pink",   (104.4, 85.0, 24.6), (202, 148, 194)),
    ("Orange", (65.0, 108.3, 25.7), (217, 160, 125)),
]
# which pieces are in front of which (front piece -> pieces it cuts)
IN_FRONT = {"Yellow": ["Red"], "Green": ["Red"], "Blue": ["Yellow"], "Pink": ["Green"],
            "Orange": ["Blue", "Pink"]}
GAP = 8.3          # px, white gap around a front piece
TIER = {"Red": 0, "Yellow": 1, "Green": 1, "Blue": 2, "Pink": 2, "Orange": 3}
THICK = 7.0        # px, thickness of the back piece
THICK_STEP = 1.2   # px added per tier

ANGLES = 128
FLAT_RINGS = 2     # rings on the flat part of a face
EDGE_RINGS = 8     # rings on the rounded edge (half of it per face)

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "archipelago"


def _bites(name):
    """Circles (cx, cy, r) cut out of a piece: the front pieces, grown by the gap."""
    out = []
    for front, backs in IN_FRONT.items():
        if name in backs:
            (cx, cy, r) = dict((n, c) for n, c, _ in PIECES)[front]
            out.append((cx, cy, r + GAP))
    return out


def _outline_radius(circle, bites, theta):
    """Distance from the disc centre to the piece's edge along each angle (first hit)."""
    cx, cy, r = circle
    ux, uy = np.cos(theta), np.sin(theta)
    dist = np.full_like(theta, r)
    for bx, by, br in bites:
        # |c + t u - b|^2 = br^2  ->  t^2 + 2 t (u.(c-b)) + |c-b|^2 - br^2 = 0
        dx, dy = cx - bx, cy - by
        p = ux * dx + uy * dy
        q = dx * dx + dy * dy - br * br
        disc = p * p - q
        t = -p - np.sqrt(np.maximum(disc, 0))
        hit = (disc > 0) & (t > 0)
        dist = np.where(hit, np.minimum(dist, t), dist)
    return dist


def _inside_distance(px, py, circle, bites):
    """Distance from a point inside the piece to its edge (exact for a disc minus discs)."""
    cx, cy, r = circle
    d = r - np.hypot(px - cx, py - cy)
    for bx, by, br in bites:
        d = np.minimum(d, np.hypot(px - bx, py - by) - br)
    return np.maximum(d, 0)


def piece_mesh(name):
    """(positions (n, 3), normals (n, 3), triangles (m, 3)) of a piece, in logo pixels, y up, z towards the viewer."""
    circle = dict((n, c) for n, c, _ in PIECES)[name]
    bites = _bites(name)
    half = (THICK + THICK_STEP * TIER[name]) / 2
    theta = np.linspace(0, 2 * math.pi, ANGLES, endpoint=False)
    edge = _outline_radius(circle, bites, theta)

    # radial position of each ring, from the centre to the edge, then the edge back to the centre:
    # flat rings as fractions of the free radius, edge rings as distances from the edge
    phis = np.linspace(0, math.pi / 2, EDGE_RINGS // 2 + 1)[1:]  # angle on the rounded edge
    rows = []  # (side, kind, value)
    for i in range(FLAT_RINGS + 1):
        rows.append((-1, "flat", i / FLAT_RINGS))
    for phi in phis[:-1]:
        rows.append((-1, "edge", phi))
    rows.append((0, "edge", math.pi / 2))
    for phi in reversed(phis[:-1]):
        rows.append((1, "edge", phi))
    for i in reversed(range(FLAT_RINGS + 1)):
        rows.append((1, "flat", i / FLAT_RINGS))

    cx, cy, _ = circle
    ux, uy = np.cos(theta), np.sin(theta)
    def radius_at(dist):
        """Along each ray, where the distance to the edge is `dist` (bisection: it shrinks towards the edge)."""
        lo, hi = np.zeros_like(edge), edge.copy()
        for _ in range(40):
            mid = (lo + hi) / 2
            inside = _inside_distance(cx + ux * mid, cy + uy * mid, circle, bites) > dist
            lo, hi = np.where(inside, mid, lo), np.where(inside, hi, mid)
        return (lo + hi) / 2

    flat_end = radius_at(half)  # where the rounded edge starts
    pos = []
    for side, kind, v in rows:
        if kind == "flat":
            rad = flat_end * v
        else:  # phi = 0 at the face, pi/2 at the rim: ring at distance half * (1 - sin phi) from the edge
            rad = edge if v >= math.pi / 2 else radius_at(half * (1 - math.sin(v)))
        x, y = cx + ux * rad, cy + uy * rad
        d = _inside_distance(x, y, circle, bites)
        # height: full on the flat part, a quarter circle over the last `half` of distance to the edge
        h = np.where(d >= half, half, np.sqrt(np.maximum(half * half - (half - d) ** 2, 0)))
        z = np.zeros_like(h) if side == 0 else side * h
        pos.append(np.stack([x, -y, z], axis=1))  # y up
    grid = np.stack(pos)  # (rows, angles, 3)
    nr, na = grid.shape[:2]

    idx = np.arange(nr * na).reshape(nr, na)
    a = idx[:-1, :]
    b = idx[:-1, np.r_[1:na, 0]]
    c = idx[1:, :]
    d = idx[1:, np.r_[1:na, 0]]
    tris = np.concatenate([np.stack([a, c, b], -1).reshape(-1, 3), np.stack([b, c, d], -1).reshape(-1, 3)])
    verts = grid.reshape(-1, 3)
    # one closed surface with a consistent winding: flip it all if the front face points backwards
    fn = np.cross(verts[tris[:, 1]] - verts[tris[:, 0]], verts[tris[:, 2]] - verts[tris[:, 0]])
    front = verts[tris].mean(1)[:, 2] > half * 0.9
    if fn[front, 2].sum() < 0:
        tris = tris[:, ::-1]
    tris = tris[np.linalg.norm(fn, axis=1) > 1e-9]

    fn =np.cross(verts[tris[:, 1]] - verts[tris[:, 0]], verts[tris[:, 2]] - verts[tris[:, 0]])
    nrm = np.zeros_like(verts)
    for k in range(3):
        np.add.at(nrm, tris[:, k], fn)
    nrm[idx[0]] = (0, 0, -1)
    nrm[idx[-1]] = (0, 0, 1)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    return verts, nrm, tris


def build(height: float):
    """Every piece: (name, srgb, positions in metres centred on the logo, normals, triangles)."""
    meshes = [(n, rgb, *piece_mesh(n)) for n, _, rgb in PIECES]
    allp = np.concatenate([m[2] for m in meshes])
    lo, hi = allp.min(0), allp.max(0)
    mid = (lo + hi) / 2
    mid[2] = 0
    scale = height / (hi[1] - lo[1])
    return [(n, rgb, (p - mid) * scale, nr, t) for n, rgb, p, nr, t in meshes]


def _srgb_to_linear(c):
    c = c / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def write_glb(meshes, path: Path):
    blob = bytearray()
    views, accessors, gl_meshes, nodes, materials = [], [], [], [], []

    def add(data: np.ndarray, target, comp, typ, minmax=False):
        while len(blob) % 4:
            blob.append(0)
        raw = data.tobytes()
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw), "target": target})
        blob.extend(raw)
        acc = {"bufferView": len(views) - 1, "componentType": comp, "count": len(data), "type": typ}
        if minmax:
            acc["min"] = data.min(0).tolist()
            acc["max"] = data.max(0).tolist()
        accessors.append(acc)
        return len(accessors) - 1

    for i, (name, rgb, pos, nrm, tris) in enumerate(meshes):
        p = add(pos.astype(np.float32), 34962, 5126, "VEC3", True)
        n = add(nrm.astype(np.float32), 34962, 5126, "VEC3")
        t = add(tris.astype(np.uint32).reshape(-1), 34963, 5125, "SCALAR")
        materials.append({"name": f"AP_{name}", "pbrMetallicRoughness": {
            "baseColorFactor": [*(_srgb_to_linear(c) for c in rgb), 1.0],
            "metallicFactor": 0.0, "roughnessFactor": 0.45}})
        gl_meshes.append({"name": f"AP_{name}", "primitives": [
            {"attributes": {"POSITION": p, "NORMAL": n}, "indices": t, "material": i}]})
        nodes.append({"name": f"AP_{name}", "mesh": i})
    nodes.append({"name": "Archipelago", "children": list(range(len(meshes)))})
    doc = {"asset": {"version": "2.0", "generator": "OoTRR make_ap_model"},
           "scene": 0, "scenes": [{"nodes": [len(nodes) - 1]}], "nodes": nodes, "meshes": gl_meshes,
           "materials": materials, "accessors": accessors, "bufferViews": views,
           "buffers": [{"byteLength": len(blob)}]}
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    blob += b"\0" * (-len(blob) % 4)
    total = 12 + 8 + len(js) + 8 + len(blob)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(js), b"JSON") + js
                     + struct.pack("<I4s", len(blob), b"BIN\0") + bytes(blob))


def write_obj(meshes, path: Path):
    mtl = path.with_suffix(".mtl")
    lines = [f"mtllib {mtl.name}"]
    base = 1
    for name, rgb, pos, nrm, tris in meshes:
        lines.append(f"o AP_{name}")
        lines += [f"v {x:.6f} {y:.6f} {z:.6f}" for x, y, z in pos]
        lines += [f"vn {x:.5f} {y:.5f} {z:.5f}" for x, y, z in nrm]
        lines.append(f"usemtl AP_{name}")
        lines += [f"f {a}//{a} {b}//{b} {c}//{c}" for a, b, c in (tris + base)]
        base += len(pos)
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    m = []
    for name, rgb, *_ in meshes:
        r, g, b = (c / 255 for c in rgb)
        m += [f"newmtl AP_{name}", f"Kd {r:.4f} {g:.4f} {b:.4f}", "Ka 0 0 0", "Ks 0.2 0.2 0.2", "Ns 40", ""]
    mtl.write_text("\n".join(m), encoding="ascii")


def render_preview(meshes, path: Path, size=512, yaw=-25.0, pitch=15.0):
    """Small software render (z-buffer, Lambert + specular), transparent background."""
    from PIL import Image

    cy_, sy_ = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    cp, sp = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
    rot = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]) @ np.array([[cy_, 0, sy_], [0, 1, 0], [-sy_, 0, cy_]])
    allp = np.concatenate([m[2] for m in meshes]) @ rot.T
    span = (allp[:, :2].max(0) - allp[:, :2].min(0)).max()
    k = size * 0.9 / span
    centre = (allp[:, :2].max(0) + allp[:, :2].min(0)) / 2
    zbuf = np.full((size, size), -np.inf)
    img = np.zeros((size, size, 4))
    light = np.array([-0.4, 0.6, 0.7])
    light /= np.linalg.norm(light)
    half = light + np.array([0, 0, 1])
    half /= np.linalg.norm(half)
    for _, rgb, pos, nrm, tris in meshes:
        p = pos @ rot.T
        n = nrm @ rot.T
        sx = (p[:, 0] - centre[0]) * k + size / 2
        sy = size / 2 - (p[:, 1] - centre[1]) * k
        col = np.array(rgb) / 255
        for a, b, c in tris:
            xs, ys = sx[[a, b, c]], sy[[a, b, c]]
            x0, x1 = int(max(xs.min(), 0)), int(min(xs.max() + 1, size))
            y0, y1 = int(max(ys.min(), 0)), int(min(ys.max() + 1, size))
            if x0 >= x1 or y0 >= y1:
                continue
            den = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
            if abs(den) < 1e-12:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
            w0 = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / den
            w1 = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / den
            w2 = 1 - w0 - w1
            m = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
            if not m.any():
                continue
            z = w0 * p[a, 2] + w1 * p[b, 2] + w2 * p[c, 2]
            zb = zbuf[y0:y1, x0:x1]
            m &= z > zb
            if not m.any():
                continue
            nn = w0[..., None] * n[a] + w1[..., None] * n[b] + w2[..., None] * n[c]
            nn /= np.linalg.norm(nn, axis=-1, keepdims=True)
            diff = np.clip(nn @ light, 0, 1)
            spec = np.clip(nn @ half, 0, 1) ** 40
            shade = col * (0.6 + 0.5 * diff)[..., None] + 0.25 * spec[..., None]
            zb[m] = z[m]
            img[y0:y1, x0:x1][m] = np.concatenate([np.clip(shade, 0, 1), np.ones_like(diff)[..., None]], -1)[m]
    Image.fromarray((img * 255).astype(np.uint8), "RGBA").save(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--height", type=float, default=0.5, help="logo height in metres (default 0.5)")
    ap.add_argument("--out", type=Path, default=ASSETS)
    ap.add_argument("--no-preview", action="store_true")
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    meshes = build(args.height)
    write_glb(meshes, args.out / "archipelago.glb")
    write_obj(meshes, args.out / "archipelago.obj")
    if not args.no_preview:
        render_preview(meshes, args.out / "archipelago.png")
    from ..ap_model import compute_mesh
    (args.out / "logo_mesh.bin").write_bytes(compute_mesh().to_bytes())
    tris = sum(len(m[4]) for m in meshes)
    print(f"{len(meshes)} pieces, {tris} triangles -> {args.out}")


if __name__ == "__main__":
    main()
