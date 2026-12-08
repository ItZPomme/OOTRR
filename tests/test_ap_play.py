"""Archipelago's client, the bridge's side (`ap_play.ItemsHub` / `HubLink`), without Archipelago or Longshot."""

from __future__ import annotations

import queue
import unittest
from collections import namedtuple

from ootrr import ap_logic, ap_play, ap_slot
from ootrr import mw_protocol as P

TABLE = ap_logic.load_table()
NetworkItem = namedtuple("NetworkItem", "item location player flags")


def _slot() -> ap_slot.ApSlot:
    return ap_slot.from_json({"game": ap_logic.GAME, "format": ap_slot.FORMAT, "slot": 2, "seed_name": "S1",
                              "players": {"1": "Hiker", "2": "Pomme"}, "settings": {}, "seed": 1, "fixed": {},
                              "placements": {}})


def _id(actor: str) -> int:
    return TABLE.item_ids[TABLE.name(actor)]


class HubTest(unittest.TestCase):
    def setUp(self) -> None:
        self.sent: list[dict] = []
        self.hub = ap_play.ItemsHub(_slot(), self.sent.append, lambda loc, finder: f"L{loc}/{finder}", TABLE)
        self.inbox: queue.Queue = queue.Queue()

    def _drain(self) -> list[list[str]]:
        out = []
        while not self.inbox.empty():
            out.append(self.inbox.get())
        return out

    def test_welcome_and_items(self) -> None:
        self.hub.set_items([NetworkItem(_id("Item_Hookshot"), 9, 1, 1)])  # before the bridge runs
        link = self.hub.new_link(self.inbox)
        link.send(P.HELLO, P.PROTOCOL, "S1", 2)
        link.send(P.SYNC, 0)
        self.assertEqual(self._drain(), [[P.WELCOME, "2", "2", "Hiker", "Pomme"],
                                         [P.ITEM, "0", "1", "Item_Hookshot", "L9/1"]])
        # a new item: only that one; from the server (slot 0): our own slot
        self.hub.set_items([NetworkItem(_id("Item_Hookshot"), 9, 1, 1), NetworkItem(_id("Item_Longshot"), -2, 0, 1)])
        self.assertEqual(self._drain(), [[P.ITEM, "1", "2", "Item_Longshot", "L-2/2"]])
        # the game counts 1: item 1 again
        link.send(P.SYNC, 1)
        self.assertEqual([m[1] for m in self._drain()], ["1"])

    def test_resync_sends_everything(self) -> None:
        link = self.hub.new_link(self.inbox)
        self.hub.set_items([(_id("Item_Hookshot"), 9, 1)])
        self._drain()
        self.hub.set_items([(_id("Item_Longshot"), 3, 1)])  # another list (index 0 again)
        self.assertEqual([m[:4] for m in self._drain()], [[P.ITEM, "0", "1", "Item_Longshot"]])
        link.close()
        self.hub.set_items([(_id("Item_Longshot"), 3, 1), (_id("Item_Hookshot"), 4, 1)])
        self.assertEqual(self._drain(), [])  # no bridge: nothing sent, given at its SYNC

    def test_unknown_item_is_an_error(self) -> None:
        self.hub.new_link(self.inbox)
        self.hub.set_items([(1, 9, 1)])
        self.assertEqual(self._drain()[0][:2], [P.ERROR, "item"])

    def test_check_and_goal(self) -> None:
        link = self.hub.new_link(self.inbox)
        name, loc = next(iter(TABLE.location_ids.items()))
        link.send(P.CHECK, name)
        link.send(P.CHECK, "no such location")
        link.send(P.GOAL)
        self.assertEqual(self.sent, [{"cmd": "LocationChecks", "locations": [loc]},
                                     {"cmd": "StatusUpdate", "status": ap_play.CLIENT_GOAL}])
        self.assertTrue(self.hub.goal)

    def test_boss_reward_to_data_storage(self) -> None:
        self.hub.team = lambda: 1
        link = self.hub.new_link(self.inbox)
        link.send(P.REWARD, "Item_Stone_Water")
        self.assertEqual(self.sent[-1]["key"], f"ootrr_rewards_1_{self.hub.ap.slot}")
        self.assertEqual(self.sent[-1]["operations"], [{"operation": "update", "value": {"Item_Stone_Water": True}}])

    def test_death_link(self) -> None:
        deaths: list[str] = []
        self.hub.send_death = deaths.append
        self.hub.death("Hiker", "lost")  # no bridge running: dropped
        link = self.hub.new_link(self.inbox)
        link.send(P.DEATH, "died.")
        self.hub.death("Hiker", "Hiker	fell down.")
        self.assertEqual(deaths, ["died."])
        self.assertEqual(self._drain(), [[P.DEATH, "Hiker", "Hiker fell down."]])

    def test_stamp_follows_the_seed_data(self) -> None:
        a, b = _slot(), _slot()
        self.assertEqual(ap_play.stamp(a), ap_play.stamp(b))
        b.raw["seed"] = 2
        self.assertNotEqual(ap_play.stamp(a), ap_play.stamp(b))


if __name__ == "__main__":
    unittest.main()
