"""Exports a game texture (Tex/NAME.bntx.zs) to a PNG you can edit (first mip level only).

    python -m ootrr.tools.texture_png --romfs ROMFS Plant_LiftGrass_A_02_Alb [-o DIR]

Needs `pip install texture2ddecoder pillow`. Handles the formats the grass uses: ASTC (any footprint) and BC1.
"""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

ASTC_FOOTPRINTS = {0x2d: (4, 4), 0x2e: (5, 4), 0x2f: (5, 5), 0x30: (6, 5), 0x31: (6, 6), 0x32: (8, 5),
                   0x33: (8, 6), 0x34: (8, 8), 0x35: (10, 5), 0x36: (10, 6), 0x37: (10, 8), 0x38: (10, 10),
                   0x39: (12, 10), 0x3a: (12, 12)}
BC1 = 0x1a


class Bntx:
    """The first texture of a BNTX: format, size, block height and where its texels are."""

    def __init__(self, raw: bytes):
        self.raw = raw
        brti = raw.find(b"BRTI")
        brtd = raw.find(b"BRTD")
        if brti < 0 or brtd < 0:
            raise ValueError("not a BNTX texture")
        self.mips = struct.unpack_from("<H", raw, brti + 0x16)[0]
        self.format = struct.unpack_from("<I", raw, brti + 0x1c)[0] >> 8
        self.width, self.height = struct.unpack_from("<II", raw, brti + 0x24)
        self.block_height = 1 << (struct.unpack_from("<I", raw, brti + 0x34)[0] & 7)
        self.data = brtd + 0x10
        if self.format in ASTC_FOOTPRINTS:
            self.block, self.block_bytes = ASTC_FOOTPRINTS[self.format], 16
        elif self.format == BC1:
            self.block, self.block_bytes = (4, 4), 8
        else:
            raise ValueError(f"unsupported texture format 0x{self.format:02x}")
        self.blocks_x = -(-self.width // self.block[0])
        self.blocks_y = -(-self.height // self.block[1])

    def _address(self, x: int, y: int, gobs_wide: int) -> int:
        x_bytes = x * self.block_bytes
        gob = ((y // (8 * self.block_height)) * 512 * self.block_height * gobs_wide
               + (x_bytes // 64) * 512 * self.block_height + (y % (8 * self.block_height) // 8) * 512)
        x_bytes %= 64
        y %= 8
        return gob + (x_bytes % 64 // 32) * 256 + (y % 8 // 2) * 64 + (x_bytes % 32 // 16) * 32 + (y % 2) * 16 + x_bytes % 16

    def linear_blocks(self) -> bytes:
        """Mip 0 as row-major blocks."""
        gobs_wide = -(-(self.blocks_x * self.block_bytes) // 64)
        out = bytearray()
        for by in range(self.blocks_y):
            for bx in range(self.blocks_x):
                at = self.data + self._address(bx, by, gobs_wide)
                out += self.raw[at:at + self.block_bytes]
        return bytes(out)


def to_png(raw: bytes, path: Path) -> tuple[int, int, str]:
    import texture2ddecoder
    from PIL import Image

    tex = Bntx(raw)
    blocks = tex.linear_blocks()
    # decode whole blocks (the edge ones are partial) and crop
    full_w, full_h = tex.blocks_x * tex.block[0], tex.blocks_y * tex.block[1]
    if tex.format == BC1:
        bgra = texture2ddecoder.decode_bc1(blocks, full_w, full_h)
    else:
        bgra = texture2ddecoder.decode_astc(blocks, full_w, full_h, *tex.block)
    image = Image.frombytes("RGBA", (full_w, full_h), bgra, "raw", "BGRA").crop((0, 0, tex.width, tex.height))
    image.save(path)
    return tex.width, tex.height, "BC1" if tex.format == BC1 else "ASTC %dx%d" % tex.block


def main() -> None:
    from ..formats.zs import ZsCodec

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--romfs", required=True, type=Path)
    parser.add_argument("textures", nargs="+", help="texture names, without .bntx.zs")
    parser.add_argument("-o", "--out", type=Path, default=Path("output") / "textures")
    args = parser.parse_args()
    codec = ZsCodec(args.romfs)
    args.out.mkdir(parents=True, exist_ok=True)
    for name in args.textures:
        raw = codec.decompress(args.romfs / "Tex" / f"{name}.bntx.zs")
        w, h, fmt = to_png(raw, args.out / f"{name}.png")
        print(f"{name}: {w}x{h} {fmt} -> {args.out / (name + '.png')}")


if __name__ == "__main__":
    main()
