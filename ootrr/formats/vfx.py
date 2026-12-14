"""Colours of the particle effects (`Effect/<name>.Nin_Ounce_NVN2.vsetb.byml.zs`, field `PtclBin`, a `BFFH`
container), edited in place.

What is relied on (read from the game's files, 2026-12-14; the rest of the format is not decoded):
- u64 @0x1018: offset of the string pool (NUL-terminated names).
- Effect set records, near the start: u64 name, u64 offset of its emitters, u64 count | 8 << 32. The data of a set
  runs from its emitters to the next set's, the last one's to the shaders (`BNSH`), which follow the sets.
- A colour gradient: field type u32 (`CURVES`), 8 bytes, then u64 offset of the keys, u32 count, u32 16, then the
  bounds of the keys (highest r, g, b, lowest r, g, b, 8 zero bytes) and the keys themselves: (r, g, b, time) in
  floats, linear and often far above 1. The bounds must follow the keys (in game, the spin attack kept its blue
  when only the keys changed).
- A constant colour: field id (8 bytes, `COLOUR_FIELDS`), u32, type 0x0C0D, then (r, g, b, 0).
- The particle colours are compiled into the shaders (`BNSH`, NVIDIA code of 16-byte instructions, a 32-bit float
  constant at +4): the keys, their differences, the slopes and intercepts of each segment of a gradient. Editing the
  keys alone changes nothing on screen but lights (seen in game, 2026-12-14), so `patch_shaders` writes those
  constants again: a shader is found by the rare values of the gradient, then each constant matching one of the
  gradient's values is rescaled to the new one (sign kept). A compiled shader shared by other effects with the same
  gradient changes with them.
"""

from __future__ import annotations

import struct
from fnmatch import fnmatchcase

CURVES = (0x00010851, 0x00006851, 0x0000A851)  # time 0..1, or in frames
VEC3 = 0x00000C0D
# ids of the vector fields seen holding colours (the other vector fields are sizes, positions, speeds)
COLOUR_FIELDS = frozenset(bytes.fromhex(h) for h in (
    "04aed196f1e2a7d7", "6cc91f378e0f19ce", "eb0d0cc517ecb5b5", "2a6e9882e00accf4", "bc1b3afd91d624d4",
    "7802a7062d53ad2d", "212e9c80965e6336", "90352686cb195387", "627e073fa255d095", "6534d8d80fa57dd2",
    "bf9514dfac9c7493"))
# gradients of particle colours (the other gradients are sizes, rotations, intensities...)
COLOUR_CURVES = frozenset(bytes.fromhex(h) for h in (
    "bbf088441cbe22fd", "7b0120673dc6d651", "960a37ee8e6336d8", "c3205265cbf4235f", "069e7e26f6310b83",
    "927fb9e28109178b", "7e0ba72d73130e6f", "22d221a29ba859f5"))
PALE = 0.15  # least saturation of a colour that is changed: white cores and grey smoke stay


def ranges(data) -> dict[str, tuple[int, int]]:
    """{effect set name: (start, end) of its data}."""
    if bytes(data[:4]) != b"BFFH":
        raise ValueError("not an effect file (BFFH)")
    pool = struct.unpack_from("<Q", data, 0x1018)[0]

    def name(offset: int) -> str | None:
        if not pool <= offset < len(data) or data[offset - 1] != 0:
            return None
        end = bytes(data[offset:offset + 128]).find(b"\0")
        return bytes(data[offset:offset + end]).decode("latin1") if end > 0 else None

    sets = []
    for at in range(0x1000, min(0x40000, pool - 24), 8):
        ref, emitters, count = struct.unpack_from("<QQQ", data, at)
        if count >> 32 == 8 and 0 < count & 0xFFFFFFFF < 64 and emitters < pool:
            found = name(ref)
            if found:
                sets.append((emitters, found))
    sets.sort()
    shaders = bytes(data[:pool]).find(b"BNSH", sets[-1][0]) if sets else -1
    last = shaders if shaders >= 0 else pool
    return {n: (start, sets[i + 1][0] if i + 1 < len(sets) else last) for i, (start, n) in enumerate(sets)}


