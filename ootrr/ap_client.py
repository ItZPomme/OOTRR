"""The Longshot bridge on an Archipelago server: Archipelago's JSON protocol (WebSocket) spoken as the multiworld
protocol (`mw_protocol`), so `tools.mw_longshot.Bridge` runs unchanged (docs/ARCHIPELAGO.md).

    python -m ootrr.tools.mw_longshot AP_<seed>_P1_Pomme.apootrr --server archipelago.gg:38281

Bridge -> Archipelago
    HELLO          -> Connect (after RoomInfo and the data package; items_handling 0b111: every item, see below; the
                      bridge skips our own items whose location the game already reported: it gave them itself)
    CHECK <loc>    -> LocationChecks
    SYNC <count>   -> the received items from <count> are sent again to the bridge (ITEM)
    GOAL           -> StatusUpdate (goal)
    DEATH <cause>  -> Bounce (DeathLink), when the player's YAML turned `death_link` on (tag DeathLink at Connect)
    REWARD <actor> -> Set of the data storage key `ap_logic.rewards_key` (boss rewards, for the trackers)
Archipelago -> bridge
    Connected          -> WELCOME
    ConnectionRefused  -> ERROR
    ReceivedItems      -> ITEM <index> <from slot> <actor> <location> (from slot 0, the server: our own slot)
    PrintJSON          -> INFO <text>
    Bounced DeathLink  -> DEATH <source> <cause> (not our own: its time is the last one we sent)

Only the locations holding another player's item are watched by the bridge (`multiworld.remote_watch`): the server
learns of our own items' locations only through the other players' needs (no release / collect of our world yet).
"""

from __future__ import annotations

import json
import queue
import threading
import time
import uuid
from typing import Any, Callable, Iterable

from . import ap_logic
from . import mw_protocol as P
from .ap_slot import ApSlot

ITEMS_HANDLING = 0b111  # items from other worlds, our own (given by the bridge unless the game gave them) + the start inventory
DEATH_LINK = "DeathLink"
CLIENT_VERSION = {"major": 0, "minor": 6, "build": 0, "class": "Version"}
CLIENT_GOAL = 30
SPECIAL_LOCATIONS = {-1: "Cheat Console", -2: "Starting Inventory"}


def death_link(ap: ApSlot) -> bool:
    """The player's YAML turned DeathLink on (the APWorld's `death_link` option, in the .apootrr / slot data)."""
    return bool(ap.raw.get("death_link"))


def clean_text(text: Any) -> str:
    """One protocol field: no tab or line break."""
    return " ".join(str(text or "").split())


