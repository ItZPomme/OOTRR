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
- DeathLink (Archipelago, the YAML's `death_link`): Link's life (`life` of the `oot` events) at 0 then a loading
  (Retry / title) or `DEATH_CONFIRM` seconds still at 0 -> `DEATH` (a fairy bringing him back is no death). A
  received `DEATH` writes `mw_items.DEATH_REQUEST` = 1; the way back's event clears it and kills Link (the bridge
  calls Navi as for the pouch items, so only on the maps that have the way back); that death is not sent back.
  Validated in game (Longshot, 2026-12-07): both ways, game over then Try Again.
- Boss rewards (Archipelago only): the game's `IsGet.<reward>` Bools (`ap_logic.REWARD_ACTORS`), seen among the
  changed values or read at connection and after a loading -> `REWARD <actor>`, which the Archipelago client writes
  to the room's data storage for the trackers (the rewards are no Archipelago locations).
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
from ..ap_logic import REWARD_ACTORS, REWARD_FLAG
from .. import mw_protocol as P
from ..formats.gamedata import flag_hash
from ..longshot_control import ControlError
from ..longshot_profile import grant_codes, grant_flag, grant_room
from ..mw_items import DEATH_REQUEST, POUCH_ACTION_ACK, ItemGiver, pouch_request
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
    armed: bool = False  # the request Int is written (the way back's event gives the item when Navi is called)
    retry_at: float = 0.0  # not armed again before then (a call that did nothing)
    attempt_end: float = 0.0  # armed by the bridge: disarmed then if the item was not given (0: no press yet)


@dataclass
class _PendingGrant:
    """A received item given by the grant mod: its actors asked one by one through the mod's flags."""
    index: int
    finder: int
    item: str
    location: str
    received_item: str
    actors: list[str]
    part: int = 0  # the actor being asked
    req: int = 0  # its request number (0: not asked yet)
    asked: float = 0.0
    warned: bool = False
    skipped: list[str] | None = None  # actors the mod answered without a grant (its save already had them)


# The grant mod's flags (`longshot_profile.grant_flag`): Room = the room (`grant_room`: the mod tells Longshot's own
# replays of another room's grants apart), Code = 1 + the item's index in grants.json, Seq = which grant
# (received index * GRANT_PARTS + part + 1: the mod skips one its save already had), Req = a new number per request,
# Ack = the mod's answer (in play only): Req once granted, -Req when taken without a grant (its save already had it)
GRANT_PARTS = 4
GRANT_SLOW = 60.0  # seconds without an answer before the bridge says so (in a menu or a cutscene the mod waits)


