"""BNTX textures (one texture per file in this game, `Tex/<name>.bntx.zs`): read the texture's layout and fill it
with solid colour blocks, keeping its format, size and mipmaps.

Texture info (`BRTI`): mip count u16 @0x16, format u32 @0x1C (high byte: kind, low byte: 1 UNORM, 2 SNORM,
6 SRGB), width / height u32 @0x24 / 0x28, texture layout u32 @0x34 (low 3 bits: log2 of the block height in
GOBs), image size u32 @0x50, mip offsets pointer @0x70 (one absolute u64 per mip). The image is block linear
(GOBs of 64 bytes x 8 rows, with the sector order of desktop NVIDIA GPUs, not the first Switch's), each mip on
its own: checked by decoding BC1 and ASTC textures of the game (the other order gives jagged pictures), and by
the mip offsets the file gives (`layout` raises if they differ from the computed ones).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Callable

from .nx_res import NxRes

# block size (pixels) and bytes per block of the formats `fill` can write
ASTC = {0x2D: (4, 4), 0x2E: (5, 4), 0x2F: (5, 5), 0x30: (6, 5), 0x31: (6, 6), 0x32: (8, 5), 0x33: (8, 6),
        0x34: (8, 8), 0x35: (10, 5), 0x36: (10, 6), 0x37: (10, 8), 0x38: (10, 10), 0x39: (12, 10), 0x3A: (12, 12)}
BC1, BC3, BC4, BC5 = 0x1A, 0x1C, 0x1D, 0x1E


def gob_offset(x: int, y: int, gobs_x: int, block_height: int) -> int:
    """Byte offset of byte column `x` and row `y` in a block-linear surface `gobs_x` GOBs wide, whose blocks
    are `block_height` GOBs high."""
    block = (y // (8 * block_height)) * gobs_x * block_height + (x // 64) * block_height + (y % (8 * block_height)) // 8
    xg, yg = x % 64, y % 8
    return (block * 512 + (xg // 32) * 256 + (yg // 4) * 128 + ((xg % 32) // 16) * 64 + (yg // 2 % 2) * 32
            + (yg % 2) * 16 + (xg % 16))


@dataclass
class Mip:
    offset: int  # in the file
    width: int  # pixels
    height: int
    blocks_x: int
    blocks_y: int
    block_height: int  # GOBs


@dataclass
class Texture:
    name: str
    format: int
    block: tuple[int, int]  # pixels
    block_bytes: int
    mips: list[Mip]


def _block(fmt: int) -> tuple[tuple[int, int], int]:
    kind = fmt >> 8
    if kind in ASTC:
        return ASTC[kind], 16
    if kind in (BC1, BC4):
        return (4, 4), 8
    if kind in (BC3, BC5):
        return (4, 4), 16
    raise ValueError(f"texture format {fmt:#06x} not supported")


def textures(res: NxRes) -> dict[str, int]:
    """{texture name: offset of its info block} of a file holding several."""
    found, at = {}, res.data.find(b"BRTI")
    while at >= 0:
        found[res.ptr_string(at + 0x60)] = at
        at = res.data.find(b"BRTI", at + 4)
    return found


def layout(res: NxRes, at: int | None = None) -> Texture:
    """The mipmaps of a texture: the only one of the file, or the one whose info block is `at` (see textures)."""
    t = res.data.find(b"BRTI") if at is None else at
    if t < 0:
        raise ValueError("no texture info (BRTI)")
    count = res.u16(t + 0x16)
    fmt, width, height = res.u32(t + 0x1C), res.u32(t + 0x24), res.u32(t + 0x28)
    (bw, bh_px), bpb = _block(fmt)
    gobs = 1 << (res.u32(t + 0x34) & 7)
    ptrs = res.u64(t + 0x70)
    offsets = [res.u64(ptrs + 8 * i) for i in range(count)]
    mips, pos = [], offsets[0]
    for level in range(count):
        w, h = max(1, width >> level), max(1, height >> level)
        bx, by = -(-w // bw), -(-h // bh_px)
        while gobs > 1 and by <= gobs * 8 // 2:  # the block height shrinks with small mips
            gobs //= 2
        if offsets[level] != pos:
            raise ValueError(f"mip {level} at {offsets[level]:#x}, expected {pos:#x}: unknown texture layout")
        mips.append(Mip(offsets[level], w, h, bx, by, gobs))
        pos += -(-bx * bpb // 64) * 64 * -(-by // (8 * gobs)) * 8 * gobs
    name = res.ptr_string(t + 0x60)
    return Texture(name, fmt, (bw, bh_px), bpb, mips)


def solid_block(fmt: int, rgba: tuple[int, int, int, int]) -> bytes:
    """One block of a single colour (0-255 per channel; SRGB formats take sRGB values)."""
    kind = fmt >> 8
    r, g, b, a = rgba
    if kind in ASTC:
        # void-extent block: LDR constant colour, no extent, four UNORM16 channels
        return struct.pack("<Q4H", 0xFFFFFFFFFFFFFDFC, r * 257, g * 257, b * 257, a * 257)
    if kind == BC4:
        return bytes((r, r)) + bytes(6)
    if kind == BC5:
        return bytes((r, r)) + bytes(6) + bytes((g, g)) + bytes(6)
    if kind == BC1:
        c = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
        return struct.pack("<HHI", c, c, 0)
    raise ValueError(f"texture format {fmt:#06x} not supported")


def fill(res: NxRes, colour: Callable[[float, float], tuple[int, int, int, int]]) -> Texture:
    """Write every block of every mip as one colour, `colour(u, v)` at the block's centre (u, v in 0..1)."""
    tex = layout(res)
    cache: dict[tuple, bytes] = {}
    bw, bh = tex.block
    for mip in tex.mips:
        gobs_x = -(-mip.blocks_x * tex.block_bytes // 64)
        for y in range(mip.blocks_y):
            v = min((y + 0.5) * bh / mip.height, 1.0)
            for x in range(mip.blocks_x):
                rgba = colour(min((x + 0.5) * bw / mip.width, 1.0), v)
                block = cache.get(rgba)
                if block is None:
                    block = cache[rgba] = solid_block(tex.format, rgba)
                o = mip.offset + gob_offset(x * tex.block_bytes, y, gobs_x, mip.block_height)
                res.data[o:o + tex.block_bytes] = block
    return tex