class ApSession:
    """The translation, without I/O: `to_server(packet)` sends one Archipelago packet, `to_bridge(fields)` gives the
    bridge one multiworld message. Feed it the server's packets (`on_server`) and the bridge's messages
    (`on_bridge`)."""

    def __init__(self, ap: ApSlot, to_server: Callable[[dict[str, Any]], None],
                 to_bridge: Callable[[list[str]], None], password: str | None = None,
                 table: ap_logic.Table | None = None) -> None:
        self.ap, self.to_server, self.to_bridge, self.password = ap, to_server, to_bridge, password
        self.table = table or ap_logic.load_table()
        self.uuid = uuid.uuid4().hex
        self.room: dict[str, Any] | None = None
        self.package: dict[str, dict[str, Any]] | None = None  # game -> its data package
        self.hello = False  # HELLO from the bridge, Connect not sent yet
        self.connected = False
        self.team = 0  # from Connected
        self.games: dict[int, str] = {}  # slot -> game
        self.players: dict[int, str] = {}  # slot -> alias
        self.items: list[dict[str, Any]] = []  # every ReceivedItems item, by index
        self.death_link = death_link(ap)
        self.last_death: float | None = None  # time of the last DeathLink we sent (the server bounces it back too)

    # ---- names ----
    def _names(self, game: str, kind: str) -> dict[int, str]:
        cache = (self.package or {}).get(game)
        if cache is None:
            return {}
        key = f"_{kind}_names"
        if key not in cache:
            cache[key] = {int(v): k for k, v in cache.get(f"{kind}_name_to_id", {}).items()}
        return cache[key]

    def item_name(self, game: str, item_id: int) -> str:
        name = self._names(game, "item").get(item_id)
        if name is None and game == ap_logic.GAME:
            name = next((n for n, i in self.table.item_ids.items() if i == item_id), None)
        return name or f"Item {item_id}"

    def location_name(self, game: str, location_id: int) -> str:
        if location_id in SPECIAL_LOCATIONS:
            return SPECIAL_LOCATIONS[location_id]
        name = self._names(game, "location").get(location_id)
        if name is None and game == ap_logic.GAME:
            name = next((n for n, i in self.table.location_ids.items() if i == location_id), None)
        return name or f"Location {location_id}"

    def location_id(self, name: str) -> int | None:
        ids = ((self.package or {}).get(ap_logic.GAME) or {}).get("location_name_to_id") or self.table.location_ids
        value = ids.get(name)
        return None if value is None else int(value)

    def player_name(self, slot: int) -> str:
        if slot == 0:
            return "Archipelago"
        return self.players.get(slot) or (self.ap.data.names[slot - 1] if 0 < slot <= len(self.ap.data.names)
                                          else f"Player {slot}")

    # ---- server -> bridge ----
    def on_server(self, packets: Iterable[dict[str, Any]]) -> None:
        for packet in packets:
            handler = getattr(self, f"_on_{packet.get('cmd')}", None)
            if handler is not None:
                handler(packet)

    def _on_RoomInfo(self, packet: dict[str, Any]) -> None:
        self.room = packet
        if packet.get("seed_name") != self.ap.seed_name:
            self.to_bridge([P.ERROR, P.E_ROOM, f"this server hosts the seed {packet.get('seed_name')}, your file is "
                                               f"for the seed {self.ap.seed_name}"])
            return
        self.to_server({"cmd": "GetDataPackage", "games": list(packet.get("games") or [ap_logic.GAME])})

    def _on_DataPackage(self, packet: dict[str, Any]) -> None:
        games = (packet.get("data") or {}).get("games") or {}
        self.package = {**(self.package or {}), **games}
        self._connect()

    def _connect(self) -> None:
        if not self.hello or self.package is None:
            return
        self.hello = False
        self.to_server({"cmd": "Connect", "password": self.password or "", "game": ap_logic.GAME,
                        "name": self.ap.data.names[self.ap.slot - 1], "uuid": self.uuid, "version": CLIENT_VERSION,
                        "items_handling": ITEMS_HANDLING, "tags": [DEATH_LINK] if self.death_link else [],
                        "slot_data": False})

    def _on_Connected(self, packet: dict[str, Any]) -> None:
        if int(packet.get("slot", -1)) != self.ap.slot:
            self.to_bridge([P.ERROR, P.E_SLOT, f"connected as slot {packet.get('slot')}, your file is slot "
                                               f"{self.ap.slot}'s"])
            return
        for info in packet.get("players") or []:
            self.players[int(info["slot"])] = str(info.get("alias") or info.get("name"))
        for slot, info in (packet.get("slot_info") or {}).items():
            self.games[int(slot)] = str(info.get("game", ""))
        self.connected = True
        self.team = int(packet.get("team", 0) or 0)
        names = [self.player_name(i) for i in range(1, len(self.ap.data.names) + 1)]
        self.to_bridge([P.WELCOME, self.ap.slot, len(names), *names])

    def _on_ConnectionRefused(self, packet: dict[str, Any]) -> None:
        errors = packet.get("errors") or ["refused"]
        self.to_bridge([P.ERROR, "refused", "Archipelago refused the connection: " + ", ".join(map(str, errors))])

    def _on_ReceivedItems(self, packet: dict[str, Any]) -> None:
        index, items = int(packet.get("index", 0)), list(packet.get("items") or [])
        if index == 0:
            self.items = items
            start = 0
        elif index == len(self.items):
            self.items.extend(items)
            start = index
        else:  # a gap (or an older copy): ask for everything again
            self.to_server({"cmd": "Sync"})
            return
        self._send_items(start)

    def _send_items(self, start: int) -> None:
        for i in range(max(start, 0), len(self.items)):
            item = self.items[i]
            name = self.item_name(ap_logic.GAME, int(item["item"]))
            try:
                actor = self.table.actor(name)
            except KeyError:
                self.to_bridge([P.ERROR, "item", f"unknown item {name!r} (id {item['item']}): update OoTRR to the "
                                                 "version of the .apworld this seed was generated with"])
                return
            finder = int(item.get("player", 0))
            location = self.location_name(self.games.get(finder, ""), int(item.get("location", 0)))
            self.to_bridge([P.ITEM, i, finder or self.ap.slot, actor, location])

    def _on_PrintJSON(self, packet: dict[str, Any]) -> None:
        text = self.render(packet.get("data") or [])
        if text.strip():
            self.to_bridge([P.INFO, text.replace("\t", " ").replace("\n", " ")])

    def _on_Bounced(self, packet: dict[str, Any]) -> None:
        data = packet.get("data") or {}
        if not self.death_link or DEATH_LINK not in (packet.get("tags") or []) or data.get("time") == self.last_death:
            return
        self.to_bridge([P.DEATH, str(data.get("source") or "Someone"), clean_text(data.get("cause"))])

    def render(self, parts: Iterable[dict[str, Any]]) -> str:
        out = []
        for part in parts:
            kind, text = part.get("type", "text"), str(part.get("text", ""))
            try:
                if kind == "player_id":
                    text = self.player_name(int(text))
                elif kind == "item_id":
                    text = self.item_name(self.games.get(int(part.get("player", 0)), ""), int(text))
                elif kind == "location_id":
                    text = self.location_name(self.games.get(int(part.get("player", 0)), ""), int(text))
            except ValueError:
                pass
            out.append(text)
        return "".join(out)

    # ---- bridge -> server ----
    def on_bridge(self, fields: list[object]) -> None:
        cmd, args = str(fields[0]), [str(f) for f in fields[1:]]
        if cmd == P.HELLO:
            self.hello = True
            self._connect()
        elif cmd == P.CHECK:
            loc = self.location_id(args[0])
            if loc is not None:
                self.to_server({"cmd": "LocationChecks", "locations": [loc]})
        elif cmd == P.SYNC:
            self._send_items(int(args[0]))
        elif cmd == P.GOAL:
            self.to_server({"cmd": "StatusUpdate", "status": CLIENT_GOAL})
        elif cmd == P.DEATH and self.death_link:
            self.last_death = time.time()
            name = self.ap.data.names[self.ap.slot - 1]
            self.to_server({"cmd": "Bounce", "tags": [DEATH_LINK],
                            "data": {"time": self.last_death, "source": name,
                                     "cause": f"{name} {args[0]}" if args and args[0] else f"{name} died."}})
        elif cmd == P.REWARD and args:
            self.to_server(ap_logic.reward_packet(self.team, self.ap.slot, args[0]))
        elif cmd == P.PING:
            self.to_bridge([P.PONG])


class ApLink:
    """WebSocket connection to an Archipelago server, with the interface of `mw_longshot.ServerLink`: `send(*fields)`
    takes the bridge's messages, the translated server messages go to `inbox` (None once the connection is lost)."""

    def __init__(self, address: str, inbox: queue.Queue, ap: ApSlot, password: str | None = None) -> None:
        from .websocket_client import connect
        self.ws = connect(address)
        self.inbox = inbox
        self.lock = threading.Lock()
        self.session = ApSession(ap, self._out, lambda fields: inbox.put([str(f) for f in fields]), password)
        threading.Thread(target=self._read, daemon=True).start()

    def _out(self, packet: dict[str, Any]) -> None:
        self.ws.send(json.dumps([packet]))

    def send(self, *fields: object) -> None:
        with self.lock:
            self.session.on_bridge(list(fields))

    def _read(self) -> None:
        try:
            while True:
                text = self.ws.recv()
                if text is None:
                    break
                packets = json.loads(text)
                with self.lock:
                    self.session.on_server(packets if isinstance(packets, list) else [packets])
        except (OSError, ValueError):
            pass
        self.inbox.put(None)

    def close(self) -> None:
        self.ws.close()
