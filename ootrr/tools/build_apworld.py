"""Builds the Archipelago world (`.apworld`) of OoTRR.

    python -m ootrr.tools.build_apworld                   # output/ootrr_remake.apworld
    python -m ootrr.tools.build_apworld --install         # + copy into Archipelago's custom_worlds
    python -m ootrr.tools.build_apworld --ids             # give ids to new items / locations (data/archipelago.json)

The .apworld holds the Archipelago glue (`apworld/ootrr_remake/`: the world, and the Launcher's client), a copy of
the `ootrr` package under `ootrr_remake/ootrr_core/` (its modules, formats, data and the logo mesh; of the tools only
what the client runs; no game files) and, in `ootrr_remake/lib/`, the wheels the client's mod builder needs and
Archipelago does not ship (zstandard, ainb, mmh3, and numpy and astc-encoder-py for the colours: Windows, CPython `PYTHONS`; downloaded by pip, cached in
`output/apworld_wheels`). Before writing, the logic is imported in a fresh interpreter where `zstandard` cannot be
imported, and the id table is checked against every location and item the settings can produce
(`ap_logic.all_names`).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from .. import __version__, ap_logic

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "ootrr"
GLUE = ROOT / "apworld" / "ootrr_remake"
NAME = "ootrr_remake"
CORE = "ootrr_core"
# the client's tools (the others are the app's windows and developer tools)
CLIENT_TOOLS = ("__init__", "mw_longshot", "longshot_support", "events")
ASSETS = ("archipelago/logo_mesh.bin",)
# wheels for the client: Archipelago's own Python (0.6: CPython 3.13) and source installs
PYTHONS = ("3.11", "3.12", "3.13")
WHEELS = {"zstandard": "0.25.0", "ainb": "0.2.17", "mmh3": "5.3.1",
          "numpy": "2.2.6", "astc_encoder_py": "0.1.12", "archspec": "0.2.8"}  # the last three: cosmetic colours
ONLY_FOR = {"numpy": ("3.13",)}  # large: only for the Python of Archipelago's own build (sources: pip install numpy)
WHEEL_CACHE = ROOT / "output" / "apworld_wheels"
DEFAULT_AP_DIR = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Archipelago"
MANIFEST_VERSION = 7  # archipelago.json format (Archipelago 0.6.x)


def manifest() -> dict:
    return {"game": ap_logic.GAME, "version": MANIFEST_VERSION, "compatible_version": MANIFEST_VERSION,
            "world_version": __version__, "authors": ["ItZPomme"]}


def files() -> list[tuple[Path, str]]:
    """(source, path in the .apworld)."""
    out = []
    for path in sorted(GLUE.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            out.append((path, f"{NAME}/{path.relative_to(GLUE).as_posix()}"))
    for path in sorted(PACKAGE.glob("*.py")) + sorted((PACKAGE / "formats").glob("*.py")):
        out.append((path, f"{NAME}/{CORE}/{path.relative_to(PACKAGE).as_posix()}"))
    for module in CLIENT_TOOLS:
        out.append((PACKAGE / "tools" / f"{module}.py", f"{NAME}/{CORE}/tools/{module}.py"))
    data = PACKAGE / "data"
    for path in sorted(data.rglob("*.json")):
        out.append((path, f"{NAME}/{CORE}/data/{path.relative_to(data).as_posix()}"))
    # the Longshot grant mod (scripts, not json): the client installs it into the profile (longshot_profile.install_grant_mod)
    for path in sorted((data / "longshot_mod").rglob("*")):
        if path.is_file() and path.suffix != ".json":
            out.append((path, f"{NAME}/{CORE}/data/{path.relative_to(data).as_posix()}"))
    for asset in ASSETS:
        out.append((PACKAGE / "assets" / asset, f"{NAME}/{CORE}/assets/{asset}"))
    return out


def wheels(cache: Path = WHEEL_CACHE) -> list[Path]:
    """The client's wheels, downloaded once (pip)."""
    cache.mkdir(parents=True, exist_ok=True)
    for name, version in WHEELS.items():
        for python in ONLY_FOR.get(name, PYTHONS):
            tag = f"cp{python.replace('.', '')}"
            have = [p for p in cache.glob(f"{name}-{version}-*.whl")
                    if tag in p.name.split("-")[-3].split(".") or p.name.endswith("-none-any.whl") or "-abi3-" in p.name]
            if have:
                continue
            command = [sys.executable, "-m", "pip", "download", "--quiet", "--no-deps", "--only-binary=:all:",
                       "--platform", "win_amd64", "--python-version", python, "--implementation", "cp",
                       "-d", str(cache), f"{name}=={version}"]
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode:
                raise SystemExit(f"pip could not download {name} {version} for Python {python}:\n{result.stderr}")
    found = sorted(p for name, version in WHEELS.items() for p in cache.glob(f"{name}-{version}-*.whl")
                   if name not in ONLY_FOR or any(f"-cp{v.replace('.', '')}-" in p.name for v in ONLY_FOR[name]))
    return found


