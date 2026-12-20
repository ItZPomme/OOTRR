"""Updates: is there a newer OoTRR release on GitHub than this one (`__version__`), and can this app install it?

The desktop app asks once at start, in a background thread, and shows an update button. Offline, rate limited or any
other error: no answer, the app says nothing. Nothing is downloaded until the player clicks the button.
The "What's new" window lists the notes of the last releases (`recent_releases`, `summary`).

A packaged app (Windows exe or Linux AppImage) can replace itself: `installable` finds its release asset, `download`
writes it next to the running file and checks its size and SHA-256 (the digest GitHub gives), `apply` swaps the two
files and `restart` starts the new one. Windows cannot overwrite a running exe but can rename it, so the old one stays
as `<name>.old` until the next start (`cleanup`). Run from source, or if a release has no such asset (yet: they are
uploaded by CI after the release is published), the app opens the release page instead.

Every import is at the top on purpose: after `apply`, a packaged app must not load another module, since PyInstaller
reads them from the executable's path, which then holds the new version.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import __version__

REPO = "ItZPomme/OOTRR"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"  # latest published, non-prerelease release
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
LIST_API = f"https://api.github.com/repos/{REPO}/releases?per_page=20"  # newest first
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"  # assets are only taken from here
ASSETS = {"win32": "{app}.exe", "linux": "{app}-x86_64.AppImage"}  # names given by release-desktop-assets.yml


class UpdateError(Exception):
    """The update could not be installed; the current version is untouched."""


@dataclass(frozen=True)
class Asset:
    name: str
    url: str
    size: int
    sha256: str


def parse_version(text: str) -> tuple[int, ...] | None:
    """(0, 3, 0) from "v0.3.0" or "0.3.0"; None if it is not a version number."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip(), re.IGNORECASE)
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def is_newer(tag: str, current: str = __version__) -> bool:
    new, cur = parse_version(tag), parse_version(current)
    if new is None or cur is None:
        return False
    width = max(len(new), len(cur))
    return new + (0,) * (width - len(new)) > cur + (0,) * (width - len(cur))


def _assets(listed) -> dict[str, Asset]:
    """The release's downloadable files: only finished uploads of this repository that come with a SHA-256."""
    out = {}
    for a in listed if isinstance(listed, list) else []:
        if not isinstance(a, dict) or a.get("state") != "uploaded":
            continue
        name, url, size = a.get("name"), a.get("browser_download_url"), a.get("size")
        digest = re.fullmatch(r"sha256:([0-9a-fA-F]{64})", str(a.get("digest")))
        if (isinstance(name, str) and isinstance(url, str) and url.startswith(DOWNLOADS)
                and isinstance(size, int) and size > 0 and digest):
            out[name] = Asset(name, url, size, digest.group(1).lower())
    return out


def _get_json(url: str, timeout: float):
    """The decoded answer of GitHub's API, or None on any error."""
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "OoTRR-App"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, http.client.HTTPException):
        return None


def recent_releases(count: int = 5, timeout: float = 5.0) -> list[dict] | None:
    """[{"tag", "date": "YYYY-MM-DD", "notes"}] of the last `count` published releases, newest first; None on any
    error."""
    data = _get_json(LIST_API, timeout)
    if not isinstance(data, list):
        return None
    out = [{"tag": r["tag_name"], "date": str(r.get("published_at") or "")[:10], "notes": str(r.get("body") or "")}
           for r in data if isinstance(r, dict) and isinstance(r.get("tag_name"), str)
           and not r.get("draft") and not r.get("prerelease")]
    return out[:count]


def summary(notes: str) -> list[tuple[str, str]]:
    """The notes of a release as ("heading" | "bullet" | "text", plain text) lines, without their "Updating" section
    (install instructions, not changes)."""
    out, skipped = [], False
    for line in notes.splitlines():
        line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line.strip()).replace("**", "").replace("`", "")
        heading = re.match(r"#+\s*(.*)", line)
        if heading:
            skipped = heading.group(1).strip().lower() == "updating"
            kind, line = "heading", heading.group(1)
        elif line.startswith(("- ", "* ")):
            kind, line = "bullet", line[2:]
        else:
            kind = "text"
        if line and not skipped:
            out.append((kind, line))
    return out


