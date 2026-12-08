"""Multiworld bridge for Longshot: Longshot's control pipe <-> the multiworld server (docs/MULTIWORLD.md).

    python -m ootrr.tools.mw_mod output/mw.json --slot 2 --romfs ROMFS --mod-out "<Longshot>/mods"   # once
    (start Longshot with HOS_CONTROL=1 and HOS_CONTROL_MEM=rw, load the save)
    python -m ootrr.tools.mw_longshot output/mw.json --slot 2 --server 192.168.1.10:38300

- Found locations: a chest holding another player's item adds 1 to its saved Int (`multiworld.location_counter`);
  the `oot` events of Longshot list it among the changed values -> `CHECK`. At connection and after each loading
  every watched Int is read again (locations found while the bridge was off, an older save reloaded).
- Received items: `ITEM <index>` are given in order by `ItemGiver` (queued GameData writes) when Link is in play,
  not in a scene or a loading; the saved Int `OoTRR.MW.Received` counts the applied ones (`SYNC`). Reloading an
  older save lowers it: the server sends the missing items again.
- Log: every exchange of the multiworld (the server's INFO lines: "Bot -> Pomme: Hookshot (GF Rupee Chest)") and
  each item given in this game, in `<file>_p<slot>.log` (`--log`), with the items' names from the game's texts.
- Navi says each given item in a balloon (`mw_navi.Announcer`), one at a time.
- GOAL: Ganon's final blow (the Master Sword, Y) runs `Defeat_Ganon:InsideGanonCastle_Dungeon_BossDie_2`, whose
  first write is the Bool `FinalBattleField_DefeatGanonStart` (`GOAL_FLAG`), before the cutscenes and the credits:
  seen among the changed values, or read at connection and after a loading; not in the dream world (its Ganon
  rematch sets the same Bool).
- Archipelago: with a player's `.apootrr` file, `--server` is the Archipelago server (`ap_client.ApLink` speaks its
  protocol to the same `Bridge`), e.g. `--server archipelago.gg:38281 --password ...`.
"""

from __future__ import annotations

import argparse
import contextlib
import queue
import socket
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from .. import multiworld as mw
from .. import mw_protocol as P
from ..formats.gamedata import flag_hash
from ..longshot_control import ControlError
from ..mw_items import POUCH_ACTION_ACK, ItemGiver, pouch_request
from ..mw_log import Log, labeller, plain_label
from ..mw_navi import Announcer, layout


GOAL_FLAG = "FinalBattleField_DefeatGanonStart"


class BridgeError(RuntimeError):
    pass


@dataclass
class _PendingPouchAction:
    index: int
    finder: int
    item: str
    location: str
    received_item: str
    code: int
    writes: list[str]
    phase: str = "clear"
    started: float = 0.0
    pressed: float = 0.0  # last D-pad right pressed for the player


# seconds without an acknowledgement: the item is written to GameData instead (an ocarina written so cannot be
# equipped). The game gives the item when Navi is called (D-pad right, the way back's event): leave the player time.
POUCH_ACTION_TIMEOUT = 300.0
# The bridge calls Navi itself (pipe `press`, D-pad right) on the maps that have a way-back event, while Link is free,
# again after this many seconds without an acknowledgement
POUCH_ACTION_PRESS_EVERY = 10.0


def navi_maps() -> frozenset[str]:
    """Maps whose way-back event gives the pending pouch items (ModBuilder._write_navi_return): file names, as the
    event's name (Longshot's `map` is `Banc/<name>`)."""
    from ..world import DUNGEON_ENTRANCES, OUTSIDE_MAPS
    return frozenset(DUNGEON_ENTRANCES) | {m for maps in OUTSIDE_MAPS.values() for m in maps}


