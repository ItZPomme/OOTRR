"""Builds the Archipelago world (`.apworld`) of OoTRR.

    python -m ootrr.tools.build_apworld                   # output/ootrr_remake.apworld
    python -m ootrr.tools.build_apworld --install         # + copy into Archipelago's custom_worlds
    python -m ootrr.tools.build_apworld --ids             # give ids to new items / locations (data/archipelago.json)

The .apworld holds the Archipelago glue (`apworld/ootrr_remake/`) and a copy of the randomizer's logic modules and
data under `ootrr_remake/ootrr_core/` (only the modules the logic needs: no zstandard, no game files). Before
writing, the copy is imported in a fresh interpreter where `zstandard` cannot be imported, and the id table is
checked against every location and item the settings can produce (`ap_logic.all_names`).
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
# the logic modules (and what they import); checked by `_check_imports`
CORE_MODULES = ("__init__", "ap_logic", "world", "rules", "search", "fill", "settings", "entrances", "keys",
                "precompleted", "starting", "plando", "multiworld", "patch", "mw_navi")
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
    for module in CORE_MODULES:
        out.append((PACKAGE / f"{module}.py", f"{NAME}/{CORE}/{module}.py"))
    data = PACKAGE / "data"
    for path in sorted(data.rglob("*.json")):
        out.append((path, f"{NAME}/{CORE}/data/{path.relative_to(data).as_posix()}"))
    return out


def _check_imports() -> None:
    """The copied modules import without the rest of the package and without zstandard."""
    with tempfile.TemporaryDirectory() as tmp:
        for src, arc in files():
            if f"/{CORE}/" in arc:
                target = Path(tmp) / arc.split("/", 1)[1]
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, target)
        code = ("import sys; sys.modules['zstandard'] = None; sys.path.insert(0, sys.argv[1]);"
                f"from {CORE} import ap_logic, fill, multiworld;"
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
        for src, arc in files():
            zf.write(src, arc)
        zf.writestr(f"{NAME}/archipelago.json", json.dumps(manifest(), indent=2) + "\n")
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
    parser.add_argument("--install", nargs="?", const=DEFAULT_AP_DIR, type=Path, metavar="AP_DIR",
                        help=f"copy into AP_DIR/custom_worlds (default {DEFAULT_AP_DIR})")
    args = parser.parse_args(argv)
    if args.ids:
        added = update_ids()
        print(f"{len(added)} new ids" + (f": {', '.join(added[:20])}" if added else ""))
    out = build(args.out)
    print(f"{out} ({out.stat().st_size // 1024} KiB, {ap_logic.GAME} {__version__})")
    if args.install:
        target = args.install / "custom_worlds" / out.name
        if not target.parent.is_dir():
            raise SystemExit(f"{target.parent} not found: pass the Archipelago folder to --install")
        shutil.copyfile(out, target)
        print(f"installed: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
