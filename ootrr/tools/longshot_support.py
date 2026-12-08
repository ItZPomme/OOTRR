"""Platform-specific paths and process helpers for the Longshot desktop tools."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from ..longshot_profile import (default_profile, index_of, is_profile, play_command, profile_builder, profile_for,
                                profile_version_name)


LONGSHOT_BINARIES = ("longshot.exe",) if os.name == "nt" else ("longshot",)
GAME_PROCESSES = {
    "longshot": {"longshot", "longshot.exe", "longshot-game", "longshot-game.exe"},
    "eden": {"eden", "eden.exe", "fritchii", "fritchii.exe", "yuzu", "yuzu.exe", "suyu", "suyu.exe",
             "citron", "citron.exe", "sudachi", "sudachi.exe"},
}
CHANNEL_ORDER = ("stable", "", "rc")


def longshot_bases() -> tuple[Path, ...]:
    base = Path.home() / "Games" / "Longshot"
    return (base, Path("C:/Games/Longshot")) if os.name == "nt" else (base,)


def app_data_dir() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))


def longshot_binary(folder: Path) -> Path | None:
    """Longshot's executable: the version's builder for a Longshot 4 profile, else the version folder's own."""
    if is_profile(folder):
        return profile_builder(Path(folder))
    for name in LONGSHOT_BINARIES:
        path = folder / name
        if path.is_file() and (os.name == "nt" or os.access(path, os.X_OK)):
            return path
    return None


def longshot_game_binary(folder: Path) -> Path | None:
    if is_profile(folder):
        return profile_builder(Path(folder))
    if sys.platform == "linux":
        path = folder / "bin" / "longshot"
        return path if path.is_file() and os.access(path, os.X_OK) else None
    return longshot_binary(folder)


def launch_command(folder: Path) -> tuple[list[str], Path] | None:
    """(command, working folder) that starts the game: `Longshot.exe play --profile DIR` for a Longshot 4 profile."""
    if is_profile(folder):
        command = play_command(Path(folder))
        return (command, Path(command[0]).parent) if command else None
    executable = longshot_game_binary(folder)
    return ([str(executable)], Path(folder)) if executable else None


def longshot_romfs(folder: Path | None) -> Path | None:
    """What to pass as `--romfs`: the profile itself for Longshot 4 (read from its .nup), else `<version>/romfs`."""
    if folder is None:
        return None
    return Path(folder) if is_profile(folder) else Path(folder) / "romfs"


def longshot_version(folder: Path) -> str:
    if is_profile(folder):
        return profile_version_name(Path(folder)) or Path(folder).name
    try:
        for line in (Path(folder) / "longshot_version.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("version="):
                return line.split("=", 1)[1]
    except OSError:
        pass
    return Path(folder).name


def valid_romfs(path: Path) -> bool:
    """An extracted RomFS, or a Longshot 4 profile whose game files are read from its .nup."""
    path = Path(path)
    return ((path / "GameData").is_dir() and (path / "Pack").is_dir()) or index_of(path) is not None


def _version_key(name: str) -> tuple:
    main, _, pre = name.lstrip("vV").partition("-")
    nums = tuple(int(x) if x.isdigit() else 0 for x in main.split("."))
    pre_nums = tuple(int(x) for x in re.findall(r"\d+", pre))
    return nums, (1,) if not pre else (0,) + pre_nums


def find_longshot(bases: tuple[Path, ...] | None = None) -> Path | None:
    """Longshot 4's default profile; else (Longshot 3) the newest version folder, preferring stable, then the old
    layout, then release candidates."""
    if bases is None:
        profile = default_profile()
        if profile is not None and profile_builder(profile) is not None:
            return profile
    for base in bases if bases is not None else longshot_bases():
        if not base.is_dir():
            continue
        for channel in CHANNEL_ORDER:
            folder = base / channel if channel else base
            if not folder.is_dir():
                continue
            found = [path for path in folder.iterdir() if path.is_dir() and longshot_binary(path)]
            if found:
                return max(found, key=lambda path: _version_key(path.name))
        channels = sorted((path for path in base.iterdir() if path.is_dir() and path.name not in CHANNEL_ORDER),
                          key=lambda path: path.name)
        for channel in channels:
            found = [path for path in channel.iterdir() if path.is_dir() and longshot_binary(path)]
            if found:
                return max(found, key=lambda path: _version_key(path.name))
    return None


def longshot_folder(path: Path | str | None) -> Path | None:
    """The folder to use for a folder picked (or saved): in a Longshot 4 install, its profile (a `versions/<id>`
    folder has a Longshot.exe too, but no romfs nor mods of its own); else a Longshot 3 version folder."""
    if not path:
        return None
    profile = profile_for(path)
    if profile is not None:
        return profile if profile_builder(profile) is not None else None
    return Path(path) if longshot_binary(Path(path)) else None


def saved_longshot(path: str | None) -> Path | None:
    """Keep the saved install if it still exists; otherwise find the current install."""
    return longshot_folder(path) or find_longshot()


def _process_names(pid_dir: Path) -> set[str]:
    names = set()
    try:
        names.add((pid_dir / "comm").read_text(encoding="utf-8").strip().lower())
    except OSError:
        pass
    try:
        names.add((pid_dir / "exe").resolve().name.lower())
    except OSError:
        pass
    try:
        command = (pid_dir / "cmdline").read_bytes().split(b"\0", 1)[0].decode(errors="replace")
        if command:
            names.add(Path(command).name.lower())
    except OSError:
        pass
    return names


def game_running(target: str = "longshot", proc_root: Path = Path("/proc")) -> bool:
    names = GAME_PROCESSES[target]
    if os.name == "nt":
        try:
            # Bytes, decoded here: with text=True a process name outside the decoding code page
            # kills Windows' reader thread and stdout comes back None (seen under Archipelago).
            raw = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True,
                                 creationflags=0x08000000).stdout
        except OSError:
            return False
        out = (raw or b"").decode("utf-8", errors="replace").lower()
        return any(line.split(",", 1)[0].strip('"') in names for line in out.splitlines())
    if sys.platform == "darwin":
        try:
            out = subprocess.run(["pgrep", "-x", *sorted(names)], capture_output=True, text=True)
        except OSError:
            return False
        return out.returncode == 0
    try:
        pid_dirs = (path for path in proc_root.iterdir() if path.name.isdigit())
        return any(_process_names(path) & names for path in pid_dirs)
    except OSError:
        return False


def open_path(path: str | Path) -> None:
    path = str(path)
    if os.name == "nt":
        os.startfile(path)
    else:
        command = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([command, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)