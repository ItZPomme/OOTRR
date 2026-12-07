"""Show Link's live world position in a click-through overlay above Longshot or Fritchii.

Longshot: the position comes from its control pipe (`HOS_CONTROL`, see `ootrr/longshot_control.py`), no mod
needed. Start Longshot through the overlay, or start it yourself with `HOS_CONTROL` set:

    python -m ootrr.tools.coords_overlay --launch            # starts Longshot with the control pipe
    python -m ootrr.tools.coords_overlay --pipe ootrr-mw     # attach to a Longshot already started with a pipe

Fritchii / Eden: the active mod must include the native module built with ``menutest --live-coords``; the
position is read from the emulator log:

    python -m ootrr.tools.coords_overlay --log               # (or with no option while Longshot is not running)
"""

from __future__ import annotations

import argparse
import ctypes
import os
import subprocess
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes
from pathlib import Path

from ..longshot_control import ControlError, Longshot
from .coords import LINE, default_log
from .longshot_support import find_longshot, game_running, launch_command

# Pipe names tried in turn when none is given: the overlay's own launch, the Multiworld window's, the docs' default.
LONGSHOT_PIPES = ("ootrr-overlay", "ootrr-mw", "1")
SUBSCRIBE_EVERY = 5  # frames between two positions (12 per second at 60 fps)

OVERLAY_WIDTH = 360
OVERLAY_HEIGHT = 68
COLOR_KEY = "#010203"
POLL_MS = 100
WINDOW_POLL_MS = 500
WINDOW_OFFSET = 20
PROCESS_ACCESS = 0x1000
STYLE_INDEX = -20
EXT_TRANSPARENT = 0x00000020
EXT_TOOLWINDOW = 0x00000080
EXT_LAYERED = 0x00080000
EXT_NOACTIVATE = 0x08000000
LWA_COLORKEY = 0x00000001
COLOR_KEYREF = 0x00030201  # Windows COLORREF stores #010203 as 0x00030201.


def parse_position(line: str) -> tuple[float, float, float] | None:
    match = LINE.search(line)
    if not match:
        return None
    return tuple(float(value) for value in match.groups())


def last_position(path: Path) -> tuple[float, float, float] | None:
    with path.open("rb") as stream:
        end = stream.seek(0, os.SEEK_END)
        pending = b""
        while end:
            start = max(0, end - 65536)
            stream.seek(start)
            block = stream.read(end - start) + pending
            lines = block.splitlines()
            if start:
                pending = lines[0] if lines else block
                lines = lines[1:]
            else:
                pending = b""
            for line in reversed(lines):
                position = parse_position(line.decode("utf-8", errors="replace"))
                if position is not None:
                    return position
            end = start
    return None


class LogSource:
    """Positions written by the native module in the Fritchii / Eden log."""

    label = "Fritchii"
    processes = ("fritchii", "eden")

    def __init__(self, path: Path) -> None:
        self.path = path
        self.file = path.open("rb")
        self.file.seek(0, os.SEEK_END)
        self.identity = self._identity(os.fstat(self.file.fileno()))
        self.position = last_position(path)
        self.place: str | None = None
        self.status = "Waiting for live position..."

    @staticmethod
    def _identity(stat: os.stat_result) -> tuple[int, int]:
        return stat.st_dev, stat.st_ino

    def poll(self) -> bool:
        """Read new log lines; True when the position changed."""
        stat = self.path.stat()
        if self._identity(stat) != self.identity or stat.st_size < self.file.tell():  # the emulator restarted
            self.file.close()
            self.file = self.path.open("rb")
            self.identity = self._identity(os.fstat(self.file.fileno()))
            self.position = last_position(self.path)
            self.file.seek(0, os.SEEK_END)
            return True
        changed = False
        while line := self.file.readline():
            position = parse_position(line.decode("utf-8", errors="replace"))
            if position is not None:
                self.position, changed = position, True
        return changed

    def close(self) -> None:
        self.file.close()