class Bridge:
    """The bridge's decisions, without I/O: `game` is a `Longshot` (or a fake), `send(*fields)` sends a message to
    the server. Feed it server messages (`on_server`) and Longshot `oot` events (`on_game`)."""

    def __init__(self, game: Any, watch: dict[str, str | list[str]], room_hash: str, slot: int, names: list[str],
                 send: Callable[..., None], say: Callable[[str], None] = print,
                 label: Callable[[str], str] | None = None, fixed: Iterable[str] = (),
                 incoming: Iterable[tuple[int, str]] = ()) -> None:
        self.game, self.send, self.say = game, send, say
        # saved Int or Bool -> location (found once it is above 0 / true); Archipelago, an Int counting the sales of
        # one item -> its locations, the first n found when it reads n (multiworld._report_own)
        self.watch = watch
        self.by_hash = {flag_hash(name): loc for name, loc in watch.items()}
        self.room_hash, self.slot, self.names = room_hash, slot, names
        self.giver = ItemGiver(game, fixed=fixed)  # fixed: multiworld.fixed_chains
        self.label = label or plain_label
        self.navi = Announcer(game, layout(incoming), names)  # incoming: multiworld.SlotData.incoming
        self.navi_error = self.apply_error = ""  # last one said
        self.pending: dict[int, tuple[int, str, str]] = {}  # received index -> (from slot, item, location)
        self.pouch_action: _PendingPouchAction | None = None
        self.sent: set[str] = set()
        self.goal_hash = flag_hash(GOAL_FLAG)
        self.goal_sent = False
        self.ready = False  # WELCOME received
        # last count written: a queued write is applied at the game's next frame, a read before that is stale
        self.written: int | None = None
        self.map, self.age = "", ""  # Longshot's `map` and `age` at the last look at the game
        self.navi_maps = navi_maps()

    # ---- connection ----
    def hello(self) -> None:
        self.send(P.HELLO, P.PROTOCOL, self.room_hash, self.slot)

    def received_count(self) -> int:
        value = self.game.get_int(mw.RECEIVED_COUNTER)
        if value is None:
            raise BridgeError(f"no {mw.RECEIVED_COUNTER} in the game: it does not run this player's multiworld mod")
        return value

    def scan(self) -> None:
        """Reads every watched Int (bridge started late, save reloaded): CHECK for the found ones."""
        for name, loc in self.watch.items():
            value = self.game.get_int(name)
            if value is None:  # a Bool (a song's HavePlayedEvent, a pickup's or shop place's flag)
                value = int(bool(self.game.get_bool(name)))
            self._found(loc, value)
        if self.game.get_bool(GOAL_FLAG):
            self._goal()

    def _goal(self) -> None:
        # the dream world's Ganon rematch (`DreamBossStage:Rematch_Ganon_demo`, maps `Banc/DreamWorld/*`) sets the
        # same Bool, then clears it
        if not self.goal_sent and "dreamworld" not in self.map.lower():
            self.goal_sent = True
            self.say("Ganon beaten: goal sent")
            self.send(P.GOAL)

    def _found(self, loc: str | list[str], value: int) -> None:
        for name in ([loc] if value > 0 else []) if isinstance(loc, str) else loc[:max(value, 0)]:
            self._check(name)

    def _check(self, loc: str) -> None:
        if loc not in self.sent:
            self.sent.add(loc)
            self.send(P.CHECK, loc)

    # ---- messages ----
    def on_server(self, msg: list[str]) -> None:
        cmd, args = msg[0], msg[1:]
        if cmd == P.WELCOME:
            self.ready = True
            self.say(f"connected as {self.names[self.slot - 1]} (player {self.slot})")
            self.send(P.SYNC, self.received_count())
            self.scan()
        elif cmd == P.ITEM:
            index, finder, item, loc = int(args[0]), int(args[1]), args[2], args[3]
            self.pending[index] = (finder, item, loc)
        elif cmd == P.SENT:
            pass  # the server's INFO line for the same exchange is logged
        elif cmd == P.INFO:
            self.say(args[0])  # every exchange of the multiworld (mw_log.exchange), and the players' goals
        elif cmd == P.ERROR:
            raise BridgeError(f"server: {' '.join(args)}")

    def on_game(self, game: dict[str, Any]) -> None:
        """One `oot` event (its "game" object): found locations, then received items if Link is free."""
        self.map, self.age = str(game.get("map") or self.map), str(game.get("age") or self.age)
        for h, value in (game.get("changed") or {}).items():
            key = int(h, 16)
            if key == self.goal_hash:
                if value and self.ready:
                    self._goal()
                continue
            loc = self.by_hash.get(key)
            if loc is not None and isinstance(value, int):  # a Bool is a bool, an int
                self._found(loc, int(value))
        if self.ready and not game.get("event") and not game.get("loading"):
            # write queue busy: the next look at the game tries again (not a reconnection: seen 2026-11-25, the
            # bridge reconnected every 12 s for minutes and the item never came)
            try:
                self.apply()
            except ControlError as exc:
                if str(exc) != self.apply_error:
                    self.apply_error = str(exc)
                    self.say(f"  item not given yet, retrying: {exc}")
                return
            self.apply_error = ""
            try:
                self.navi.step()
            except ControlError as exc:
                if str(exc) != self.navi_error:
                    self.navi_error = str(exc)
                    self.say(f"  Navi: {exc}")

    def apply(self) -> int:
        """Gives the received items the game does not count yet, in order (GameData writes, `ItemGiver`);
        returns how many."""
        count = self.received_count()
        if self.written is not None:
            count = max(count, self.written)
        given = 0
        if self.pouch_action is not None:
            action = self.pouch_action
            ack = self.game.get_int(POUCH_ACTION_ACK)
            if ack is None:
                raise BridgeError(f"no {POUCH_ACTION_ACK} in the game: it does not run this player's multiworld mod")
            if action.phase == "clear":
                if ack != 0:
                    self.game.set_int(POUCH_ACTION_ACK, 0)
                    return 0
                self.game.set_int(*pouch_request(action.code))
                action.phase = "await"
                action.started = time.monotonic()
                return 0
            if ack == action.code:
                action.writes = [w.replace("waiting for the game's pouch action", "given by the game's pouch action")
                                 for w in action.writes]
            else:
                if time.monotonic() - action.started < POUCH_ACTION_TIMEOUT:
                    self._call_navi(action)
                    return 0
                # the game never ran the action (seen 2026-11-26): without this the queue stays blocked
                self.game.set_int(pouch_request(action.code)[0], 0)
                action.writes = self.giver.give(action.item)
                self.say(f"  no answer from the game's pouch action, written to GameData: "
                         f"{self.label(action.received_item)}")
            self._counted(action.index)
            del self.pending[action.index]
            count = action.index + 1
            given += 1
            self.navi.add(action.finder - 1, action.received_item)
            self.say(f"  given in game: {self.label(action.item)} (from {self.names[action.finder - 1]}, "
                     f"{action.location}; {'; '.join(action.writes)})")
            self.pouch_action = None
        while count in self.pending:
            finder, item, loc = self.pending[count]
            received = self.giver.adjusted(item)
            action_code = self.giver.pouch_action_code(received)
            if action_code is not None:
                writes = self.giver.give(item, defer_pouch_action=True)
                self.pouch_action = _PendingPouchAction(count, finder, item, loc, received, action_code, writes)
                self.say(f"  {self.label(received)}: given when Navi is called (by the bridge on the maps that have "
                         f"her way back, else D-pad right)")
                break
            # a failed write (ControlError) keeps the item pending: given again in full later (absolute writes)
            writes = self.giver.give(item)
            self._counted(count)
            del self.pending[count]
            count += 1
            given += 1
            self.navi.add(finder - 1, received)
            self.say(f"  given in game: {self.label(item)} (from {self.names[finder - 1]}, {loc}; {'; '.join(writes)})")
        if given:
            self.send(P.SYNC, count)
        for index in [i for i in self.pending if i < count]:
            del self.pending[index]  # already applied (an older copy sent again)
        return given

    def _call_navi(self, action: _PendingPouchAction) -> None:
        """Presses D-pad right for the player (the way back's event gives the item) on a map that has the event."""
        now = time.monotonic()
        if not self._on_navi_map() or now - action.pressed < POUCH_ACTION_PRESS_EVERY:
            return
        action.pressed = now
        self.game.call("press", buttons=["right"], frames=2)

    def _on_navi_map(self) -> bool:
        """`map` is `Banc/<folder>` (no age: `Banc/HyruleField`) or a map file: its last part, alone or with the age
        (`HyruleField_Child`), is looked up in the way back's maps."""
        base = self.map.replace("\\", "/").rpartition("/")[2].split(".")[0]
        names = {base} | ({f"{base}_{self.age.capitalize()}"} if self.age else set())
        return bool(names & self.navi_maps)

    def _counted(self, index: int) -> int:
        self.game.set_int(mw.RECEIVED_COUNTER, index + 1)
        self.written = index + 1
        return index + 1

    def reloaded(self) -> None:
        """After a loading: the save may be another one, read everything again."""
        self.sent.clear()
        self.written = None
        self.navi.reloaded()
        if self.ready:
            self.send(P.SYNC, self.received_count())
            self.scan()


