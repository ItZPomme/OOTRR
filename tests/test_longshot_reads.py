"""Batched GameData reads (`Longshot.get_ints` / `get_bools`) against a fake guest memory: same values as the
one-by-one reads, with hash collisions in the open-addressing table and names that do not exist."""

from __future__ import annotations

import struct
import unittest

from ootrr import longshot_control as lc
from ootrr.formats.gamedata import flag_hash


class FakeMemory(lc.Longshot):
    """A Longshot whose pipe is a dict of guest memory; mem_read_many answers like Longshot v4.0.0 (64 ranges at
    most, one range answered as a mem_read)."""

    def __init__(self, ints: dict[str, int], bools: dict[str, bool], size: int = 7) -> None:  # noqa: D107
        self.mem: dict[int, int] = {}  # address -> byte (0 elsewhere)
        self.calls: list[str] = []
        ptr, mgr = 0x100, 0x200
        self._put(lc.MAIN + lc.GAMEDATA_MANAGER_PTR, struct.pack("<Q", ptr))
        self._put(ptr, struct.pack("<Q", mgr))
        self._table(mgr, lc.INT_TABLE, lc.INT_TABLE_SIZE, lc.INT_ENTRIES, lc.INT_ENTRY_SIZE, 0x2000, 0x3000, size,
                    {n: struct.pack("<i", v) for n, v in ints.items()}, lc.INT_VALUE)
        self._table(mgr, lc.BOOL_TABLE, lc.BOOL_TABLE_SIZE, lc.BOOL_ENTRIES, lc.BOOL_ENTRY_SIZE, 0x5000, 0x6000,
                    size, {n: bytes([v]) for n, v in bools.items()}, lc.BOOL_VALUE)

    def _put(self, a: int, data: bytes) -> None:
        for k, b in enumerate(data):
            self.mem[a + k] = b

    def _table(self, mgr, table_off, size_off, entries_off, entry_size, table, entries, size, values, value_off):
        self._put(mgr + table_off, struct.pack("<Q", table))
        self._put(mgr + size_off, struct.pack("<I", size))
        self._put(mgr + entries_off, struct.pack("<Q", entries))
        for index, (name, value) in enumerate(values.items()):
            h = flag_hash(name)
            i = h % size
            while int(self._read(table + i * 8, 4), 16):
                i = (i + 1) % size
            self._put(table + i * 8, struct.pack("<II", h, index))
            self._put(entries + index * entry_size + value_off, value)

    def _read(self, a: int, n: int) -> str:
        return bytes(self.mem.get(a + k, 0) for k in range(n)).hex()

    def call(self, cmd, **args):
        self.calls.append(cmd)
        if cmd == "mem_read":
            return {"ok": True, "data": self._read(args["addr"], args["size"])}
        if cmd == "mem_read_many":
            ranges = args["ranges"]
            assert len(ranges) <= 64, "more than 64 ranges"
            out = [{"addr": r["addr"], "size": r["size"], "data": self._read(r["addr"], r["size"])} for r in ranges]
            return {"ok": True, **out[0]} if len(out) == 1 else {"ok": True, "ranges": out}
        raise AssertionError(cmd)


class BatchedReadsTest(unittest.TestCase):
    def test_same_as_one_by_one(self) -> None:
        ints = {f"Int.{i}": i * 3 - 7 for i in range(6)}  # 6 in a 7-slot table: collisions
        bools = {"Bool.A": True, "Bool.B": False}
        game = FakeMemory(ints, bools)
        names = [*ints, "No.Such.Int"]
        self.assertEqual(game.get_ints(names), {n: game.get_int(n) for n in names})
        self.assertEqual(game.get_ints(names), {**ints, "No.Such.Int": None})
        self.assertEqual(game.get_bools(["Bool.A", "Bool.B", "Int.0"]), {"Bool.A": True, "Bool.B": False, "Int.0": None})
        self.assertEqual(game.get_ints(["Int.2"]), {"Int.2": -1})  # one range: answered as a mem_read

    def test_many_names(self) -> None:
        ints = {f"Int.{i}": i for i in range(200)}
        game = FakeMemory(ints, {}, size=401)
        game.calls.clear()
        self.assertEqual(game.get_ints(list(ints)), ints)
        self.assertLess(len(game.calls), 30)  # 200 names one by one: ~1000 calls


if __name__ == "__main__":
    unittest.main()