def latest_release(timeout: float = 5.0) -> dict | None:
    """{"tag": "v0.4.0", "name": ..., "url": release page, "assets": {name: Asset}} of the latest release, or None
    on any error."""
    data = _get_json(LATEST_API, timeout)
    if not isinstance(data, dict):
        return None
    tag = data.get("tag_name")
    if not isinstance(tag, str):
        return None
    url = data.get("html_url")
    if not (isinstance(url, str) and url.startswith(f"https://github.com/{REPO}/")):
        url = RELEASES_PAGE
    return {"tag": tag, "name": data.get("name") or tag, "url": url, "assets": _assets(data.get("assets"))}


def check(timeout: float = 5.0) -> dict | None:
    """The latest release if it is newer than this version, else None."""
    rel = latest_release(timeout)
    return rel if rel and is_newer(rel["tag"]) else None


def packaged_file() -> Path | None:
    """The file an update replaces: the running Windows exe or Linux AppImage. None when run from source (or on a
    platform without a release asset)."""
    if not getattr(sys, "frozen", False):
        return None
    if sys.platform == "win32":
        return Path(sys.executable)
    if sys.platform == "linux":
        # APPIMAGE and APPDIR are inherited by child processes: only trust them if we run from inside that AppImage
        image, mount = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
        if image and mount and Path(sys.executable).resolve().is_relative_to(Path(mount).resolve()):
            return Path(image)
    return None


def installable(release: dict, app: str = "OoTRR-App") -> tuple[Asset, Path] | None:
    """(asset to download, file it replaces) if this app can update itself to `release`, else None."""
    target = packaged_file()
    if target is None:
        return None
    asset = release.get("assets", {}).get(ASSETS[sys.platform].format(app=app))
    return (asset, target) if asset else None


def _beside(target: Path, suffix: str) -> Path:
    return target.with_name(target.name + suffix)


def download(asset: Asset, target: Path, progress=None, timeout: float = 30.0) -> Path:
    """Downloads `asset` to `<target>.new` (same folder, so `apply` is a rename) and checks its size and SHA-256.
    `progress(done, size)` is called as it goes."""
    new = _beside(target, ".new")
    req = urllib.request.Request(asset.url, headers={"User-Agent": "OoTRR-App"})
    digest, done = hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(new, "wb") as out:
            while chunk := resp.read(1 << 16):
                done += len(chunk)
                if done > asset.size:
                    break
                out.write(chunk)
                digest.update(chunk)
                if progress:
                    progress(done, asset.size)
        if done != asset.size:
            raise UpdateError(f"the download is incomplete or has the wrong size ({done} of {asset.size} bytes)")
        if digest.hexdigest() != asset.sha256:
            raise UpdateError("the downloaded file does not match the release's SHA-256")
    except (OSError, http.client.HTTPException, UpdateError) as exc:
        _remove(new)
        raise exc if isinstance(exc, UpdateError) else UpdateError(str(exc)) from exc
    return new


def apply(new: Path, target: Path) -> None:
    """Puts the downloaded file in place of `target`. On failure the current file is left (or put back) in place."""
    try:
        if sys.platform == "win32":
            old = _beside(target, ".old")
            _remove(old)
            os.replace(target, old)  # allowed on a running exe, unlike overwriting it
            try:
                os.replace(new, target)
            except OSError:
                os.replace(old, target)
                raise
        else:
            os.chmod(new, os.stat(target).st_mode | 0o111)
            os.replace(new, target)
    except OSError as exc:
        _remove(new)
        raise UpdateError(str(exc)) from exc


def restart_env(environ=None) -> dict[str, str]:
    """The environment of the new app, without what this PyInstaller app set for itself."""
    env = dict(os.environ if environ is None else environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"  # unpack again instead of reusing this process's files
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        for name in ("TCL_LIBRARY", "TK_LIBRARY"):
            if env.get(name, "").startswith(bundle):
                del env[name]
    if sys.platform == "linux":
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if original is None:
            env.pop("LD_LIBRARY_PATH", None)
        else:
            env["LD_LIBRARY_PATH"] = original
    return env


def restart(target: Path) -> None:
    """Starts the updated app; the caller then quits."""
    try:
        subprocess.Popen([str(target)], env=restart_env(), close_fds=True)
    except OSError as exc:
        raise UpdateError(str(exc)) from exc


def _remove(path: Path) -> bool:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        return False
    return True


def cleanup(target: Path | None = None, tries: int = 20, delay: float = 0.5) -> None:
    """Removes what an earlier update left: the replaced exe, an interrupted download. Retries for a while, since the
    old app may still be closing (run it in a background thread)."""
    target = target or packaged_file()
    if target is None:
        return
    _remove(_beside(target, ".new"))
    old = _beside(target, ".old")
    for i in range(tries):
        if _remove(old):
            return
        if i + 1 < tries:
            time.sleep(delay)
