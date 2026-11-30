"""Static compound collision of a map cell (Phive/StaticCompoundBody/<area>/<map>_X?_Z?.*.bphsc.zs).

The collision of many map actors is baked there: removing or changing the actor in the map does not change it. Only
what is needed to take a baked actor's collision away is decoded (docs/FORMATS.md).

- Header: "Phive" magic; u32 at 0x10 / 0x14: start / end of the actor link table.
- Actor link, 32 bytes: u32 first and u32 last instance index (0xFFFFFFFF: none), u64 actor hash, u32 SRTHash,
  12 zero bytes.
- Instance of the compound shape (in a Havok tagfile), 64 bytes: rotation quaternion (4 floats); translation
  (3 floats) + u32 flags; scale (3 floats) + u32 0xFFFF0000 | index; u32 shape offset + 12 zero bytes.
"""

from __future__ import annotations

import struct
from typing import Iterable

LINK_SIZE, INSTANCE_SIZE = 32, 64
NO_INSTANCE = 0xFFFFFFFF
# how far down a removed instance goes: the compound's search tree is not rebuilt, a query still reaching the old place
# then tests the shape where it now is, and misses it
SINK = 10_000.0


def links(data: bytes) -> dict[int, tuple[int, int]]:
    """{actor hash: (first, last instance index)} of the actors with baked collision in this cell."""
    if data[:5] != b"Phive":
        raise ValueError("not a Phive file")
    start, end = struct.unpack_from("<II", data, 0x10)
    out = {}
    for off in range(start, end - LINK_SIZE + 1, LINK_SIZE):
        first, last, actor = struct.unpack_from("<IIQ", data, off)
        if actor and first != NO_INSTANCE:
            out[actor] = (first, last)
    return out


def instance_offset(data: bytes, index: int) -> int:
    """Offset of the only instance record numbered `index`."""
    needle = struct.pack("<I", 0xFFFF0000 | index)
    found = []
    pos = data.find(needle)
    while pos >= 0:
        off = pos - 44
        if off >= 0 and off % 16 == 0 and off + INSTANCE_SIZE <= len(data) and data[off + 52:off + 64] == bytes(12):
            quat = struct.unpack_from("<4f", data, off)
            if abs(sum(q * q for q in quat) - 1) < 1e-2:
                found.append(off)
        pos = data.find(needle, pos + 1)
    if len(found) != 1:
        raise ValueError(f"static compound: {len(found)} records for instance {index}")
    return found[0]


def instances(data: bytes, actor: int) -> list[int]:
    """Offsets of an actor's instance records."""
    table = links(data)
    if actor not in table:
        raise KeyError(f"static compound: no baked collision for actor {actor}")
    first, last = table[actor]
    return [instance_offset(data, i) for i in range(first, last + 1)]


def translation(data: bytes, offset: int) -> tuple[float, float, float]:
    """Position of the instance record at `offset` (world coordinates)."""
    return struct.unpack_from("<3f", data, offset + 16)


def remove_actors(data: bytes, actors: Iterable[int]) -> bytes:
    """The file with the baked collision of these actors taken away (same size)."""
    out = bytearray(data)
    for actor in actors:
        for off in instances(data, actor):
            struct.pack_into("<f", out, off + 20, translation(data, off)[1] - SINK)
    return bytes(out)