def _check_imports() -> None:
    """The copied modules import without the rest of the package and without zstandard."""
    with tempfile.TemporaryDirectory() as tmp:
        for src, arc in files():
            if f"/{CORE}/" in arc:
                target = Path(tmp) / arc.split("/", 1)[1]
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)
        code = ("import sys; sys.modules['zstandard'] = None; sys.path.insert(0, sys.argv[1]);"
                f"from {CORE} import ap_logic, fill, multiworld, ap_play, ap_slot;"
                f"from {CORE}.tools import mw_longshot, longshot_support;"
                f"t = ap_logic.load_table(); a, l = ap_logic.all_names();"
                "missing = [x for x in l if x not in t.location_ids] + [t.name(x) for x in a if t.name(x) not in t.item_ids];"
                "print(len(a), len(l)); sys.exit('ids missing: ' + ', '.join(missing[:10]) if missing else 0)")
        result = subprocess.run([sys.executable, "-I", "-c", code, tmp], capture_output=True, text=True)
        if result.returncode:
            raise SystemExit(f"the logic copy does not import on its own:\n{result.stderr or result.stdout}")


def build(out: Path) -> Path:
    _check_imports()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        # the manifest first: Archipelago reads the first `archipelago.json` of the archive, and ap_logic's id table
        # (ootrr_core/data/archipelago.json) has the same name
        zf.writestr(f"{NAME}/archipelago.json", json.dumps(manifest(), indent=2) + "\n")
        for src, arc in files():
            zf.write(src, arc)
        for wheel in wheels():
            zf.write(wheel, f"{NAME}/lib/{wheel.name}")
    os.replace(tmp, out)
    return out


def update_ids() -> list[str]:
    path = PACKAGE / "data" / ap_logic.TABLE_FILE
    raw = json.loads(path.read_text(encoding="utf-8"))
    added = ap_logic.assign_ids(raw)
    if added:
        path.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return added


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-o", "--out", type=Path, default=ROOT / "output" / f"{NAME}.apworld")
    parser.add_argument("--ids", action="store_true", help="give ids to new item names and locations first")
    parser.add_argument("--template", type=Path, metavar="YAML",
                        help="also write a player's YAML template (every option, default values) to YAML")
    parser.add_argument("--install", nargs="?", const=DEFAULT_AP_DIR, type=Path, metavar="AP_DIR",
                        help=f"copy into AP_DIR/custom_worlds (default {DEFAULT_AP_DIR})")
    args = parser.parse_args(argv)
    if args.ids:
        added = update_ids()
        print(f"{len(added)} new ids" + (f": {', '.join(added[:20])}" if added else ""))
    out = build(args.out)
    print(f"{out} ({out.stat().st_size // 1024} KiB, {ap_logic.GAME} {__version__})")
    if args.template:
        args.template.parent.mkdir(parents=True, exist_ok=True)
        args.template.write_text(ap_logic.yaml_template(), encoding="utf-8", newline="\n")
        print(f"template: {args.template}")
    if args.install:
        target = args.install / "custom_worlds" / out.name
        if not target.parent.is_dir():
            raise SystemExit(f"{target.parent} not found: pass the Archipelago folder to --install")
        shutil.copyfile(out, target)
        print(f"installed: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