class ServerLink:
    """TCP connection to the server in a thread: received lines go to `inbox`."""

    def __init__(self, host: str, port: int, inbox: queue.Queue) -> None:
        self.sock = socket.create_connection((host, port), timeout=10)
        self.sock.settimeout(None)
        self.inbox = inbox
        self.lock = threading.Lock()
        threading.Thread(target=self._read, daemon=True).start()

    def send(self, *fields: object) -> None:
        with self.lock:
            self.sock.sendall(P.encode(*fields))

    def _read(self) -> None:
        buf = b""
        try:
            while True:
                chunk = self.sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    self.inbox.put(P.decode(line + b"\n"))
        except (OSError, P.ProtocolError):
            pass
        self.inbox.put(None)  # connection lost

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self.sock.close()


AP_DEFAULT_SERVER = "localhost:38281"


def load(file: str, slot: int | None):
    """(player data, Archipelago slot or None) of a multiworld file, a player's data file or an `.apootrr`."""
    from .. import ap_slot
    if ap_slot.is_ap_file(file):
        ap = ap_slot.load(file)
        if slot is not None and slot != ap.slot:
            raise ValueError(f"this file is player {ap.slot}'s, not player {slot}'s")
        return ap.data, ap
    return mw.load_slot(file, slot), None


class Retry(Exception):
    """Not ready yet (Longshot not started, server not reachable): try again a bit later."""