def curve_keys(data, at: int) -> list[int]:
    """Offsets of the keys of the gradient whose type is at `at` ([] when there is none there)."""
    if struct.unpack_from("<I", data, at)[0] not in CURVES or at + 60 > len(data):
        return []
    keys, count, stride = struct.unpack_from("<QII", data, at + 12)
    if stride != 16 or not 0 < count <= 16 or keys != at + 60 or keys + 16 * count > len(data):
        return []
    return [keys + 16 * i for i in range(count)]


def colours(data, start: int, end: int) -> list[tuple[int, list[int]]]:
    """Colours of a set: (field offset, offsets of its (r, g, b, time) keys); a constant colour is one key."""
    out = []
    for at in range((start + 3) & ~3, end - 16, 4):
        if struct.unpack_from("<I", data, at)[0] == VEC3 and bytes(data[at - 12:at - 4]) in COLOUR_FIELDS:
            out.append((at, [at + 4]))
        elif bytes(data[at + 4:at + 12]) in COLOUR_CURVES:
            keys = curve_keys(data, at)
            if keys:
                out.append((at, keys))
    return out


def colour_offsets(data, start: int, end: int) -> list[int]:
    """Offsets of the (r, g, b) floats of every colour of a set."""
    return [k for _, keys in colours(data, start, end) for k in keys]


def set_bounds(data, start: int, end: int) -> None:
    """Write again the bounds of every gradient of a set, from its keys."""
    for at in range((start + 3) & ~3, end - 16, 4):
        keys = curve_keys(data, at)
        if keys:
            channels = list(zip(*(struct.unpack_from("<3f", data, k) for k in keys)))
            struct.pack_into("<6f", data, at + 28, *map(max, channels), *map(min, channels))


def tint(rgb: tuple[float, float, float], target: tuple[float, ...]) -> tuple[float, ...] | None:
    """`rgb` in the hue of `target` (linear), as bright as its brightest channel was. None: left as it is."""
    top, low = max(rgb), min(rgb)
    if not (0 < top <= 1000 and low >= 0) or (top - low) / top < PALE:
        return None
    peak = max(target)
    return tuple(top * c / peak if peak else 0.0 for c in target)


def recolour(data: bytearray, patterns: tuple[str, ...], target: tuple[float, ...]) -> int:
    """Tint the colours of the sets matching `patterns` (shell-style names), in the data and in the compiled
    shaders. Returns how many colours changed."""
    done: set[int] = set()
    edits = []
    for name, (start, end) in ranges(data).items():
        if not any(fnmatchcase(name, p) for p in patterns):
            continue
        for at, keys in colours(data, start, end):
            if at in done:
                continue
            done.add(at)
            old = [struct.unpack_from("<4f", data, k) if len(keys) > 1 else (*struct.unpack_from("<3f", data, k), 0.0)
                   for k in keys]
            new = [(*(tint(o[:3], target) or o[:3]), o[3]) for o in old]
            if new != old:
                for k, n in zip(keys, new):
                    struct.pack_into("<3f", data, k, *n[:3])
                edits.append((old, new))
        set_bounds(data, start, end)
    patch_shaders(data, edits)
    return len(edits)


# ---- shaders ---------------------------------------------------------------------------------------------------------

# instructions whose 32-bit float constant is a value: MOV, FFMA, FADD, FMUL (not FSETP, which compares times)
VALUE_OPS = frozenset((0x802, 0x423, 0x421, 0x420))
COMMON = frozenset((0.0, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 10.0, 0.1, 0.2, 0.25, 0.3, 0.8))
CLUSTER_GAP = 0x100  # bytes between two rare values of one shader's gradient code


def _f32(x: float) -> float:
    return struct.unpack("<f", struct.pack("<f", x))[0]


