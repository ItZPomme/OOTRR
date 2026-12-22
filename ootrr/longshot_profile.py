"""Longshot 4 install layout: profiles, the game read from its .nup, mods switched on in the profile.

Since Longshot 4.0 the launcher keeps everything under `%LOCALAPPDATA%\\Longshot\\data`:

- `profiles/<name>/`: `profile.json` (game, version id, mod list), `mods/<mod>/romfs`, `saves/`, `settings/`;
- `versions/<id>/Longshot.exe` (the builder: `Longshot.exe play --profile DIR` starts the game) and
  `versions/<id>/builds/default/` (`longshot-game.exe`, `data/longshot_romfs.idx`).

There is no extracted `romfs` folder any more: the game reads its files straight from the .nup through
`longshot_romfs.idx` (format below). The mod builder needs real files, so `resolve_romfs` copies the files it can
read (everything but the big asset folders) out of the .nup once, into a cache folder per game build.

`longshot_romfs.idx` ("LSRI" version 1, little-endian):
  0x00 magic "LSRI", u32 version, u32 entry count, u32, u64 size of the .nup, 32-byte hash of its TOC (same bytes as
  the .nup header at 0x18), u32 length of the .nup path, u32 length of the names; then the .nup path (UTF-8),
  padded to 8; entries of 32 bytes: u64 offset in the .nup, u64 file size, u64 stored size, u32 name offset, u16
  name length, u8 1 when the file is stored as a (plain) zstd frame, u8 0; then the names, one after another
  (offsets from the end of the entries). Reader: Longshot's host/romfs_index.c.

A mod folder copied into `mods/` after the profile's list was first written starts off (`"mods_recorded"`): it must be
listed in `profile.json` as `{"id": "local/<folder>", "path": "mods/<folder>", "on": true}`.
"""

from __future__ import annotations

import functools
import json
import os
import shutil
import struct
import sys
from pathlib import Path
from typing import Callable, Iterator

INDEX_MAGIC = b"LSRI"
INDEX_NAME = "longshot_romfs.idx"
PROFILE_FILE = "profile.json"
CACHE_MARK = ".ootrr_romfs.json"
CACHE_FORMAT = 1
CONTROL_ENV = "longshot_env.txt"
CONTROL_PIPE = "1"  # HOS_CONTROL: the control pipe of every OoTRR seed and multiworld (Windows: \\\\.\\pipe\\1)

# Asset folders the mod builder never reads (about 25 of the game's 26 GB), left in the .nup.
SKIPPED_TOP = {"Bake", "Effect", "Foliage", "Font2", "Model", "Movie", "Phive", "PreComputedCulling", "Shader",
               "Sound", "Tex", "TerrainArc", "Voice"}
SKIPPED_PREFIXES = ("Event/Movie/", "UI/CustomTex/", "UI/Tex/")


# ---- install layout -----------------------------------------------------------------------------------------------
def longshot_data_dir() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Longshot" / "data"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "Longshot" / "data"


def default_profile() -> Path | None:
    """The launcher's default profile, when Longshot 4 is installed."""
    profiles = longshot_data_dir() / "profiles"
    default = profiles / "default"
    if is_profile(default):
        return default
    try:
        found = sorted(p for p in profiles.iterdir() if is_profile(p))
    except OSError:
        return None
    return found[0] if found else None


def is_profile(path: Path | str | None) -> bool:
    return path is not None and (Path(path) / PROFILE_FILE).is_file()


