"""Updates the Archipelago world (`ootrr_remake.apworld`) from the app.

The CI uploads the built `.apworld` to every release (release-desktop-assets.yml). `update` downloads the one of the
latest release (size and SHA-256 checked, see `updates.download`) and puts it in Archipelago's `custom_worlds`, in
place of the old one. Close Archipelago's Launcher first: it reads the file at start.
"""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

from . import updates

NAME = "ootrr_remake.apworld"
DEFAULT_AP_DIR = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Archipelago"


def custom_worlds(ap_dir: Path | None = None) -> Path:
    return (ap_dir or DEFAULT_AP_DIR) / "custom_worlds"


def is_archipelago_dir(path: Path | None) -> bool:
    return bool(path) and custom_worlds(path).is_dir()


def installed_version(ap_dir: Path | None = None) -> str | None:
    """`world_version` of the installed .apworld, None if there is none or it cannot be read."""
    path = custom_worlds(ap_dir) / NAME
    try:
        with zipfile.ZipFile(path) as zf:
            return str(json.loads(zf.read(f"{path.stem}/archipelago.json"))["world_version"])
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None


def update(ap_dir: Path | None = None, progress=None) -> tuple[str, str | None, str | None]:
    """Downloads the latest release's .apworld into `ap_dir`/custom_worlds. Returns (release tag, version it replaces
    or None, installed version). Raises `updates.UpdateError`."""
    if not is_archipelago_dir(ap_dir or DEFAULT_AP_DIR):
        raise updates.UpdateError(f"{custom_worlds(ap_dir)} not found: pick Archipelago's folder")
    release = updates.latest_release(10.0)
    if not release:
        raise updates.UpdateError("could not reach GitHub")
    asset = release["assets"].get(NAME)
    if not asset:
        raise updates.UpdateError(f"{release['tag']} has no {NAME} yet (it is uploaded a few minutes after a release)")
    target = custom_worlds(ap_dir) / NAME
    before = installed_version(ap_dir)
    new = updates.download(asset, target, progress)  # <target>.new, checked
    try:
        with zipfile.ZipFile(new) as zf:  # a real .apworld of this game
            now = str(json.loads(zf.read(f"{target.stem}/archipelago.json"))["world_version"])
        os.replace(new, target)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        updates._remove(new)
        raise updates.UpdateError(f"the file could not be installed ({exc}); is Archipelago open?") from exc
    return release["tag"], before, now