def derived(old: list[tuple[float, ...]], new: list[tuple[float, ...]]) -> list[tuple[str, float, float]]:
    """(role, old, new) of every value a compiled gradient may hold: "value" for keys and intercepts, "slope" for
    differences and slopes."""
    out = []
    for c in range(3):
        for i in range(len(old)):
            out.append(("value", old[i][c], new[i][c]))
            if i + 1 < len(old):
                dt = old[i + 1][3] - old[i][3]
                d_old, d_new = old[i + 1][c] - old[i][c], new[i + 1][c] - new[i][c]
                out.append(("slope", d_old, d_new))
                if dt > 0:
                    out.append(("slope", d_old / dt, d_new / dt))
                    out.append(("value", old[i][c] - d_old / dt * old[i][3], new[i][c] - d_new / dt * old[i][3]))
    return [(role, _f32(o), n) for role, o, n in out if abs(o) > 1e-6]


def _role(data, at: int, end: int) -> str:
    """What the constant of the instruction at `at` (its +4) is: an FFMA's constant is added, so a value; a MOV's
    register multiplied by an FFMA afterwards (third operand, byte 8) is a slope."""
    op = struct.unpack_from("<H", data, at - 4)[0] & 0xFFF
    if op != 0x802:
        return "value"
    register = data[at - 2]
    for next_at in range(at + 16, end, 16):
        next_op = struct.unpack_from("<H", data, next_at - 4)[0] & 0xFFF
        if next_op == 0x423 and data[next_at + 4] == register:
            return "slope"
        if data[next_at - 2] == register:
            break
    return "value"


def shader_blocks(data) -> list[tuple[int, int]]:
    out, at = [], bytes(data[:len(data)]).find(b"BNSH")
    while at >= 0:
        size = struct.unpack_from("<I", data, at + 0x1C)[0]
        out.append((at, min(at + size, len(data))))
        at = bytes(data).find(b"BNSH", at + max(size, 4))
    return out


def patch_shaders(data, edits: list[tuple[list, list]]) -> int:
    """Rescale the shader constants of the gradients in `edits` ((old keys, new keys)). Returns how many."""
    if not edits:
        return 0
    import numpy as np
    index: dict[int, list[int]] = {}
    for lo, hi in shader_blocks(data):
        first = lo + (-lo % 16) + 4
        words = np.frombuffer(bytes(data[first:hi - 12]), np.uint32)[::4] & 0x7FFFFFFF
        offsets = first + 16 * np.arange(len(words))
        order = np.argsort(words, kind="stable")
        words, offsets = words[order], offsets[order]
        bounds = np.flatnonzero(np.diff(words)) + 1
        for w, o in zip(np.split(words, bounds), np.split(offsets, bounds)):
            if len(w) and w[0]:
                index[int(w[0])] = o.tolist()
    done: set[int] = set()
    patched = 0
    for old, new in edits:
        pairs = derived(old, new)
        by_bits: dict[tuple[str, int], set[float]] = {}
        for role, o, n in pairs:
            bits = struct.unpack("<I", struct.pack("<f", abs(o)))[0]
            for b in (bits - 1, bits, bits + 1):
                by_bits.setdefault((role, b), set()).add(round(n / o, 6))
        rare = {struct.unpack("<I", struct.pack("<f", abs(o)))[0] for _, o, _ in pairs if abs(o) not in COMMON}
        hits = sorted((at, bits) for bits in rare for b in (bits - 1, bits, bits + 1) for at in index.get(b, ()))
        clusters: list[list[tuple[int, int]]] = []
        for hit in hits:
            if clusters and hit[0] - clusters[-1][-1][0] <= CLUSTER_GAP:
                clusters[-1].append(hit)
            else:
                clusters.append([hit])
        need = min(4, len(rare))
        for cluster in clusters:
            if len({bits for _, bits in cluster}) < need:
                continue
            end = cluster[-1][0] + 32
            for at in range(cluster[0][0] - 16, end, 16):
                if at in done or struct.unpack_from("<H", data, at - 4)[0] & 0xFFF not in VALUE_OPS:
                    continue
                value = struct.unpack_from("<f", data, at)[0]
                bits = struct.unpack_from("<I", data, at)[0] & 0x7FFFFFFF
                ratios = by_bits.get((_role(data, at, end), bits))
                if ratios is None or len(ratios) != 1:
                    continue
                struct.pack_into("<f", data, at, value * next(iter(ratios)))
                done.add(at)
                patched += 1
    return patched
