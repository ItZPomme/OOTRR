"""Drop budget per map: writes ootrr/data/drop_budget.json, the breakables left out of the shuffle so that no map
registers more different drop actors than the game handles (docs/GAME_KNOWLEDGE.md, "Drop limit per map").

    python -m ootrr.tools.drop_budget --romfs ROMFS [--write]

A map is a Banc file pair (`X_Static` + `X_Dynamic`). Its count, worst case (every breakable and every Gold
Skulltula shuffled, each with a pickup of its own): the different drops (`Drop__DropActor` / a `Drop__DropTable`
other than "None") of the actors that are not shuffled locations, plus one per breakable and Skulltula location of
the map. Over the budget, breakables are left out (grass first, then rocks, crates, pots; by name,
last first) until the map fits."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

from ..formats.byml import read_byml
from ..formats.zs import ZsCodec

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "drop_budget.json"
# measured in game (Longshot v4.0.0, 2026-12-07, Market guard house Skulltula, nothing broken): it dropped with 32
# and 40 different drops in Market_Child, not with 45 or 50
BUDGET = 40
KIND_ORDER = ("grass", "rock", "crate", "pot")
KIND_FILES = {"grass": "grass.json", "rock": "rocks.json", "crate": "crates.json", "pot": "pots.json"}


def map_key(path: Path, banc: Path) -> str:
    rel = path.relative_to(banc).as_posix().split(".")[0]
    for suffix in ("_Static", "_Dynamic"):
        rel = rel.removesuffix(suffix)
    return rel


def holds_drop(actor: dict) -> bool:
    dyn = actor.get("Dynamic") or {}
    return bool(dyn.get("Drop__DropActor")) or dyn.get("Drop__DropTable") not in (None, "None", "")


def compute(romfs: Path) -> dict:
    codec = ZsCodec(romfs)
    located: dict[int, tuple[str, str]] = {}  # hash -> (kind, location)
    for kind, name in KIND_FILES.items():
        for loc, body in json.loads((DATA / name).read_text(encoding="utf-8"))["locations"].items():
            if not loc.startswith("_"):
                for h in body["hashes"]:
                    located[int(h)] = (kind, loc)
    for loc, body in json.loads((DATA / "world" / "skulltulas.json").read_text(encoding="utf-8"))["locations"].items():
        if not loc.startswith("_") and body.get("skulltula"):
            for h in body["hashes"]:
                located[int(h)] = ("skulltula", loc)
    fixed: dict[str, set] = defaultdict(set)
    spots: dict[str, set] = defaultdict(set)
    banc = romfs / "Banc"
    for path in sorted(banc.rglob("*.bcett.byml.zs")):
        try:
            actors = read_byml(codec.decompress(path)).get("Actors", [])
        except Exception:
            continue
        key = map_key(path, banc)
        for actor in actors:
            h = actor.get("Hash")
            if h in located:
                spots[key].add(located[h])
            elif holds_drop(actor):
                dyn = actor["Dynamic"]
                fixed[key].add(dyn.get("Drop__DropActor") or dyn["Drop__DropTable"])
    maps, excluded = {}, {}
    for key in sorted(set(fixed) | set(spots)):
        total = len(fixed[key]) + len(spots[key])
        if total <= BUDGET:
            continue
        breakables = sorted((s for s in spots[key] if s[0] != "skulltula"),
                            key=lambda s: (KIND_ORDER.index(s[0]), s[1]))
        cut = [loc for _, loc in breakables[:total - BUDGET]]
        maps[key] = {"fixed": len(fixed[key]), "locations": len(spots[key]), "excluded": len(cut)}
        for loc in cut:
            excluded[loc] = key
    return {"_doc": __doc__.split("\n\n")[0].strip() + " Written by python -m ootrr.tools.drop_budget.",
            "budget": BUDGET, "maps": maps, "excluded": dict(sorted(excluded.items()))}


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m ootrr.tools.drop_budget", description=__doc__.splitlines()[0])
    ap.add_argument("--romfs", required=True)
    ap.add_argument("--write", action="store_true", help=f"write {OUT.relative_to(DATA.parent.parent)}")
    args = ap.parse_args()
    from ..longshot_profile import resolve_romfs
    result = compute(Path(resolve_romfs(args.romfs)))
    for key, m in result["maps"].items():
        print(f"{key}: {m['fixed']} fixed + {m['locations']} locations -> {m['excluded']} left out")
    print(f"{len(result['excluded'])} breakables left out (budget {BUDGET})")
    if args.write:
        OUT.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"written: {OUT}")


if __name__ == "__main__":
    main()
