"""Shared layout of the Switch resource files BFRES (models) and BNTX (textures): header, relocation table,
string pool and name dictionaries.

Only what OoTRR needs to edit a game file in place: read the pointer slots (relocation table `_RLT`), rename
strings without changing their length, rebuild the name dictionaries whose keys changed, and grow a region of
the file (new bytes inserted at an offset, every pointer and table after it moved).

Header (both formats, little endian): magic (8), version u32, BOM u16, alignment u8, address size u8,
file name offset u32 (the characters; length u16 just before), flags u16, first block offset u16,
relocation table offset u32 @0x18, file size u32 @0x1C.
"""

from __future__ import annotations

import struct
from typing import Callable


def dict_bit(key: bytes, b: int) -> int:
    """Bit `b` of a dictionary key: bytes counted from the end of the string, bits from the lowest."""
    i = b >> 3
    return (key[len(key) - 1 - i] >> (b & 7)) & 1 if i < len(key) else 0


def build_dict(keys: list[bytes]) -> list[tuple[int, int, int]]:
    """(reference bit, left, right) of the root node then of each key, as the game's dictionaries store them
    (a Patricia tree on the key bits; the root has reference -1 and the empty key). Checked against every
    dictionary of game files (tests/test_ap_model.py with a RomFS)."""
    nodes: list[list] = [[-1, 0, 0, b""]]

    def child(i: int, key: bytes) -> int:
        return nodes[i][2] if dict_bit(key, nodes[i][0]) else nodes[i][1]

    for key in keys:
        prev, cur = 0, nodes[0][1]
        while nodes[cur][0] > nodes[prev][0]:
            prev, cur = cur, child(cur, key)
        other = nodes[cur][3]
        bit = next((k for k in range(max(len(other), len(key)) * 8) if dict_bit(other, k) != dict_bit(key, k)), None)
        if bit is None:
            raise ValueError(f"duplicate dictionary key {key!r}")
        prev, cur = 0, nodes[0][1]
        while nodes[prev][0] < nodes[cur][0] < bit:
            prev, cur = cur, child(cur, key)
        new = len(nodes)
        nodes.append([bit, new, cur] if not dict_bit(key, bit) else [bit, cur, new])
        nodes[-1].append(key)
        if prev == 0:
            nodes[0][1] = new
        elif dict_bit(key, nodes[prev][0]):
            nodes[prev][2] = new
        else:
            nodes[prev][1] = new
    return [(n[0] & 0xFFFFFFFF, n[1], n[2]) for n in nodes]


