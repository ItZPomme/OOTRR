"""The Archipelago client: protocol translation (`ap_client.ApSession`) and WebSocket frames, without a server."""

from __future__ import annotations

import os
import unittest
import zlib

from ootrr import ap_logic, ap_slot
from ootrr import mw_protocol as P
from ootrr.ap_client import CLIENT_GOAL, ITEMS_HANDLING, ApSession
from ootrr.websocket_client import TAIL, _Reader, accept_key, encode_frame

TABLE = ap_logic.load_table()
OTHER = "A Short Hike"


def _slot(**extra) -> ap_slot.ApSlot:
    return ap_slot.from_json({"game": ap_logic.GAME, "format": ap_slot.FORMAT, "slot": 1, "seed_name": "S1",
                              "players": {"1": "Pomme", "2": "Hiker"}, "settings": {}, "seed": 1, "fixed": {},
                              "placements": {}, **extra})


class SessionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.out: list[dict] = []
        self.bridge: list[list[str]] = []
        self.s = ApSession(_slot(), self.out.append, lambda f: self.bridge.append([str(x) for x in f]), "pw", TABLE)

    def _connect(self) -> None:
        self.s.on_server([{"cmd": "RoomInfo", "seed_name": "S1", "games": [ap_logic.GAME, OTHER]}])
        self.s.on_bridge([P.HELLO, P.PROTOCOL, "S1", 1])
        self.s.on_server([{"cmd": "DataPackage", "data": {"games": {
            OTHER: {"item_name_to_id": {"Golden Feather": 5}, "location_name_to_id": {"Beach Chest": 9}}}}}])
        self.s.on_server([{"cmd": "Connected", "slot": 1,
                           "players": [{"slot": 1, "alias": "Pomme"}, {"slot": 2, "alias": "Hiker"}],
                           "slot_info": {"1": {"game": ap_logic.GAME}, "2": {"game": OTHER}}}])

    def test_connect_waits_for_the_data_package(self) -> None:
        self._connect()
        cmds = [p["cmd"] for p in self.out]
        self.assertEqual(cmds, ["GetDataPackage", "Connect"])
        connect = self.out[1]
        self.assertEqual((connect["name"], connect["password"], connect["items_handling"]),
                         ("Pomme", "pw", ITEMS_HANDLING))
        self.assertEqual(self.bridge, [[P.WELCOME, "1", "2", "Pomme", "Hiker"]])

    def test_other_seed_is_refused(self) -> None:
        self.s.on_server([{"cmd": "RoomInfo", "seed_name": "S2", "games": []}])
        self.assertEqual(self.bridge[0][:2], [P.ERROR, P.E_ROOM])
        self.assertEqual(self.out, [])

    def test_refused_connection(self) -> None:
        self.s.on_server([{"cmd": "ConnectionRefused", "errors": ["InvalidPassword"]}])
        self.assertEqual(self.bridge[0][0], P.ERROR)
        self.assertIn("InvalidPassword", self.bridge[0][2])

    def test_received_items_and_sync(self) -> None:
        self._connect()
        self.bridge.clear()
        hookshot = TABLE.item_ids[TABLE.name("Item_Hookshot")]
        bow = TABLE.item_ids[TABLE.name("Item_Longshot")]
        self.s.on_server([{"cmd": "ReceivedItems", "index": 0,
                           "items": [{"item": hookshot, "location": 9, "player": 2, "flags": 1}]}])
        self.assertEqual(self.bridge, [[P.ITEM, "0", "2", "Item_Hookshot", "Beach Chest"]])
        # start inventory: the server's (slot 0), given as our own
        self.s.on_server([{"cmd": "ReceivedItems", "index": 1,
                           "items": [{"item": bow, "location": -2, "player": 0, "flags": 1}]}])
        self.assertEqual(self.bridge[-1], [P.ITEM, "1", "1", "Item_Longshot", "Starting Inventory"])
        self.bridge.clear()
        self.s.on_bridge([P.SYNC, 1])  # the game counts 1: item 1 again
        self.assertEqual([m[1] for m in self.bridge], ["1"])
        # a gap: everything asked again
        self.s.on_server([{"cmd": "ReceivedItems", "index": 5, "items": []}])
        self.assertEqual(self.out[-1], {"cmd": "Sync"})

    def test_check_goal_and_print(self) -> None:
        self._connect()
        self.bridge.clear()
        name, loc = next(iter(TABLE.location_ids.items()))
        self.s.on_bridge([P.CHECK, name])
        self.s.on_bridge([P.GOAL])
        self.assertEqual(self.out[-2:], [{"cmd": "LocationChecks", "locations": [loc]},
                                         {"cmd": "StatusUpdate", "status": CLIENT_GOAL}])
        self.s.on_server([{"cmd": "PrintJSON", "data": [
            {"type": "player_id", "text": "2"}, {"text": " sent "}, {"type": "item_id", "text": "5", "player": 2},
            {"text": " ("}, {"type": "location_id", "text": "9", "player": 2}, {"text": ")"}]}])
        self.assertEqual(self.bridge, [[P.INFO, "Hiker sent Golden Feather (Beach Chest)"]])

    def test_boss_reward_to_data_storage(self) -> None:
        self._connect()
        self.s.on_server([{"cmd": "Connected", "slot": 1, "team": 2, "players": [], "slot_info": {}}])
        self.s.on_bridge([P.REWARD, "Item_Medal_Forest"])
        self.assertEqual(self.out[-1], {"cmd": "Set", "key": "ootrr_rewards_2_1", "default": {}, "want_reply": False,
                                        "operations": [{"operation": "update",
                                                        "value": {"Item_Medal_Forest": True}}]})

    def test_death_link_off(self) -> None:
        self._connect()
        self.assertEqual(self.out[1]["tags"], [])
        self.bridge.clear()
        self.s.on_bridge([P.DEATH, "died."])
        self.s.on_server([{"cmd": "Bounced", "tags": ["DeathLink"], "data": {"time": 1.0, "source": "Hiker"}}])
        self.assertEqual(self.out[2:], [])
        self.assertEqual(self.bridge, [])

    def test_death_link(self) -> None:
        self.s = ApSession(_slot(death_link=True), self.out.append,
                           lambda f: self.bridge.append([str(x) for x in f]), "pw", TABLE)
        self._connect()
        self.assertEqual(self.out[1]["tags"], ["DeathLink"])
        self.bridge.clear()
        self.s.on_bridge([P.DEATH, "died."])
        bounce = self.out[-1]
        self.assertEqual((bounce["cmd"], bounce["tags"], bounce["data"]["source"], bounce["data"]["cause"]),
                         ("Bounce", ["DeathLink"], "Pomme", "Pomme died."))
        self.s.on_server([{"cmd": "Bounced", "tags": ["DeathLink"], "data": bounce["data"]}])  # our own, back
        self.s.on_server([{"cmd": "Bounced", "tags": ["DeathLink"],
                           "data": {"time": 2.0, "source": "Hiker", "cause": "Hiker fell	down."}}])
        self.s.on_server([{"cmd": "Bounced", "tags": ["Other"], "data": {"time": 3.0, "source": "X"}}])
        self.assertEqual(self.bridge, [[P.DEATH, "Hiker", "Hiker fell down."]])


class FrameTest(unittest.TestCase):
    class _Sock:
        def __init__(self, data: bytes) -> None:
            self.data = data

        def recv(self, n: int) -> bytes:
            out, self.data = self.data[:n], self.data[n:]
            return out

    def test_accept_key(self) -> None:  # RFC 6455's example
        self.assertEqual(accept_key("dGhlIHNhbXBsZSBub25jZQ=="), "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")

    def test_masked_round_trip(self) -> None:
        for size in (5, 300, 70000):
            payload = os.urandom(size)
            fin, rsv1, op, out = _Reader(self._Sock(encode_frame(1, payload, b"\x01\x02\x03\x04", True))).frame()
            self.assertEqual((fin, rsv1, op, out), (True, True, 1, payload))

    def test_deflate_tail(self) -> None:
        comp = zlib.compressobj(9, zlib.DEFLATED, -15)
        data = comp.compress(b"hello") + comp.flush(zlib.Z_SYNC_FLUSH)
        self.assertTrue(data.endswith(TAIL))
        self.assertEqual(zlib.decompressobj(-15).decompress(data[:-4] + TAIL), b"hello")


if __name__ == "__main__":
    unittest.main()
