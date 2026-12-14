"""Ocarina of Time Remake Client: Archipelago's own client (the Launcher's "Ocarina of Time Remake Client") for
OoTRR played in Longshot.

Connect to the room (/connect, your slot name): the server sends the seed's data with the connection, the client
builds your mod with Longshot's game files, installs it, starts Longshot and keeps the bridge between the game and
the room (locations found, items received, goal), all in `ootrr_core.ap_play`. Windows only for now: the mod
builder's compiled libraries (zstandard, mmh3) are bundled for Windows only.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
import threading
import zipfile
from typing import Any

import Utils
from CommonClient import ClientCommandProcessor, CommonContext, get_base_parser, gui_enabled, logger, server_loop

from . import GAME, _cache_root, _core  # noqa: F401 (_core: ootrr_core imported)

LIB = "lib"  # wheels in the .apworld: what the mod builder needs that Archipelago does not ship


def _wheel_fits(name: str) -> bool:
    parts = name[:-len(".whl")].split("-")
    if len(parts) < 5:
        return False
    python, abi, platform = parts[-3], parts[-2], parts[-1]
    pythons = set(python.split("."))
    if abi == "abi3":  # one wheel for this Python and the later ones
        pythons |= {f"cp{sys.version_info.major}{sys.version_info.minor}"
                    for p in pythons if int(p[3:] or 0) <= sys.version_info.minor}
    if not ({f"cp{sys.version_info.major}{sys.version_info.minor}", "py3"} & pythons):
        return False
    if platform == "any":
        return True
    return sys.platform == "win32" and platform == "win_amd64" and sys.maxsize > 2 ** 32


def _ensure_libraries() -> list[str]:
    """Puts the bundled wheels that fit this Python on `sys.path` (extracted once into Archipelago's cache);
    returns the missing modules' names (without the colour libraries: a mod builds without them)."""
    missing = []
    for module in ("zstandard", "ainb", "mmh3", "numpy", "archspec", "astc_encoder"):
        try:
            __import__(module)
        except ImportError:
            missing.append(module)
    if not missing:
        return []
    here = os.path.dirname(os.path.abspath(__file__))
    archive = getattr(globals().get("__loader__"), "archive", None)
    if os.path.isdir(os.path.join(here, LIB)):
        wheels = {n: os.path.join(here, LIB, n) for n in os.listdir(os.path.join(here, LIB))}
        opener = open
    elif archive:
        inner = os.path.relpath(here, archive).replace(os.sep, "/").strip("/")
        prefix = f"{inner}/{LIB}/" if inner and inner != "." else f"{LIB}/"
        with zipfile.ZipFile(archive) as zf:
            wheels = {n[len(prefix):]: n for n in zf.namelist() if n.startswith(prefix) and n.endswith(".whl")}
        opener = None
    else:
        return missing
    for name, source in sorted(wheels.items()):
        module = name.split("-")[0].lower()
        module = {"astc_encoder_py": "astc_encoder"}.get(module, module)
        if not name.endswith(".whl") or not _wheel_fits(name) or module not in missing:
            continue
        target = os.path.join(_cache_root(), "lib", name[:-len(".whl")])
        if not os.path.isdir(target):
            tmp = f"{target}.{os.getpid()}.tmp"
            shutil.rmtree(tmp, ignore_errors=True)
            if opener is open:
                with zipfile.ZipFile(source) as wheel:
                    wheel.extractall(tmp)
            else:
                with zipfile.ZipFile(archive) as zf, zf.open(source) as raw:
                    import io
                    with zipfile.ZipFile(io.BytesIO(raw.read())) as wheel:
                        wheel.extractall(tmp)
            try:
                os.replace(tmp, target)
            except OSError:
                shutil.rmtree(tmp, ignore_errors=True)
        if target not in sys.path:
            sys.path.insert(0, target)
    still = []
    for module in (m for m in missing if m not in ("numpy", "archspec", "astc_encoder")):
        try:
            __import__(module)
        except ImportError:
            still.append(module)
    return still


class OoTRRCommandProcessor(ClientCommandProcessor):
    ctx: "OoTRRContext"

    def _cmd_longshot(self, folder: str = "") -> bool:
        """Longshot's folder (Longshot 4: its profile folder). Without a folder: the one used."""
        from ootrr_core import ap_play
        if folder:
            found = ap_play.find_longshot(folder)
            if found is None:
                logger.info(f"No Longshot install in {folder}.")
                return False
            self.ctx.longshot = found
        logger.info(f"Longshot: {self.ctx.longshot or ap_play.find_longshot() or 'not found'}")
        return True

    def _cmd_play(self) -> bool:
        """Installs this seed's mod if needed, starts Longshot and the bridge again."""
        return self.ctx.start_play(rebuild=False)

    def _cmd_rebuild(self) -> bool:
        """Builds and installs this seed's mod again (Longshot closed), then starts Longshot."""
        return self.ctx.start_play(rebuild=True)


class OoTRRContext(CommonContext):
    game = GAME
    items_handling = 0b111  # every item: the bridge skips our own whose location the game already gave
    command_processor = OoTRRCommandProcessor
    want_slot_data = True

    def __init__(self, server_address: str | None, password: str | None) -> None:
        super().__init__(server_address, password)
        self.loop = asyncio.get_running_loop()
        self.longshot = None
        self.ap = None  # ootrr_core.ap_slot.ApSlot of the connected slot
        self.hub = None
        self.play_stop: threading.Event | None = None
        self.play_thread: threading.Thread | None = None

    async def server_auth(self, password_requested: bool = False) -> None:
        if password_requested and not self.password:
            await super().server_auth(password_requested)
        await self.get_username()
        await self.send_connect()

    # ---- the server ----
    def to_server(self, packet: dict[str, Any]) -> None:
        """From the bridge's thread."""
        if packet.get("cmd") == "StatusUpdate":
            self.finished_game = True
        asyncio.run_coroutine_threadsafe(self.send_msgs([packet]), self.loop)

    def death_from_game(self, cause: str) -> None:
        """From the bridge's thread: Link died, a DeathLink for the others (when the YAML turned it on)."""
        if "DeathLink" in self.tags:
            name = self.player_names.get(self.slot) or self.auth or "Link"
            text = f"{name} {cause}" if cause else f"{name} died."
            asyncio.run_coroutine_threadsafe(self.send_death(text), self.loop)

    def on_deathlink(self, data: dict[str, Any]) -> None:
        super().on_deathlink(data)  # logs it
        if self.hub is not None:
            self.hub.death(str(data.get("source") or "Someone"), str(data.get("cause") or ""))

    def location_name(self, location: int, finder: int) -> str:
        try:
            return self.location_names.lookup_in_slot(location, finder)
        except Exception:  # noqa: BLE001
            return f"Location {location}"

    def on_package(self, cmd: str, args: dict[str, Any]) -> None:
        if cmd == "Connected":
            self.connected_slot(args.get("slot_data") or {})
        elif cmd == "ReceivedItems" and self.hub is not None:
            self.hub.set_items(list(self.items_received))

    def connected_slot(self, slot_data: dict[str, Any]) -> None:
        from ootrr_core import __version__, ap_play, ap_slot
        raw = slot_data.get("apootrr")
        if raw is None:
            logger.error("This room was generated with an older OoTRR .apworld (no seed data in the slot data): "
                         "build the mod with the .apootrr file instead.")
            return
        try:
            ap = ap_slot.from_json(raw)
        except (KeyError, ValueError) as exc:
            logger.error(f"Seed data not readable: {exc}")
            return
        if ap.version and ap.version != __version__:
            logger.warning(f"This room was generated with OoTRR {ap.version}, this client is {__version__}: the mod "
                           "is built by this version.")
        same = self.ap is not None and ap_play.stamp(ap) == ap_play.stamp(self.ap)
        self.ap = ap
        if same and self.play_thread is not None and self.play_thread.is_alive():
            self.hub.set_items(list(self.items_received))  # reconnected: the bridge keeps going
            return
        self.hub = ap_play.ItemsHub(ap, self.to_server, self.location_name, send_death=self.death_from_game,
                                   team=lambda: int(self.team or 0))
        self.hub.set_items(list(self.items_received))
        self.loop.create_task(self.update_death_link(bool(ap.raw.get("death_link"))))
        self.start_play(rebuild=False)

    # ---- the game ----
    def start_play(self, rebuild: bool) -> bool:
        if self.ap is None:
            logger.info("Connect to the room first.")
            return False
        missing = _ensure_libraries()
        if missing:
            logger.error(f"Missing libraries for building the mod: {', '.join(missing)} (this client builds mods on "
                         "Windows with Archipelago's own Python only). Build it with the OoTRR app and the .apootrr "
                         "file instead.")
            return False
        self.stop_play()
        from ootrr_core import ap_play
        stop = threading.Event()

        def work() -> None:
            try:
                ap_play.play(self.ap, self.hub, stop, logger.info, self.longshot, rebuild)
            except Exception as exc:  # noqa: BLE001
                logger.exception(f"OoTRR: {exc}")
        self.play_stop = stop
        self.play_thread = threading.Thread(target=work, name="OoTRR Longshot", daemon=True)
        self.play_thread.start()
        return True

    def stop_play(self) -> None:
        if self.play_stop is not None:
            self.play_stop.set()
            self.play_stop = None

    async def shutdown(self) -> None:
        self.stop_play()
        await super().shutdown()

    def run_gui(self) -> None:
        from kvui import GameManager

        class OoTRRManager(GameManager):
            logging_pairs = [("Client", "Archipelago")]
            base_title = "Ocarina of Time Remake Client"

        self.ui = OoTRRManager(self)
        self.ui_task = asyncio.create_task(self.ui.async_run(), name="UI")


def launch(*args: str) -> None:
    async def main(parsed) -> None:
        ctx = OoTRRContext(parsed.connect, parsed.password)
        if parsed.name:
            ctx.auth = parsed.name
        ctx.server_task = asyncio.create_task(server_loop(ctx), name="server loop")
        if gui_enabled:
            ctx.run_gui()
        ctx.run_cli()
        await ctx.exit_event.wait()
        await ctx.shutdown()

    Utils.init_logging("OoTRRClient", exception_logger="Client")
    parser = get_base_parser(description="Ocarina of Time Remake Client, for OoTRR in Longshot.")
    parser.add_argument("--name", help="slot name")
    parser.add_argument("url", nargs="?", help="Archipelago connection url (archipelago://name:password@host:port)")
    parsed = parser.parse_args(args)
    if parsed.url:
        from urllib.parse import unquote, urlparse
        url = urlparse(parsed.url)
        parsed.connect = url.netloc.split("@")[-1] or parsed.connect
        if url.username:
            parsed.name = unquote(url.username)
        if url.password:
            parsed.password = unquote(url.password)
    import colorama
    colorama.just_fix_windows_console()
    asyncio.run(main(parsed))
    colorama.deinit()