class LongshotSource:
    """Positions sent by Longshot's control pipe (`subscribe` "oot" events), read in a background thread."""

    label = "Longshot"
    processes = ("longshot",)

    def __init__(self, pipes: tuple[str, ...]) -> None:
        self.pipes = pipes
        self.position: tuple[float, float, float] | None = None
        self.place: str | None = None
        self.status = "Waiting for Longshot's control pipe..."
        self.lock = threading.Lock()
        self.version = 0
        self.seen = 0
        self.stop = threading.Event()
        self.game: Longshot | None = None
        threading.Thread(target=self._run, daemon=True).start()

    def _set(self, **values) -> None:
        with self.lock:
            for key, value in values.items():
                setattr(self, key, value)
            self.version += 1

    def _connect(self) -> Longshot | None:
        for pipe in self.pipes:
            try:
                return Longshot(pipe, timeout=0.3)
            except ControlError:
                continue
        return None

    def _run(self) -> None:
        while not self.stop.is_set():
            game = self._connect()
            if game is None:
                self._set(status="Waiting for Longshot's control pipe...")
                self.stop.wait(1.0)
                continue
            self.game = game
            try:
                with game:
                    self._set(status="Waiting for live position (title screen?)...")
                    game.call("subscribe", events=["oot"], every=SUBSCRIBE_EVERY)
                    for msg in game.events():
                        if self.stop.is_set():
                            return
                        if msg.get("event") != "oot":
                            continue
                        state = msg.get("game") or {}
                        pos = state.get("pos")
                        if pos and len(pos) >= 3 and not state.get("loading"):
                            self._set(position=tuple(float(v) for v in pos[:3]), place=state.get("map"))
            except (ControlError, OSError, ValueError):
                pass  # Longshot closed or restarted: connect again
            finally:
                self.game = None
            self._set(status="Longshot closed the pipe, waiting...", position=None, place=None)
            self.stop.wait(1.0)

    def poll(self) -> bool:
        with self.lock:
            changed, self.seen = self.version != self.seen, self.version
        return changed

    def close(self) -> None:
        self.stop.set()
        game = self.game
        if game is not None:
            try:
                game.close()  # unblocks the reading thread
            except OSError:
                pass


def launch_longshot(folder: Path | None, pipe: str) -> Path:
    """Start Longshot with its control pipe open (reads only: the overlay writes nothing)."""
    folder = folder or find_longshot()
    launch = launch_command(folder) if folder else None
    if launch is None:
        raise RuntimeError("Longshot not found (pass --longshot FOLDER: the Longshot 4 profile folder, or the "
                           "Longshot 3 folder of longshot.exe)")
    command, cwd = launch
    env = dict(os.environ, HOS_CONTROL=pipe, HOS_CONTROL_MEM="ro")
    subprocess.Popen(command, cwd=str(cwd), env=env)
    return Path(command[0])


