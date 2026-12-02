"""Experiment: tint every pot's albedo texture yellow in place (all pots of a type, shuffled or not).

    python -m ootrr.tools.pottint --romfs ROMFS --mods-dir LONGSHOT/mods [--mod-name OoTRR-essai]
    python -m ootrr.tools.pottint --romfs ROMFS --install            # Eden / Yuzu fork

The real feature (setting `unchecked_tint`) only tints the shuffled pots: see `ootrr/pot_tint.py`.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from ..formats.zs import ZsCodec
from ..modbuild import emulator_root, install
from ..pot_tint import albedo_name, tint_bntx

POT_TEXTURES = [albedo_name(f"Obj_Pot_A_{n:02d}") for n in range(1, 9)]


def write_textures(romfs: Path, out_romfs: Path) -> list[str]:
    codec = ZsCodec(romfs)
    written = []
    for name in POT_TEXTURES:
        src = romfs / "Tex" / f"{name}.bntx.zs"
        dst = out_romfs / "Tex" / src.name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(codec.compress(src.name, tint_bntx(codec.decompress(src))))
        written.append(f"Tex/{src.name}")
    return written


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--romfs", required=True)
    p.add_argument("--install", action="store_true")
    p.add_argument("--mods-dir", help="Longshot's mods folder: writes <mods-dir>/<mod-name>/romfs there")
    p.add_argument("--mod-name", default="OoTRR-essai")
    args = p.parse_args(argv)
    if args.mods_dir:
        done = write_textures(Path(args.romfs), Path(args.mods_dir) / args.mod_name / "romfs")
        print(f"{len(done)} textures written in {Path(args.mods_dir) / args.mod_name}")
        return 0
    out = Path(tempfile.mkdtemp(prefix="pottint_"))
    done = write_textures(Path(args.romfs), out / "romfs")
    print(f"{len(done)} textures: {', '.join(done)}")
    if args.install:
        print(f"Installed in {install(out, emulator_root(), args.mod_name)}")
    else:
        print(f"Built in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