# seconds without an acknowledgement: the item is written to GameData instead (an ocarina written so cannot be
# equipped). The game gives the item when Navi is called (D-pad right, the way back's event): leave the player time.
POUCH_ACTION_TIMEOUT = 300.0
# The bridge calls Navi itself (pipe `press`, D-pad right) on the maps that have a way-back event, while Link is free,
# again after this many seconds without an acknowledgement
POUCH_ACTION_PRESS_EVERY = 10.0
# The request is only left written while Link is calm. A fight (or any state where Navi's call does nothing) used to
# leave it set for the whole POUCH_ACTION_TIMEOUT, with D-pad right pressed every 10 s: Navi stayed buggy for ~5
# minutes (reported 2026-12-15, cause not reproduced in game). Now: armed only once Link took no damage for
# CALM_AFTER seconds; disarmed when a fight starts, or when ATTEMPT_WINDOW seconds after the bridge's press the item
# was still not given, then tried again after ATTEMPT_BACKOFF seconds.
CALM_AFTER = 20.0
ATTEMPT_WINDOW = 5.0
ATTEMPT_BACKOFF = 15.0
# seconds between two rounds of the work that reads the game (received items, Navi, DeathLink). A GameData read takes
# ~100 ms (7-8 pipe calls, one game frame each). Seen 2026-12-07 (Archipelago, Longshot v4.0.0): deaths sent ~5
# minutes late. The scan after each loading read every watched value one by one (15-40 s, events piling up), then
# every queued event cost a read again: the bridge fell further behind with each map change. Now the scan is
# batched (`Longshot.get_ints`, 0.3 s for ~200 values) and a backlog of events is gone through without reads.
APPLY_EVERY = 0.5
# DeathLink: seconds Link's life stays at 0 before it is a death (a fairy brings him back sooner; Retry is a loading)
DEATH_CONFIRM = 12.0
# DeathLink: seconds after a received death during which Link's own death is that one (not sent back)
DEATH_ECHO = 60.0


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
                 incoming: Iterable[tuple[int, str]] = (), death_link: bool = False,
                 rewards: bool = False, grant_mod: bool = False) -> None:
        self.game, self.send, self.say = game, send, say
        # the grant mod is on in the profile (`longshot_profile.grant_mod_on`): pouch action items are given by
        # Longshot's `items.grant` when the game can take them, instead of Navi's way-back event, once its flags are
        # seen in the game (`_grant_ready`)
        self.grant_mod = grant_mod
        self.grant_ok: bool | None = None  # its flags are in the game (None: not looked yet)
        self.grant_req = 0  # last request number written
        self.grant: _PendingGrant | None = None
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
        # Archipelago: boss rewards owned (IsGet flags) -> REWARD, once per bridge run
        self.reward_flags = {REWARD_FLAG.format(a): a for a in REWARD_ACTORS} if rewards else {}
        self.reward_hashes = {flag_hash(f): a for f, a in self.reward_flags.items()}
        self.rewards_sent: set[str] = set()
        self.ready = False  # WELCOME received
        # last count written: a queued write is applied at the game's next frame, a read before that is stale
        self.written: int | None = None
        self.map, self.age = "", ""  # Longshot's `map` and `age` at the last look at the game
        self.navi_maps = navi_maps()
        self.next_apply = 0.0  # APPLY_EVERY
        # DeathLink
        self.death_link = death_link
        self.life: int | None = None  # last life seen (quarter hearts)
        self.life_seen: int | None = None  # same, kept even without DeathLink (see `_calm`)
        self.hurt_at = float("-inf")  # last time Link's life went down
        self.zero_since: float | None = None  # Link's life at 0 since then: dying, or a fairy brings him back
        self.death_in: tuple[str, str] | None = None  # (source, cause) of a received death not applied yet
        self.death_asked = 0.0  # DEATH_REQUEST written then (0: not written)
        self.death_pressed = 0.0
        self.dying_until = 0.0  # Link dies of a received death: not sent back before then
        self.death_clear = False  # a received death took Link before its request was seen cleared: clear it if left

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
        names = list(self.watch)
        ints = self._read_many(names, "get_int")
        # a Bool (a song's HavePlayedEvent, a pickup's or shop place's flag), the goal and the boss rewards
        bools = self._read_many([n for n in names if ints[n] is None] + [GOAL_FLAG, *self.reward_flags], "get_bool")
        for name, loc in self.watch.items():
            value = ints[name]
            self._found(loc, int(bool(bools.get(name))) if value is None else value)
        if bools[GOAL_FLAG]:
            self._goal()
        for flag, actor in self.reward_flags.items():
            if bools[flag]:
                self._reward(actor)

    def _read_many(self, names: list[str], getter: str) -> dict[str, Any]:
        """`get_int` / `get_bool` of many names: the game's batched reads (`Longshot.get_ints`), else one by one."""
        many = getattr(self.game, getter + "s", None)
        if many is not None:
            return many(names)
        one = getattr(self.game, getter)
        return {name: one(name) for name in names}

    def _reward(self, actor: str) -> None:
        if actor not in self.rewards_sent:
            self.rewards_sent.add(actor)
            self.send(P.REWARD, actor)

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
            if self.death_link:
                self._death_start()
        elif cmd == P.ITEM:
            index, finder, item, loc = int(args[0]), int(args[1]), args[2], args[3]
            self.pending[index] = (finder, item, loc)
        elif cmd == P.SENT:
            pass  # the server's INFO line for the same exchange is logged
        elif cmd == P.INFO:
            self.say(args[0])  # every exchange of the multiworld (mw_log.exchange), and the players' goals
        elif cmd == P.DEATH:
            if self.death_link:
                source, cause = (args + ["", ""])[:2]
                self.say(f"DeathLink: {cause or source + ' died.'} Link dies too.")
                self.death_in = self.death_in or (source, cause)
        elif cmd == P.ERROR:
            raise BridgeError(f"server: {' '.join(args)}")

    def on_game(self, game: dict[str, Any]) -> None:
        """One `oot` event (its "game" object): found locations, then received items if Link is free."""
        self.map, self.age = str(game.get("map") or self.map), str(game.get("age") or self.age)
        self._note_life(game.get("life"))
        if self.death_link:
            self._watch_life(game.get("life"))
        for h, value in (game.get("changed") or {}).items():
            key = int(h, 16)
            if key == self.goal_hash:
                if value and self.ready:
                    self._goal()
                continue
            if key in self.reward_hashes:
                if value and self.ready:
                    self._reward(self.reward_hashes[key])
                continue
            loc = self.by_hash.get(key)
            if loc is not None and isinstance(value, int):  # a Bool is a bool, an int
                self._found(loc, int(value))
        if self.ready and not game.get("event") and not game.get("loading"):
            now = time.monotonic()
            if now < self.next_apply:
                return
            self.next_apply = now + APPLY_EVERY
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
            if self.death_link:
                try:
                    self._apply_death()
                except ControlError as exc:
                    self.say(f"  DeathLink: {exc}")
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
        if self.grant is not None:
            grant = self.grant
            if not self._grant_step(grant):
                return 0
            self.grant = None
            self._counted(grant.index)
            self.pending.pop(grant.index, None)
            count = grant.index + 1
            given += 1
            skipped = grant.skipped or []
            given_now = [a for a in grant.actors if a not in skipped]
            where = f"from {self.names[grant.finder - 1]}, {grant.location}"
            if given_now:
                self.navi.add(grant.finder - 1, grant.received_item)
                self.say(f"  given by the grant mod: {self.label(grant.received_item)} ({where}; {', '.join(given_now)}"
                         + (f"; already in this save: {', '.join(skipped)})" if skipped else ")"))
            else:
                # an older save asked again, or Longshot gave it again by itself after a load: nothing given twice
                self.say(f"  already in this save, not given again: {self.label(grant.received_item)} ({where})")
        if self.pouch_action is not None:
            action = self.pouch_action
            ack = self.game.get_int(POUCH_ACTION_ACK)
            if ack is None:
                raise BridgeError(f"no {POUCH_ACTION_ACK} in the game: it does not run this player's multiworld mod")
            if action.phase == "clear":
                if ack != 0:
                    self.game.set_int(POUCH_ACTION_ACK, 0)
                    return 0
                action.phase = "await"
                action.started = time.monotonic()
            if ack == action.code:
                action.writes = [w.replace("waiting for the game's pouch action", "given by the game's pouch action")
                                 for w in action.writes]
            else:
                now = time.monotonic()
                if now - action.started < POUCH_ACTION_TIMEOUT:
                    name, value = pouch_request(action.code)
                    if not self._calm() or (action.attempt_end and now >= action.attempt_end):
                        # a fight, or a call that did nothing: the request is not left written
                        if action.armed:
                            self.game.set_int(name, 0)
                            action.armed = False
                            if action.attempt_end:
                                action.retry_at = now + ATTEMPT_BACKOFF
                            action.attempt_end = 0.0
                        return 0
                    if not action.armed:
                        if now < action.retry_at:
                            return 0
                        self.game.set_int(name, value)
                        action.armed = True
                        action.pressed = now - POUCH_ACTION_PRESS_EVERY + 1.0  # a press on the write's frame does nothing
                        return 0
                    if self.game.get_int(name) != value:
                        # the request is gone without an acknowledgement: a chest opened as it was written (seen in
                        # an Archipelago room, 2026-12-08) and Navi only asked "What do you need?". Written again,
                        # Navi called 1 s later (a press on the write's frame does nothing)
                        self.game.set_int(name, value)
                        action.pressed = now - POUCH_ACTION_PRESS_EVERY + 1.0
                        return 0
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
            if finder == self.slot and loc in self.sent:
                # Archipelago: an item of this world the game already gave when the location was found (the server
                # sends our own items too, so that a console `/send_location` or a release gives them)
                self._counted(count)
                del self.pending[count]
                count += 1
                given += 1
                continue
            received = self.giver.adjusted(item)
            actors = self.giver.mod_grants(received) if self.grant_mod and self._grant_ready() else None
            if actors is not None:
                # the grant mod gives it when the game can take it (no Navi, no button); counted once every part was
                # taken (an older save loaded asks for it again: the mod skips what that save already had)
                self.grant = _PendingGrant(count, finder, item, loc, received, actors[:GRANT_PARTS])
                self._grant_step(self.grant)
                break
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

    def _grant_ready(self) -> bool:
        """The grant mod's flags are in the game (the mod ran its content stage), looked once: else Navi gives."""
        if self.grant_ok is None:
            values = [self.game.get_int(grant_flag(n)) for n in ("Req", "Ack")]
            self.grant_ok = None not in values and self.game.get_int(grant_flag("Room")) is not None
            if self.grant_ok:
                self.grant_req = max(abs(v) for v in values)
            else:
                self.say("grant mod: on in the profile but its flags are not in the game (it starts with the game: "
                         "restart Longshot); received ocarinas, strength and hearts go through Navi")
        return self.grant_ok

    def _grant_step(self, grant: _PendingGrant) -> bool:
        """Asks the mod for the grant's actors one by one; True once the last one was taken (Ack = its Req)."""
        now = time.monotonic()
        if grant.req:
            ack = self.game.get_int(grant_flag("Ack"))
            if ack == -grant.req:
                grant.skipped = (grant.skipped or []) + [grant.actors[grant.part]]
            elif ack != grant.req:
                if not grant.warned and now - grant.asked >= GRANT_SLOW:
                    grant.warned = True
                    self.say(f"  {self.label(grant.received_item)}: the grant mod has not taken it yet (it does in "
                             "play, out of menus and cutscenes)")
                return False
            grant.part, grant.req = grant.part + 1, 0
            if grant.part >= len(grant.actors):
                return True
        codes = grant_codes()
        self.grant_req += 1
        self.game.set_int(grant_flag("Room"), grant_room(self.room_hash))
        self.game.set_int(grant_flag("Code"), codes.index(grant.actors[grant.part]) + 1)
        self.game.set_int(grant_flag("Seq"), grant.index * GRANT_PARTS + grant.part + 1)
        self.game.set_int(grant_flag("Req"), self.grant_req)  # last: the mod reads the others when Req changes
        grant.req, grant.asked = self.grant_req, now
        return False

    def _call_navi(self, action: _PendingPouchAction) -> None:
        """Presses D-pad right for the player (the way back's event gives the item) on a map that has the event."""
        now = time.monotonic()
        if not self._on_navi_map() or now - action.pressed < POUCH_ACTION_PRESS_EVERY:
            return
        action.pressed = now
        if not action.attempt_end:
            action.attempt_end = now + ATTEMPT_WINDOW
        self.game.call("press", buttons=["right"], frames=2)

    def _on_navi_map(self) -> bool:
        """`map` is `Banc/<folder>` (no age: `Banc/HyruleField`) or a map file: its last part, alone or with the age
        (`HyruleField_Child`), is looked up in the way back's maps."""
        base = self.map.replace("\\", "/").rpartition("/")[2].split(".")[0]
        names = {base} | ({f"{base}_{self.age.capitalize()}"} if self.age else set())
        return bool(names & self.navi_maps)

    # ---- DeathLink ----
    def _death_start(self) -> None:
        """At connection: a request left by an older session is dropped; a mod without it cannot die of one."""
        value = self.game.get_int(DEATH_REQUEST)
        if value is None:
            self.say(f"DeathLink: no {DEATH_REQUEST} in the game (a mod older than DeathLink): deaths are sent, "
                     "received ones cannot kill Link; rebuild the mod")
        elif value:
            self.game.set_int(DEATH_REQUEST, 0)
        self.death_asked = 0.0

    def _note_life(self, life: Any) -> None:
        if not isinstance(life, int) or isinstance(life, bool):
            return
        if self.life_seen is not None and life < self.life_seen:
            self.hurt_at = time.monotonic()
        self.life_seen = life

    def _calm(self) -> bool:
        """No damage taken lately: the closest the game's files give to "not in a fight" (no combat flag is known)."""
        return time.monotonic() - self.hurt_at >= CALM_AFTER

    def _watch_life(self, life: Any) -> None:
        if not isinstance(life, int) or isinstance(life, bool):
            return
        now = time.monotonic()
        if life <= 0 and (self.life is None or self.life > 0):
            self.zero_since = now
            if self.death_asked:
                # a received death being applied: this is it. The game goes from the way back's event straight to
                # the death and the game over, so the free look that sees the request cleared (_apply_death) may
                # never come before Try Again: the death was sent back (seen in a real room, 2026-12-07)
                self.death_in, self.death_asked = None, 0.0
                self.dying_until = now + DEATH_ECHO
                self.death_clear = True
        elif life > 0 and self.zero_since is not None:
            self.zero_since = None  # back without a loading: a fairy
            self.dying_until = 0.0
        self.life = life
        if self.zero_since is not None and now - self.zero_since >= DEATH_CONFIRM:
            self._died()

    def _died(self) -> None:
        """Link's life went to 0 and he did not come back: a death, sent unless it was a received one."""
        self.zero_since = None
        if time.monotonic() < self.dying_until:
            self.dying_until = 0.0
            return
        if self.ready:
            self.say("DeathLink: Link died, sent to the others")
            self.send(P.DEATH, "died.")

    def _apply_death(self) -> None:
        """A received death: DEATH_REQUEST = 1, then Navi called until the way back's event clears it."""
        if self.death_clear:
            self.death_clear = False
            if self.game.get_int(DEATH_REQUEST):  # Link died another way first: no second death later
                self.game.set_int(DEATH_REQUEST, 0)
        if self.death_in is None:
            return
        now = time.monotonic()
        if not self.death_asked:
            if self.life is not None and self.life <= 0:  # dead already
                self.death_in = None
                return
            if self.game.get_int(DEATH_REQUEST) is None:
                self.death_in = None
                return
            self.game.set_int(DEATH_REQUEST, 1)
            # Navi called 1 s later: a press on the write's frame did nothing (Longshot, 2026-12-07)
            self.death_asked, self.death_pressed = now, now - POUCH_ACTION_PRESS_EVERY + 1.0
            return
        if self.game.get_int(DEATH_REQUEST) == 0:  # the event ran: the game over has started
            self.death_in, self.death_asked = None, 0.0
            self.dying_until = now + DEATH_ECHO
            return
        if self._on_navi_map() and now - self.death_pressed >= POUCH_ACTION_PRESS_EVERY:
            self.death_pressed = now
            self.game.call("press", buttons=["right"], frames=2)

    def _counted(self, index: int) -> int:
        self.game.set_int(mw.RECEIVED_COUNTER, index + 1)
        self.written = index + 1
        return index + 1

    def reloaded(self) -> None:
        """After a loading: the save may be another one, read everything again."""
        if self.zero_since is not None:  # Retry or back to the title after Link's life went to 0
            self._died()
        self.life = None
        self.sent.clear()
        self.written = None
        self.navi.reloaded()
        # another save: its received counter says what to give again; a request already written may still be taken
        # (the mod skips a part that save already had)
        self.grant = None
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
    from ..ap_client import death_link
    from ..longshot_profile import default_profile, grant_mod_on
    grant_mod = grant_mod_on(default_profile())
    bridge = Bridge(game, watch, data.room_hash, slot, data.names, link.send, say=log, label=labeller(args.romfs),
                    fixed=mw.fixed_chains(data), incoming=data.incoming, death_link=bool(ap) and death_link(ap),
                    rewards=bool(ap), grant_mod=grant_mod)
    echo("grant mod: " + ("on: received ocarinas, strength and hearts are given by Longshot's items.grant" if grant_mod
                          else "not installed, received ocarinas, strength and hearts go through Navi"))
    echo(f"{'Archipelago' if ap else 'multiworld'} {bridge.room_hash}, player {slot} {bridge.names[slot - 1]}: "
         f"{len(watch)} locations watched{', DeathLink on' if bridge.death_link else ''}")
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