class Win32:
    def __init__(self) -> None:
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._configure()

    def _configure(self) -> None:
        self.user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM),
                                           wintypes.LPARAM]
        self.user32.EnumWindows.restype = wintypes.BOOL
        self.user32.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user32.IsWindowVisible.restype = wintypes.BOOL
        self.user32.IsIconic.argtypes = [wintypes.HWND]
        self.user32.IsIconic.restype = wintypes.BOOL
        self.user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        self.user32.GetWindow.restype = wintypes.HWND
        self.user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        self.user32.GetClientRect.restype = wintypes.BOOL
        self.user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        self.user32.ClientToScreen.restype = wintypes.BOOL
        self.user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self.user32.GetWindowTextLengthW.restype = ctypes.c_int
        self.user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetWindowTextW.restype = ctypes.c_int
        self.kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel32.OpenProcess.restype = wintypes.HANDLE
        self.kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
        ]
        self.kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        self.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel32.CloseHandle.restype = wintypes.BOOL
        self.user32.SetLayeredWindowAttributes.argtypes = [
            wintypes.HWND, wintypes.DWORD, wintypes.BYTE, wintypes.DWORD
        ]
        self.user32.SetLayeredWindowAttributes.restype = wintypes.BOOL

        get_long = getattr(self.user32, "GetWindowLongPtrW", self.user32.GetWindowLongW)
        set_long = getattr(self.user32, "SetWindowLongPtrW", self.user32.SetWindowLongW)
        get_long.argtypes = [wintypes.HWND, ctypes.c_int]
        get_long.restype = ctypes.c_ssize_t
        set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_long.restype = ctypes.c_ssize_t
        self.get_window_long = get_long
        self.set_window_long = set_long

    def process_path(self, hwnd: int) -> str:
        pid = wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        handle = self.kernel32.OpenProcess(PROCESS_ACCESS, False, pid.value)
        if not handle:
            return ""
        try:
            buffer = ctypes.create_unicode_buffer(1024)
            length = wintypes.DWORD(len(buffer))
            if self.kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
                return buffer.value
            return ""
        finally:
            self.kernel32.CloseHandle(handle)

    def window_title(self, hwnd: int) -> str:
        length = self.user32.GetWindowTextLengthW(hwnd)
        buffer = ctypes.create_unicode_buffer(length + 1)
        self.user32.GetWindowTextW(hwnd, buffer, len(buffer))
        return buffer.value

    def emulator_rect(self, title_filter: str | None,
                      processes: tuple[str, ...]) -> tuple[int, int, int, int] | None:
        matches: list[tuple[int, tuple[int, int, int, int]]] = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        @callback_type
        def visit(hwnd: int, _: int) -> bool:
            if not self.user32.IsWindowVisible(hwnd) or self.user32.IsIconic(hwnd):
                return True
            if self.user32.GetWindow(hwnd, 4):  # GW_OWNER
                return True
            title = self.window_title(hwnd)
            if title_filter:
                if title_filter.casefold() not in title.casefold():
                    return True
            else:
                process = Path(self.process_path(hwnd)).stem.casefold()
                # By process (exact name for Longshot: its launcher is "LongshotLauncher"); by title only for
                # Fritchii (the OoTRR app's own window titles say "Longshot").
                if not any(process == name or (name != "longshot" and name in process)
                           or (name == "fritchii" and name in title.casefold()) for name in processes):
                    return True
            rect = wintypes.RECT()
            origin = wintypes.POINT(0, 0)
            if not self.user32.GetClientRect(hwnd, ctypes.byref(rect)):
                return True
            if not self.user32.ClientToScreen(hwnd, ctypes.byref(origin)):
                return True
            width, height = rect.right - rect.left, rect.bottom - rect.top
            if width > 0 and height > 0:
                matches.append((width * height, (origin.x, origin.y, width, height)))
            return True

        if not self.user32.EnumWindows(callback_type(visit), 0):
            raise ctypes.WinError(ctypes.get_last_error())
        return max(matches, default=(0, None), key=lambda entry: entry[0])[1]

    def make_click_through(self, hwnd: int) -> None:
        style = self.get_window_long(hwnd, STYLE_INDEX)
        flags = EXT_LAYERED | EXT_TRANSPARENT | EXT_TOOLWINDOW | EXT_NOACTIVATE
        ctypes.set_last_error(0)
        if self.set_window_long(hwnd, STYLE_INDEX, style | flags) == 0:
            error = ctypes.get_last_error()
            if error:
                raise ctypes.WinError(error)
        if not self.user32.SetLayeredWindowAttributes(hwnd, COLOR_KEYREF, 255, LWA_COLORKEY):
            raise ctypes.WinError(ctypes.get_last_error())

