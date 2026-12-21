"""Playing an Archipelago seed from Archipelago's own client (the APWorld's "Ocarina of Time Remake Client" in the
Archipelago Launcher, `apworld/ootrr_remake/client.py`): everything but Archipelago's connection, which the client's
`CommonContext` keeps (docs/ARCHIPELAGO.md).

- `ItemsHub`: the client's state seen by the Longshot bridge (`tools.mw_longshot.Bridge`), as multiworld protocol
  messages: one `HubLink` per bridge run (the bridge restarts with Longshot), fed the received items.
- `install`: the player's mod, built from the seed data the server sends at connection (`slot_data["apootrr"]`,
  an `.apootrr` file's content) into Longshot's mods; skipped when that seed is already installed.
- `activate`: before each launch, this mod on and the other OoTRR mods (the app's `OoTRR`, test mods) off in the
  Longshot 4 profile;
- `launch`: Longshot with its control pipe; `play`: install, activate, launch, then the bridge until stopped.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import ap_logic
from . import mw_protocol as P
from .ap_slot import ApSlot
from .longshot_profile import CONTROL_PIPE

MOD_NAME = "OoTRR-Archipelago"  # beside the app's "OoTRR": one of them switched on at a time (`activate`)
# bump when the mod built from the same slot changes, to rebuild it (4: every own location reported, ground keys and
# weapon steps too; 5: DeathLink's game over in Navi's way back)
MOD_FORMAT = 5
PIPE = CONTROL_PIPE  # Longshot's HOS_CONTROL value (its control pipe name)
CLIENT_GOAL = 30


def app_dir() -> Path:
    from .tools.longshot_support import app_data_dir
    return app_data_dir() / "OoTRR"


def saved_longshot_path() -> str | None:
    """The Longshot folder the OoTRR app uses (its settings), if any."""
    try:
        return json.loads((app_dir() / "longshot_app.json").read_text(encoding="utf-8")).get("longshot")
    except (OSError, ValueError, AttributeError):
        return None


def find_longshot(path: str | Path | None = None) -> Path | None:
    from .tools.longshot_support import find_longshot as find, longshot_folder
    path = path or os.environ.get("OOTRR_LONGSHOT")  # tests: a Longshot folder other than the installed one
    if path:
        return longshot_folder(path)
    from .tools.longshot_support import saved_longshot
    return saved_longshot(saved_longshot_path()) or find()


# ---- the bridge's side ------------------------------------------------------------------------------------------------

class ItemsHub:
    """Received items and the way back to the server, shared by the client (asyncio) and the bridge (a thread).
    `to_server(packet)` must be callable from any thread; `location_name(location id, finder slot)` names a
    location in its game; `send_death(cause)` (any thread) sends a DeathLink when the bridge saw Link die."""

    def __init__(self, ap: ApSlot, to_server: Callable[[dict[str, Any]], None],
                 location_name: Callable[[int, int], str] | None = None, table: ap_logic.Table | None = None,
                 send_death: Callable[[str], None] | None = None, team: Callable[[], int] | None = None) -> None:
        self.ap, self.to_server, self.send_death = ap, to_server, send_death
        self.team = team or (lambda: 0)  # the client's team (data storage key of the boss rewards)
        self.location_name = location_name or (lambda loc, finder: f"Location {loc}")
        self.table = table or ap_logic.load_table()
        self.item_names = {i: n for n, i in self.table.item_ids.items()}
        self.lock = threading.Lock()
        self.items: list[tuple[int, int, int]] = []  # (item id, location id, finder slot), by received index
        self.link: HubLink | None = None
        self.goal = False

    def set_items(self, items: list[Any]) -> None:
        """The client's whole received list (NetworkItems or (item, location, player) tuples), after each
        ReceivedItems: the new ones go to the bridge."""
        new = [(int(i[0]), int(i[1]), int(i[2])) if isinstance(i, (tuple, list)) else
               (int(i.item), int(i.location), int(i.player)) for i in items]
        with self.lock:
            same = self.items == new[:len(self.items)]
            start = len(self.items) if same else 0
            self.items = new
            link = self.link
        if link is not None:
            link.give(start)

    def message(self, index: int) -> list[str] | None:
        """ITEM for received item `index`, or ERROR if this OoTRR does not know it."""
        with self.lock:
            item, location, finder = self.items[index]
        name = self.item_names.get(item)
        try:
            actor = self.table.actor(name) if name else None
        except KeyError:
            actor = None
        if actor is None:
            return [P.ERROR, "item", f"unknown item {name or item}: this OoTRR is older than the .apworld"]
        finder = finder or self.ap.slot  # the server's (start inventory, !getitem): our own
        return [P.ITEM, str(index), str(finder), actor, self.location_name(location, finder)]

    def death(self, source: str, cause: str) -> None:
        """Another DeathLink player died (the client's on_deathlink): Link dies too."""
        with self.lock:
            link = self.link
        if link is not None and not link.closed:
            link.inbox.put([P.DEATH, " ".join(source.split()) or "Someone", " ".join((cause or "").split())])

    def count(self) -> int:
        with self.lock:
            return len(self.items)

    def new_link(self, inbox: queue.Queue) -> "HubLink":
        link = HubLink(self, inbox)
        with self.lock:
            self.link = link
        return link


class HubLink:
    """One bridge run's connection (the interface of `mw_longshot.ServerLink`): `send(*fields)` from the bridge,
    messages for it in `inbox`."""

    def __init__(self, hub: ItemsHub, inbox: queue.Queue) -> None:
        self.hub, self.inbox = hub, inbox
        self.closed = False

    def give(self, start: int) -> None:
        for i in range(max(start, 0), self.hub.count()):
            msg = self.hub.message(i)
            if msg is not None:
                self.inbox.put(msg)
                if msg[0] == P.ERROR:
                    return

    def send(self, *fields: object) -> None:
        if self.closed:
            return
        cmd, args = str(fields[0]), [str(f) for f in fields[1:]]
        hub = self.hub
        if cmd == P.HELLO:
            names = hub.ap.data.names
            self.inbox.put([P.WELCOME, str(hub.ap.slot), str(len(names)), *names])
        elif cmd == P.SYNC:
            self.give(int(args[0]))
        elif cmd == P.CHECK:
            loc = hub.table.location_ids.get(args[0])
            if loc is not None:
                hub.to_server({"cmd": "LocationChecks", "locations": [loc]})
        elif cmd == P.GOAL:
            hub.goal = True
            hub.to_server({"cmd": "StatusUpdate", "status": CLIENT_GOAL})
        elif cmd == P.DEATH and hub.send_death is not None:
            hub.send_death(args[0] if args else "")
        elif cmd == P.REWARD and args:
            hub.to_server(ap_logic.reward_packet(hub.team(), hub.ap.slot, args[0]))

    def close(self) -> None:
        self.closed = True
        with self.hub.lock:
            if self.hub.link is self:
                self.hub.link = None


# ---- the mod and Longshot ---------------------------------------------------------------------------------------------

def stamp(ap: ApSlot) -> str:
    """What the installed mod was built from: this OoTRR, the seed and the slot's data."""
    from . import __version__
    digest = hashlib.sha256(json.dumps(ap.raw, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    from .cosmetics import app_colours
    from .music import app_choices
    colours = app_colours()  # changed colours or songs: the mod is built again
    colours = " " + json.dumps(colours, sort_keys=True) if colours else ""
    songs = app_choices()
    colours += " music " + json.dumps(songs, sort_keys=True) if songs else ""
    return f"{__version__}/{MOD_FORMAT} {ap.seed_name} {ap.slot} {digest}{colours}"


def _stamp_file() -> Path:
    return app_dir() / "archipelago_installed.json"


def installed(longshot: Path, ap: ApSlot) -> bool:
    try:
        stamps = json.loads(_stamp_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return stamps.get(str(longshot)) == stamp(ap) and (longshot / "mods" / MOD_NAME).is_dir()


def _remember(longshot: Path, ap: ApSlot | None) -> None:
    path = _stamp_file()
    try:
        stamps = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stamps = {}
    if ap is None:
        stamps.pop(str(longshot), None)
    else:
        stamps[str(longshot)] = stamp(ap)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(stamps, indent=1), encoding="utf-8")


class _LogLines:
    """stdout of the mod builder, line by line to `log`."""

    def __init__(self, log: Callable[[str], None]) -> None:
        self.log, self.buf = log, ""

    def write(self, text: str) -> int:
        self.buf += text
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if line.strip():
                self.log(line)
        return len(text)

    def flush(self) -> None:
        pass


def _colours(ap: ApSlot) -> dict:
    """The colours of the app's Colours tab, if the libraries that repaint textures are there."""
    from .cosmetics import player_colours
    colours = player_colours(f"{ap.seed_name}:{ap.slot}")
    if colours:
        try:
            import astc_encoder  # noqa: F401
            import numpy  # noqa: F401
        except ImportError as exc:
            print(f"Colours skipped: {exc.name} is missing.")
            return {}
    return colours


def install(ap: ApSlot, longshot: Path, log: Callable[[str], None] = print) -> None:
    from . import multiworld as mw
    from . import music, sounds
    from .__main__ import build_mod
    from .tools.longshot_support import longshot_romfs

    _remember(longshot, None)  # a failed build leaves no stamp
    patch = mw.slot_patch(ap.data, report_own=True)
    with contextlib.redirect_stdout(_LogLines(log)):
        build_mod(patch, longshot_romfs(longshot), MOD_NAME, False, longshot / "mods", colours=_colours(ap),
                  music_choices=music.app_choices(), sound_choices=sounds.app_choices())
    _remember(longshot, ap)


def activate(longshot: Path, log: Callable[[str], None] = print) -> None:
    """This mod on, the other OoTRR mods off: in the profile's list for Longshot 4 (`longshot_profile.enable_mod`);
    Longshot 3 loads every mod folder, so only a warning there."""
    from .longshot_profile import enable_mod, is_profile
    if is_profile(longshot):
        if enable_mod(longshot, MOD_NAME):
            log(f"Longshot mods: {MOD_NAME} on, the other OoTRR mods off.")
        else:
            log(f"Could not switch the mods in {longshot}: in Longshot, switch {MOD_NAME} on and the other OoTRR "
                "mods off.")
        return
    others = sorted(p.name for p in (longshot / "mods").glob("OoTRR*") if p.is_dir() and p.name != MOD_NAME)
    if others:
        log(f"Other OoTRR mods in {longshot / 'mods'}: {', '.join(others)}. Only one may be active: switch them "
            "off in Longshot.")


def launch(longshot: Path) -> tuple[subprocess.Popen, str, Any]:
    """Starts Longshot with its control pipe: (process, pipe, temporary folder to clean up or None)."""
    from .tools.longshot_support import launch_command
    found = launch_command(longshot)
    if found is None:
        raise RuntimeError(f"Longshot's executable not found in {longshot}")
    command, cwd = found
    control_dir, pipe = None, PIPE
    if sys.platform == "linux":
        control_dir = tempfile.TemporaryDirectory(prefix="ootrr-", dir=os.environ.get("XDG_RUNTIME_DIR") or None)
        pipe = str(Path(control_dir.name) / "control.sock")
    env = dict(os.environ, HOS_CONTROL=pipe, HOS_CONTROL_MEM="rw")
    for key in ("PYTHONHOME", "PYTHONPATH"):  # Archipelago's frozen Python's
        env.pop(key, None)
    try:
        process = subprocess.Popen(command, cwd=str(cwd), env=env)
    except Exception:
        if control_dir is not None:
            control_dir.cleanup()
        raise
    return process, pipe, control_dir


def play(ap: ApSlot, hub: ItemsHub, stop: threading.Event, log: Callable[[str], None] = print,
         longshot: Path | None = None, rebuild: bool = False) -> None:
    """Install (unless installed), start Longshot (unless running), then the bridge until `stop` is set."""
    from .tools.longshot_support import game_running, longshot_romfs
    from .tools.mw_longshot import run_until_stopped

    longshot = longshot or find_longshot()
    if longshot is None:
        log("Longshot was not found: give its folder with /longshot <folder> (Longshot 4: its profile folder).")
        return
    running = game_running("longshot")
    if rebuild or not installed(longshot, ap):
        if running:
            log("Close Longshot: the seed's mod is built and installed, then Longshot is started again.")
            while game_running("longshot"):
                if stop.wait(2):
                    return
            running = False
        log(f"Building the mod of {ap.data.names[ap.slot - 1]} (seed {ap.seed_name}) with the game files of "
            f"{longshot}...")
        install(ap, longshot, log)
        log("Mod installed.")
    else:
        log("This seed's mod is already installed.")
    pipe = PIPE
    if running:
        log("Longshot is running: if it was not started by this client (control pipe) or with another mod, close it "
            "and use /play.")
    else:
        activate(longshot, log)
        try:
            process, pipe, control_dir = launch(longshot)
        except (OSError, RuntimeError) as exc:
            log(f"Longshot could not be started ({exc}): check its folder (/longshot), then /play.")
            return
        log("Starting Longshot: start a new game, or load this seed's save.")

        def watch() -> None:
            code = process.wait()
            if control_dir is not None:
                control_dir.cleanup()
            log(f"Longshot exited (code {code}).")
        threading.Thread(target=watch, daemon=True).start()
    log_file = app_dir() / "archipelago" / f"{ap.seed_name}_P{ap.slot}.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    run_until_stopped(None, None, stop, log, pipe=pipe, log=str(log_file), romfs=str(longshot_romfs(longshot)),
                      data=ap.data, ap=ap, connect=hub.new_link)