class NxRes:
    """A BFRES or BNTX file, editable in place (`data` is a bytearray)."""

    def __init__(self, data: bytes) -> None:
        self.data = bytearray(data)
        self._read_relocations()

    # --- raw access
    def u16(self, o: int) -> int:
        return struct.unpack_from("<H", self.data, o)[0]

    def u32(self, o: int) -> int:
        return struct.unpack_from("<I", self.data, o)[0]

    def u64(self, o: int) -> int:
        return struct.unpack_from("<Q", self.data, o)[0]

    def put(self, fmt: str, o: int, *values) -> None:
        struct.pack_into("<" + fmt, self.data, o, *values)

    def string(self, ptr: int) -> str:
        """String at a string pointer (the pointer is to the u16 length)."""
        n = self.u16(ptr)
        return bytes(self.data[ptr + 2:ptr + 2 + n]).decode("utf-8")

    def ptr_string(self, o: int) -> str:
        return self.string(self.u64(o))

    # --- relocation table
    @property
    def rlt(self) -> int:
        return self.u32(0x18)

    def _read_relocations(self) -> None:
        rlt = self.rlt
        if bytes(self.data[rlt:rlt + 4]) != b"_RLT":
            raise ValueError("no relocation table")
        count = self.u32(rlt + 8)
        self.sections = [list(struct.unpack_from("<QIIII", self.data, rlt + 16 + 24 * i)) for i in range(count)]
        first = rlt + 16 + 24 * count
        self.entries = [list(struct.unpack_from("<IHBB", self.data, first + 8 * i))
                        for i in range(sum(s[4] for s in self.sections))]

    def slots(self) -> list[int]:
        """File offsets of every pointer the relocation table lists."""
        out = []
        for offset, structs, count, stride in self.entries:
            for s in range(structs):
                out += [offset + (s * (count + stride) + k) * 8 for k in range(count)]
        return out

    def _write_relocations(self) -> None:
        rlt = self.rlt
        for i, sec in enumerate(self.sections):
            self.put("QIIII", rlt + 16 + 24 * i, *sec)
        first = rlt + 16 + 24 * len(self.sections)
        for i, e in enumerate(self.entries):
            self.put("IHBB", first + 8 * i, *e)

    def insert(self, at: int, size: int) -> None:
        """Insert `size` zero bytes at file offset `at` (inside or at the end of a relocation section):
        pointers to `at` or after, relocation sections and entries after it, the relocation table and the file
        size move; the section holding `at` grows. Blocks whose size spans `at` are the caller's business."""
        slots = self.slots()
        for slot in slots:
            value = self.u64(slot)
            if value >= at:
                self.put("Q", slot, value + size)
        grown = False
        for sec in self.sections:
            if not grown and sec[1] < at <= sec[1] + sec[2]:  # the section that ends at or holds `at` grows
                sec[2] += size
                grown = True
            elif sec[1] >= at:
                sec[1] += size
        if not grown:
            raise ValueError(f"offset {at:#x} is in no relocation section")
        for e in self.entries:
            if e[0] >= at:
                e[0] += size
        # blocks (magic, u32 next block offset, u32 block size, both from the block's start) chained from the
        # header's first block: the one that spans `at` grows
        block = self.u16(0x16)
        while block and block < at:
            nxt, length = self.u32(block + 4), self.u32(block + 8)
            if block < at <= block + length:
                self.put("I", block + 8, length + size)
            if nxt and block < at <= block + nxt:
                self.put("I", block + 4, nxt + size)
            block = block + nxt if nxt else 0
        self.data[at:at] = bytes(size)
        self.put("I", 0x18, self.rlt + size)
        self.put("I", 0x1C, len(self.data))
        self.put("I", self.rlt + 4, self.rlt)
        self._write_relocations()

    # --- strings
    def string_pool(self) -> dict[int, str]:
        """{pointer: string} of the `_STR` block (u32 count at +0x10, then u16 length, characters, NUL,
        aligned on 2)."""
        start = self.data.find(b"_STR")
        if start < 0:
            return {}
        count = self.u32(start + 0x10)
        out, p = {}, start + 0x14
        for _ in range(count + 1):  # + the empty string first
            n = self.u16(p)
            out[p] = bytes(self.data[p + 2:p + 2 + n]).decode("utf-8")
            p += 2 + n + 1
            p += p & 1
        return out

    def dicts(self) -> list[int]:
        """Offsets of the name dictionaries the pointers lead to (magic 0 or "_DIC", count, root node with
        reference -1 and the empty key)."""
        out = set()
        pool = self.string_pool()
        for slot in self.slots():
            t = self.u64(slot)
            if t + 0x18 > len(self.data) or bytes(self.data[t:t + 4]) not in (b"\0\0\0\0", b"_DIC"):
                continue
            n = self.u32(t + 4)
            if 0 < n < 0x10000 and self.u32(t + 8) == 0xFFFFFFFF and self.u64(t + 16) in pool \
                    and pool[self.u64(t + 16)] == "":
                out.add(t)
        return sorted(out)

    def dict_keys(self, t: int) -> list[str]:
        return [self.ptr_string(t + 8 + 16 * i + 8) for i in range(1, self.u32(t + 4) + 1)]

    def rebuild_dict(self, t: int) -> None:
        keys = [k.encode() for k in self.dict_keys(t)]
        for i, (ref, left, right) in enumerate(build_dict(keys)):
            self.put("IHH", t + 8 + 16 * i, ref, left, right)

    def rename(self, old: str, new: str, only: Callable[[str], bool] | None = None) -> list[str]:
        """Replace `old` with `new` (same length) in the strings of the pool (those `only` accepts, default every
        one; the file name is one), and rebuild the dictionaries that hold a renamed key. Returns the renamed
        strings (before)."""
        if len(old.encode()) != len(new.encode()):
            raise ValueError("a renamed string keeps its length")
        renamed = []
        for p, s in self.string_pool().items():
            if old in s and (only is None or only(s)):
                n = s.replace(old, new).encode()
                self.data[p + 2:p + 2 + len(n)] = n
                renamed.append(s)
        for t in self.dicts():
            if any(k.replace(new, old) in renamed for k in self.dict_keys(t)):
                self.rebuild_dict(t)
        return renamed

    def check_dicts(self) -> list[int]:
        """Dictionaries whose nodes differ from build_dict (none in a sound file)."""
        bad = []
        for t in self.dicts():
            keys = [k.encode() for k in self.dict_keys(t)]
            stored = [struct.unpack_from("<IHH", self.data, t + 8 + 16 * i) for i in range(len(keys) + 1)]
            if stored != build_dict(keys):
                bad.append(t)
        return bad
