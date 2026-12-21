"""BARS: the game's sound archives (`Sound/Resource/*.bars.zs`). A header, the table of the entries' metadata (AMTA) and
asset (BWAV) offsets, then both kinds of blocks. A sound effect's BWAV holds its audio; a streamed one (music) holds
only the header, the samples are in `Sound/Resource/Stream/<name>.bwav`."""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass

NAME = re.compile(rb"[A-Za-z][A-Za-z0-9_]{5,}")


class BarsError(ValueError):
    pass


@dataclass
class Entry:
    name: str
    meta: int  # offset of the AMTA metadata
    meta_size: int
    asset: int  # offset of the BWAV
    asset_size: int


def parse(data: bytes) -> list[Entry]:
    if data[:4] != b"BARS":
        raise BarsError("not a BARS file")
    count = struct.unpack_from("<I", data, 0xC)[0]
    table = 0x10 + 4 * count
    pairs = [struct.unpack_from("<II", data, table + 8 * i) for i in range(count)]
    cuts = sorted({x for p in pairs for x in p} | {len(data)})
    entries = []
    for meta, asset in pairs:
        meta_end = cuts[cuts.index(meta) + 1]
        names = [m.group() for m in NAME.finditer(data[meta:meta_end])]
        name = max((n for n in names if n.startswith((b"SE_", b"BGM_", b"Vo", b"NV_", b"Env", b"Ocarina", b"Dm"))),
                   key=len, default=names[0] if names else b"")
        asset_end = cuts[cuts.index(asset) + 1]
        entries.append(Entry(name.decode(), meta, meta_end - meta, asset, asset_end - asset))
    return entries