def profile_for(folder: Path | str | None) -> Path | None:
    """The profile a folder of a Longshot 4 install stands for: the profile itself, or (a folder picked by hand)
    `Longshot`, `data`, `profiles`, `versions`, `versions/<id>` or anything inside one, mapped to the profile
    playing that version (else the default one). None outside a Longshot 4 install."""
    if folder is None:
        return None
    folder = Path(folder)
    if is_profile(folder):
        return folder
    data = None
    version_id = None
    for p in (folder, *list(folder.parents)[:5]):
        if (p / "profiles").is_dir() and (p / "versions").is_dir():
            data = p
            break
        if (p / "data" / "profiles").is_dir() and (p / "data" / "versions").is_dir():
            data = p / "data"
            break
        if p.parent.name == "versions":
            version_id = p.name
    if data is None:
        return None
    try:
        profiles = sorted((p for p in (data / "profiles").iterdir() if is_profile(p)),
                          key=lambda p: (p.name != "default", p.name))
    except OSError:
        return None
    if version_id:
        for profile in profiles:
            if read_profile(profile).get("version") == version_id:
                return profile
    return profiles[0] if profiles else None


def read_profile(profile: Path) -> dict:
    try:
        data = json.loads((profile / PROFILE_FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def profile_version_dir(profile: Path) -> Path | None:
    """`versions/<id>` of the version the profile plays (its "version"; else the newest built one)."""
    versions = profile.parent.parent / "versions"
    vid = read_profile(profile).get("version")
    if isinstance(vid, str) and vid and (versions / vid).is_dir():
        return versions / vid
    try:
        built = [p for p in versions.iterdir() if (p / "builds" / "default" / "data" / INDEX_NAME).is_file()]
    except OSError:
        return None
    return max(built, key=lambda p: (p / "builds" / "default" / "data" / INDEX_NAME).stat().st_mtime, default=None)


def profile_build_dir(profile: Path) -> Path | None:
    version = profile_version_dir(profile)
    build = version / "builds" / "default" if version else None
    return build if build and build.is_dir() else None


def profile_index(profile: Path) -> Path | None:
    build = profile_build_dir(profile)
    index = build / "data" / INDEX_NAME if build else None
    return index if index and index.is_file() else None


def profile_builder(profile: Path) -> Path | None:
    """The version's `Longshot.exe` (the builder, which also starts the game)."""
    version = profile_version_dir(profile)
    if version is None:
        return None
    for name in ("Longshot.exe", "longshot.exe", "Longshot", "longshot"):
        if (version / name).is_file():
            return version / name
    return None


def profile_version_name(profile: Path) -> str | None:
    version = profile_version_dir(profile)
    if version is None:
        return None
    for name in ("version.json", "longshot_release.json"):
        try:
            value = json.loads((version / name).read_text(encoding="utf-8")).get("version")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(value, str) and value:
            return value
    return version.name


def play_command(profile: Path) -> list[str] | None:
    builder = profile_builder(profile)
    return [str(builder), "play", "--profile", str(profile)] if builder else None


# ---- mod list -----------------------------------------------------------------------------------------------------
def enable_mod(profile: Path, mod_name: str, family: str = "OoTRR") -> bool:
    """Switch the mod `mods/<mod_name>` on in the profile's list, and other `local/<family>*` mods off (one OoTRR mod
    at a time). Keeps every other key and entry as written. False when the profile has no readable list."""
    path = profile / PROFILE_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    mods = data.get("mods")
    if not isinstance(mods, list):
        mods = data["mods"] = []
    mod_id = f"local/{mod_name}"
    found = False
    for entry in mods:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        if entry["id"] == mod_id:
            if found:
                continue
            found = True
            entry["on"] = True
            entry.setdefault("path", f"mods/{mod_name}")
            entry.pop("copied", None)  # switched by us: no longer "copied in and left off"
        elif entry["id"].startswith(f"local/{family}") and entry.get("on", True):
            entry["on"] = False
            entry.pop("copied", None)
    if not found:
        mods.append({"id": mod_id, "on": True, "path": f"mods/{mod_name}"})
    tmp = path.with_name(PROFILE_FILE + ".ootrr-tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return True


def enable_control(profile: Path, memory: bool = False) -> bool:
    """`HOS_CONTROL=1` in the profile's `longshot_env.txt`, so the control pipe is open however the game is started;
    `memory` (multiworld) also allows the bridge's memory writes. Other lines are kept. Windows only: elsewhere the
    value is a socket path, chosen at each launch. False when nothing could be written."""
    if os.name != "nt":
        return False
    wanted = {"HOS_CONTROL": CONTROL_PIPE}
    if memory:
        wanted["HOS_CONTROL_MEM"] = "rw"
    path = profile / CONTROL_ENV
    try:
        old = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
        keys = [line.split("=", 1)[0].strip() for line in old]
        lines = [f"{key}={wanted[key]}" if key in wanted else line for key, line in zip(keys, old)]
        lines += [f"{key}={value}" for key, value in wanted.items() if key not in keys]
        if lines != old:
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except (OSError, ValueError):
        return False
    return True


# ---- the grant mod (Longshot script mod, multiworld / Archipelago) --------------------------------------------------------
GRANT_MOD = "ootrr-grant"  # lower case on purpose: `enable_mod` only switches `local/OoTRR*` mods off
GRANT_MOD_ID = f"local/{GRANT_MOD}"
SCRIPT_MODS = Path(__file__).parent / "data" / "longshot_mod"
GRANT_SOURCE = SCRIPT_MODS / GRANT_MOD
# granted in profile.json: a permission granted at the game's prompt comes after the content stage, so the mod's flags
# (content.add) would only exist from the next start [game, 2026-12-15]
GRANT_PERMISSIONS = ["content.add", "state.read", "state.write", "items.grant", "storage"]
GRANT_CODES = GRANT_SOURCE / "grants.json"  # the items the mod gives, by code (1 + index)


def grant_flag(name: str, mod_id: str = GRANT_MOD_ID) -> str:
    """The game's name of one of the mod's flags (`content.flag`): `M` + FNV-1a (32 bits) of the mod's id in hex + `.`
    + its id, as Longshot names it (`local/ootrr-flagtest` -> `Mc586548a.Req`, seen in its log, 2026-12-15)."""
    h = 0x811C9DC5
    for byte in mod_id.encode("utf-8"):
        h = ((h ^ byte) * 0x01000193) & 0xFFFFFFFF
    return f"M{h:08x}.{name}"


def grant_room(room_hash: str) -> int:
    """The room as the grant mod's `Room` flag holds it: 31 bits of its hash (a positive Int)."""
    try:
        value = int(room_hash, 16)
    except ValueError:
        value = int(grant_flag("", room_hash)[1:9], 16)
    return value & 0x7FFFFFFF


@functools.lru_cache(maxsize=1)
def grant_codes() -> tuple[str, ...]:
    """The grant mod's item list: an item's code is 1 + its index."""
    return tuple(json.loads(GRANT_CODES.read_text(encoding="utf-8")))


def install_grant_mod(profile: Path) -> bool:
    """Copies the grant mod into the profile (`mods/ootrr-grant`, only the files that changed: Longshot reloads a mod
    whose files change) and lists it on, with its permissions granted. It gives received items through Longshot's own
    `items.grant` instead of Navi's way-back event. False when the profile's list cannot be read or written."""
    try:
        (profile / "mods" / GRANT_MOD / "inbox.json").unlink(missing_ok=True)  # the file mailbox of 0.38 builds
    except OSError:
        return False
    return _install_script_mod(profile, GRANT_MOD, GRANT_PERMISSIONS)


def _install_script_mod(profile: Path, name: str, permissions: list[str]) -> bool:
    """Copies `data/longshot_mod/<name>` into the profile (only the files that changed) and lists it on, with these
    permissions granted. False when the profile's list cannot be read or written."""
    source, dest, mod_id = SCRIPT_MODS / name, profile / "mods" / name, f"local/{name}"
    try:
        for src in source.rglob("*"):
            target = dest / src.relative_to(source)
            if src.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            elif not target.is_file() or target.read_bytes() != src.read_bytes():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)
        path = profile / PROFILE_FILE
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        mods = data.setdefault("mods", [])
        entry = next((m for m in mods if isinstance(m, dict) and m.get("id") == mod_id), None)
        if entry is None:
            entry = {"id": mod_id, "on": True, "path": f"mods/{name}"}
            mods.append(entry)
        granted = entry.get("granted") if isinstance(entry.get("granted"), list) else []
        if entry.get("on") is True and all(p in granted for p in permissions):
            return True
        entry["on"] = True
        entry.pop("copied", None)
        entry["granted"] = granted + [p for p in permissions if p not in granted]
        _write_profile(path, data)
        return True
    except (OSError, ValueError, AttributeError):
        return False


def _write_profile(path: Path, data: dict) -> None:
    tmp = path.with_name(PROFILE_FILE + ".ootrr-tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# ---- the keys mod (Longshot script mod: a Keys tab in the pause menu) ----------------------------------------------
KEYS_MOD = "ootrr-keys"  # lower case, like the grant mod
KEYS_PERMISSIONS = ["state.read", "ui.pausemenu"]


def wants_keys_mod(settings: dict) -> bool:
    """A seed whose small or boss keys can be found away from their vanilla chest."""
    shuffled = ("own_dungeon", "any_dungeon", "random")
    return (settings.get("small_keys") in shuffled or settings.get("boss_keys") in shuffled
            or settings.get("ganon_boss_key", "boss_keys") not in ("boss_keys", "vanilla", "removed"))


def set_keys_mod(profile: Path, wanted: bool) -> bool:
    """Installs the keys mod, or switches it off (a previous seed's) when not wanted. True when it is now on."""
    if wanted:
        return _install_script_mod(profile, KEYS_MOD, KEYS_PERMISSIONS)
    path = profile / PROFILE_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        for entry in data.get("mods", []):
            if isinstance(entry, dict) and entry.get("id") == f"local/{KEYS_MOD}" and entry.get("on", True):
                entry["on"] = False
                _write_profile(path, data)
    except (OSError, ValueError, AttributeError):
        pass
    return False


def grant_mod_on(profile: Path | None) -> bool:
    """The profile lists the grant mod as on and its folder is there (whether it runs is seen in the game: its flags)."""
    if profile is None:
        return False
    try:
        data = json.loads((profile / PROFILE_FILE).read_text(encoding="utf-8-sig"))
        entries = [m for m in data.get("mods", []) if isinstance(m, dict) and m.get("id") == GRANT_MOD_ID]
    except (OSError, ValueError, AttributeError):
        return False
    return bool(entries) and entries[0].get("on") is True and (profile / "mods" / GRANT_MOD / "mod.toml").is_file()


# ---- RomFS from the .nup ------------------------------------------------------------------------------------------
class RomfsIndex:
    """`longshot_romfs.idx`: where each RomFS file lies in the .nup."""

    def __init__(self, path: Path):
        self.path = Path(path)
        data = self.path.read_bytes()
        magic, version, count = struct.unpack_from("<4sII", data, 0)
        if magic != INDEX_MAGIC or version != 1:
            raise ValueError(f"{self.path}: not a Longshot RomFS index (version 1)")
        self.nup_hash = data[0x18:0x38]
        path_len, names_len = struct.unpack_from("<II", data, 0x38)
        self.nup = Path(data[0x40:0x40 + path_len].decode("utf-8"))
        start = (0x40 + path_len + 7) // 8 * 8
        names = start + count * 32
        if names + names_len != len(data):
            raise ValueError(f"{self.path} is damaged: open Longshot to build the game again")
        # name -> (offset in the .nup, file size, stored size, stored as a zstd frame)
        self.entries: dict[str, tuple[int, int, int, bool]] = {}
        for i in range(count):
            offset, size, stored, name_off, name_len, zstd, pad = struct.unpack_from("<QQQIHBB", data, start + i * 32)
            if zstd > 1 or pad:
                raise ValueError(f"{self.path}: unknown entry kind (a newer Longshot?)")
            name = data[names + name_off:names + name_off + name_len].decode("utf-8")
            self.entries[name] = (offset, size, stored if zstd else size, bool(zstd))

    @property
    def key(self) -> str:
        return self.nup_hash[:8].hex()

    def check_nup(self) -> None:
        try:
            with open(self.nup, "rb") as f:
                head = f.read(0x38)
        except OSError as exc:
            raise FileNotFoundError(f"the game file of Longshot is missing: {self.nup} ({exc})") from None
        if head[:3] != b"NUP" or head[0x18:0x38] != self.nup_hash:
            raise ValueError(f"{self.nup} is not the game file Longshot was built from: open Longshot once")

    def files(self, keep: Callable[[str], bool]) -> Iterator[tuple[str, int, int, int, bool]]:
        """(name, offset, size, stored size, zstd) of the files kept."""
        for name, entry in self.entries.items():
            if keep(name):
                yield (name, *entry)


def _tint_assets() -> set[str]:
    """Model and texture files the pot tint copies (`ModBuilder` pot tint): kept despite their folders."""
    from . import pot_tint
    actors = [f"Obj_Pot_A_0{i}" for i in range(1, 9)] + list(pot_tint.OTHER_MODELS)
    names = set()
    for actor in actors:
        project, model, _ = pot_tint.model_info(actor)
        names.add(f"Model/{project}.{model}.bfres.zs")
        names.add(f"Model/{project}.anim.bfres.zs")
        names.update(f"Tex/{tex}.bntx.zs" for tex in pot_tint.albedos(actor))
    return names


def _collision_assets() -> set[str]:
    """Static compounds the builder changes (baked collision taken away): kept despite Phive being skipped."""
    from . import entrances, world
    cells = set(world.ZORA_RIVER_AIR_WALLS)
    for entrance in entrances.dungeons().values():
        cells.update(entrance.get("adult_collision", {}))
    return {cell + ".zs" for cell in cells}


def extra_assets() -> set[str]:
    """Files kept despite their folders: the pot tint's models and textures, the Archipelago model's donor, the
    static compounds the builder changes, the textures and models the cosmetic colours repaint
    and the 3D preview of the Colours tab reads."""
    from . import ap_model, chests, cosmetics, music, preview3d, sounds
    return (_tint_assets() | ap_model.romfs_files() | chests.romfs_files() | _collision_assets() | cosmetics.romfs_files()
            | preview3d.romfs_files() | music.romfs_files() | sounds.romfs_files())


def keep_file(name: str, extra: set[str] = frozenset()) -> bool:
    if name in extra:
        return True
    return name.split("/", 1)[0] not in SKIPPED_TOP and not name.startswith(SKIPPED_PREFIXES)


def cache_root() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "OoTRR" / "romfs-cache"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "ootrr" / "romfs"


def index_of(path: Path | str) -> Path | None:
    """The RomFS index a `--romfs` value names: a Longshot profile, a build folder or the index itself."""
    path = Path(path)
    if path.is_file() and path.name == INDEX_NAME:
        return path
    if is_profile(path):
        return profile_index(path)
    for candidate in (path / "data" / INDEX_NAME, path / "builds" / "default" / "data" / INDEX_NAME):
        if candidate.is_file():
            return candidate
    return None


def cache_dir(index: Path) -> Path:
    return cache_root() / RomfsIndex(index).key


def _cache_ready(folder: Path, key: str) -> bool:
    try:
        mark = json.loads((folder / CACHE_MARK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return mark.get("format") == CACHE_FORMAT and mark.get("key") == key


def extract(index_path: Path, log: Callable[[str], None] = print) -> Path:
    """Copy the builder's files out of the .nup once (cache folder per game build); return that RomFS folder."""
    index = RomfsIndex(index_path)
    root = cache_root()
    dest = root / index.key
    extra = extra_assets()
    if _cache_ready(dest, index.key):
        missing = {name for name in extra if not (dest / name).is_file()}
        if missing:  # a cache made before these files were kept: add them only
            index.check_nup()
            _copy_files(index, sorted(index.files(lambda n: n in missing), key=lambda f: f[1]), dest)
        return dest
    index.check_nup()
    files = sorted(index.files(lambda n: keep_file(n, extra)), key=lambda f: f[1])  # in .nup order: fewer seeks
    total = sum(f[3] for f in files)
    log(f"Reading the game's files from {index.nup.name} (first time only, {total / 1e6:.0f} MB)...")
    tmp = root / f"{index.key}.part"
    if tmp.exists():
        shutil.rmtree(tmp)
    _copy_files(index, files, tmp, log, total)
    (tmp / CACHE_MARK).write_text(json.dumps({"format": CACHE_FORMAT, "key": index.key, "files": len(files),
                                              "nup": str(index.nup)}), encoding="utf-8")
    if dest.exists():
        shutil.rmtree(dest)
    os.replace(tmp, dest)
    for old in root.iterdir():  # earlier game builds: not needed any more
        if old != dest and old.is_dir():
            shutil.rmtree(old, ignore_errors=True)
    log(f"Game files ready: {dest}")
    return dest


def _copy_files(index: RomfsIndex, files: list, out_root: Path, log: Callable[[str], None] | None = None,
                total: int = 0) -> None:
    """Copies `files` (`RomfsIndex.files` entries) out of the .nup into `out_root`; progress to `log`."""
    done = 0
    step = max(total // 10, 1)
    shown = step
    unzstd = None
    with open(index.nup, "rb") as nup:
        for name, offset, size, stored, zstd in files:
            out = out_root / name
            out.parent.mkdir(parents=True, exist_ok=True)
            nup.seek(offset)
            data = nup.read(stored)
            if len(data) != stored:
                raise OSError(f"{index.nup} is shorter than its index says ({name})")
            if zstd:  # a file the .nup keeps as a zstd frame (plain zstd, around the game's own .zs bytes)
                if unzstd is None:
                    import zstandard
                    unzstd = zstandard.ZstdDecompressor()
                data = unzstd.decompress(data, max_output_size=size)
                if len(data) != size:
                    raise ValueError(f"{name}: unpacked to {len(data)} bytes, the index says {size}")
            out.write_bytes(data)
            done += stored
            if log is not None and total and done >= shown:
                log(f"  {done * 100 // total}%")
                while shown <= done:
                    shown += step


def resolve_romfs(path: Path | str, log: Callable[[str], None] = print) -> Path:
    """A `--romfs` value made into a RomFS folder: a Longshot profile (or its index) is read from the .nup."""
    index = index_of(path)
    return extract(index, log) if index else Path(path)


def cached_romfs(path: Path | str) -> Path | None:
    """The RomFS folder of a Longshot profile when already copied out (nothing read from the .nup)."""
    index = index_of(path)
    if index is None:
        return None
    try:
        key = RomfsIndex(index).key
    except (OSError, ValueError):
        return None
    folder = cache_root() / key
    return folder if _cache_ready(folder, key) else None


def main(argv: list[str] | None = None) -> int:
    """python -m ootrr.longshot_profile [PROFILE]: copy the game's files out of Longshot's .nup, print the folder."""
    args = sys.argv[1:] if argv is None else argv
    profile = Path(args[0]) if args else default_profile()
    if profile is None:
        print("Longshot profile not found")
        return 1
    index = index_of(profile)
    if index is None:
        print(f"No RomFS index for {profile}: start the game once from Longshot")
        return 1
    print(extract(index))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