def run(args, echo: Callable[[str], None] = print, stop: threading.Event | None = None,
        connect: Callable[[queue.Queue], Any] | None = None) -> int:
    """The bridge until Longshot or the server goes away (BridgeError / Retry / OSError), or `stop` is set.
    `args.data` / `args.ap`: the player's data instead of `args.file` (Archipelago's client, `ap_play`);
    `connect(inbox)`: the server link instead of a connection to `args.server`."""
    from ..longshot_control import Longshot

    if getattr(args, "data", None) is not None:
        data, ap = args.data, getattr(args, "ap", None)
    else:
        data, ap = load(args.file, args.slot)
    slot = data.slot + 1
    # Archipelago: the mod also reports the player's own items (multiworld._report_own)
    watch: dict[str, Any] = mw.remote_watch(data)
    if ap:
        info = mw.slot_patch(data, report_own=True)["multiworld"]
        watch = {**info["locations"], **info.get("groups", {})}
    server = args.server or (AP_DEFAULT_SERVER if ap else f"127.0.0.1:{P.DEFAULT_PORT}")
    host, _, port = server.rpartition(":")
    inbox: queue.Queue = queue.Queue()
    try:
        game = Longshot(args.pipe, timeout=2)
    except ControlError:
        raise Retry(f"waiting for Longshot (started with HOS_CONTROL={args.pipe}, HOS_CONTROL_MEM=rw)") from None
    if game.call("status").get("protocol") != 1:
        echo("warning: Longshot's control protocol is not 1: this bridge may not understand it")
    try:
        if connect is not None:
            link = connect(inbox)
        elif ap is not None:
            from ..ap_client import ApLink
            link = ApLink(server, inbox, ap, getattr(args, "password", None))
        else:
            link = ServerLink(host or "127.0.0.1", int(port or P.DEFAULT_PORT), inbox)
    except OSError as exc:
        game.close()
        raise Retry(f"cannot reach the server {server}: {exc}") from None
    log = Log(args.log or Path(args.file).with_name(f"{Path(args.file).stem}_p{slot}.log"), echo=echo)
    bridge = Bridge(game, watch, data.room_hash, slot, data.names, link.send, say=log, label=labeller(args.romfs),
                    fixed=mw.fixed_chains(data), incoming=data.incoming)
    echo(f"{'Archipelago' if ap else 'multiworld'} {bridge.room_hash}, player {slot} {bridge.names[slot - 1]}: {len(watch)} locations watched")
    bridge.hello()
    game.subscribe_game(args.every, ("state",), changes=True)
    loading = False
    try:
        for ev in game.events():
            if stop is not None and stop.is_set():
                return 0
            while not inbox.empty():
                msg = inbox.get()
                if msg is None:
                    raise BridgeError("connection to the server lost")
                bridge.on_server(msg)
            if ev.get("event") == "game":
                g = ev.get("game") or {}
                if loading and not g.get("loading"):
                    bridge.reloaded()
                loading = bool(g.get("loading"))
                bridge.on_game(g)
            elif ev.get("event") == "state" and ev.get("state") != "play":
                loading = True
    finally:
        game.close()
        link.close()
    return 0