class PositionOverlay:
    def __init__(self, source: LogSource | LongshotSource, title_filter: str | None, x_offset: int,
                 y_offset: int) -> None:
        self.source = source
        self.title_filter = title_filter
        self.x_offset = x_offset
        self.y_offset = y_offset
        self.api = Win32()
        self.root = tk.Tk()
        self.root.title("OoTRR Link Coordinates")
        self.root.overrideredirect(True)
        self.root.configure(bg=COLOR_KEY)
        try:
            self.root.wm_attributes("-transparentcolor", COLOR_KEY)
        except tk.TclError as exc:
            self.root.destroy()
            raise RuntimeError("This Tk installation does not support a transparent overlay.") from exc
        self.root.attributes("-topmost", True)
        # Font sizes are in points: with Windows display scaling the text is wider than the default size.
        big = tkfont.Font(root=self.root, family="Consolas", size=14)
        small = tkfont.Font(root=self.root, family="Consolas", size=11, weight="bold")
        self.width = max(OVERLAY_WIDTH, big.measure(self.position_text(-99999.9, -99999.9, -99999.9)) + 24)
        self.line_y = small.metrics("linespace") + 10
        self.height = max(OVERLAY_HEIGHT, self.line_y + big.metrics("linespace") + 10)
        self.canvas = tk.Canvas(
            self.root, width=self.width, height=self.height, bg=COLOR_KEY, highlightthickness=0, bd=0
        )
        self.canvas.pack()
        self.root.geometry(f"{self.width}x{self.height}+20+20")
        self.root.update_idletasks()
        self.hwnd = int(self.root.wm_frame(), 0)
        self.api.make_click_through(self.hwnd)
        self.window_rect: tuple[int, int, int, int] | None = None
        self.attached = False
        self.window_poll = WINDOW_POLL_MS  # look for the game window at once
        self.draw()
        self.root.after(POLL_MS, self.update)

    @staticmethod
    def position_text(x: float, y: float, z: float) -> str:
        return f"X {x:9.1f}   Y {y:9.1f}   Z {z:9.1f}"

    def draw_text(self, text: str, x: int, y: int, size: int, color: str, bold: bool = False) -> None:
        font = ("Consolas", size, "bold" if bold else "normal")
        self.canvas.create_text(x + 1, y + 1, text=text, anchor="nw", font=font, fill="#17202b")
        self.canvas.create_text(x, y, text=text, anchor="nw", font=font, fill=color)

    def draw(self) -> None:
        source = self.source
        self.canvas.delete("all")
        header = f"LINK POSITION  {source.place}" if source.place else "LINK POSITION  (world X / Y / Z)"
        self.draw_text(header, 8, 6, 11, "#8de1ff", True)
        if source.position is not None:
            self.draw_text(self.position_text(*source.position), 8, self.line_y, 14, "#ffffff")
        elif not self.attached:
            self.draw_text(f"Waiting for the {source.label} window...", 8, self.line_y, 14, "#ffffff")
        else:
            self.draw_text(source.status, 8, self.line_y, 11, "#ffffff")
        self.root.update_idletasks()

    def update(self) -> None:
        changed = self.source.poll()
        self.window_poll += POLL_MS
        if self.window_poll >= WINDOW_POLL_MS:
            self.window_poll = 0
            self.window_rect = self.api.emulator_rect(self.title_filter, self.source.processes)
            if self.window_rect is None:
                self.attached = False
                self.root.geometry(f"{self.width}x{self.height}+20+20")
            else:
                left, top, width, height = self.window_rect
                x = left + min(self.x_offset, max(0, width - self.width))
                y = top + min(self.y_offset, max(0, height - self.height))
                self.attached = True
                self.root.geometry(f"{self.width}x{self.height}+{x}+{y}")
            changed = True
        if changed:
            self.draw()
        self.root.after(POLL_MS, self.update)

    def run(self) -> None:
        try:
            self.root.mainloop()
        finally:
            self.source.close()
            self.root.destroy()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--launch", action="store_true",
                        help="start Longshot with its control pipe open, then show its positions")
    parser.add_argument("--longshot", type=Path, help="Longshot folder for --launch (default: the newest install)")
    parser.add_argument("--pipe", help="Longshot's HOS_CONTROL value (default: try " + ", ".join(LONGSHOT_PIPES) + ")")
    parser.add_argument("--log", nargs="?", const=True, type=Path,
                        help="read the Fritchii / Eden log instead (optional path; default: the latest log)")
    parser.add_argument("--window-title", help="attach to a visible window whose title contains this text")
    parser.add_argument("--x", type=int, default=WINDOW_OFFSET, help="overlay offset from the game client left (default 20)")
    parser.add_argument("--y", type=int, default=WINDOW_OFFSET, help="overlay offset from the game client top (default 20)")
    args = parser.parse_args(argv)
    if os.name != "nt":
        parser.error("the desktop overlay currently requires Windows")
    if args.log and (args.launch or args.pipe):
        parser.error("--log reads Fritchii; --launch / --pipe are for Longshot")
    use_log = bool(args.log)
    if not (use_log or args.launch or args.pipe):  # no option: Longshot if it runs, else a Fritchii log if any
        use_log = not game_running("longshot") and default_log() is not None
    try:
        if use_log:
            path = args.log if isinstance(args.log, Path) else default_log()
            if path is None or not path.is_file():
                parser.error("emulator log not found; start Fritchii or pass --log PATH")
            print(f"Reading emulator log: {path}")
            source: LogSource | LongshotSource = LogSource(path)
        else:
            pipes = (args.pipe,) if args.pipe else LONGSHOT_PIPES
            if args.launch:
                if game_running("longshot"):
                    parser.error("Longshot is already running: close it first, or attach with --pipe")
                pipes = pipes[:1]
                print(f"Starting {launch_longshot(args.longshot, pipes[0])} (control pipe {pipes[0]})")
            print("Reading Longshot's control pipe: " + ", ".join(pipes))
            if not args.launch and not args.pipe:
                print("Longshot must be started with HOS_CONTROL set: --launch starts it that way.")
            source = LongshotSource(pipes)
        print("Close this window to stop the overlay.")
        PositionOverlay(source, args.window_title, args.x, args.y).run()
    except (OSError, RuntimeError, tk.TclError) as exc:
        parser.exit(1, f"coords_overlay: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