def run_until_stopped(file: str | Path | None, server: str | None, stop: threading.Event,
                      echo: Callable[[str], None] = print, pipe: str = "1", every: int = 10, log: str | None = None,
                      romfs: str | None = None, password: str | None = None, data: mw.SlotData | None = None,
                      ap: Any = None, connect: Callable[[queue.Queue], Any] | None = None) -> None:
    """The bridge again and again (Longshot restarted, connection lost...) until `stop` is set; for the app (and
    Archipelago's client: `data`, `ap`, `connect`, see `run`)."""
    args = argparse.Namespace(file=None if file is None else str(file), slot=None, server=server, pipe=pipe,
                              every=every, log=log, romfs=romfs, password=password, data=data, ap=ap)
    waiting = None
    while not stop.is_set():
        try:
            run(args, echo, stop, connect)
        except Retry as exc:
            if str(exc) != waiting:  # say it once, not every 5 s
                echo(str(exc))
                waiting = str(exc)
        except BridgeError as exc:
            echo(f"bridge: {exc}")
            waiting = None
            if "server:" in str(exc) or "does not run" in str(exc):
                return
        except (OSError, ConnectionError, ValueError) as exc:
            echo(f"bridge: {exc}")
            waiting = None
        stop.wait(5)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ootrr.tools.mw_longshot", description=__doc__.splitlines()[0])
    ap.add_argument("file", help="multiworld file, your player's data file (joining) or your .apootrr (Archipelago)")
    ap.add_argument("--slot", type=int, help="your player number (from 1); not needed with a player's data file")
    ap.add_argument("--server", help=f"host:port of the multiworld server (default 127.0.0.1:{P.DEFAULT_PORT}) or of "
                                     f"the Archipelago server (default {AP_DEFAULT_SERVER}; ws:// or wss:// accepted)")
    ap.add_argument("--password", help="Archipelago room password")
    ap.add_argument("--pipe", default="1", help="Longshot's HOS_CONTROL value (default 1)")
    ap.add_argument("--every", type=int, default=10, help="frames between two looks at the game (default 10)")
    ap.add_argument("--log", help="log of the exchanges (default: <file>_p<slot>.log next to the file, appended)")
    ap.add_argument("--romfs", help="RomFS for the items' names (default: Longshot's own, else actor names)")
    args = ap.parse_args(argv)
    try:
        load(args.file, args.slot)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    while True:
        try:
            return run(args, lambda line: print(line, flush=True))
        except Retry as exc:
            print(exc, file=sys.stderr)
        except BridgeError as exc:
            print(f"bridge: {exc}", file=sys.stderr)
            if "server:" in str(exc) or "does not run" in str(exc):
                return 1
        except (OSError, ConnectionError) as exc:
            print(f"bridge: {exc}", file=sys.stderr)
        print("retrying in 5 s...")
        time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
