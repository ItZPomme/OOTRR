"""A player's Archipelago output (`.apootrr`, written by the APWorld's `generate_output`) as OoTRR multiworld player
data (`multiworld.SlotData`): the player's mod is then built as a multiworld player's (`multiworld.slot_patch`,
`tools.mw_mod`), and the bridge watches the same saved Ints (`multiworld.remote_watch`).

    python -m ootrr.tools.mw_mod AP_<seed>_P1_Pomme.apootrr --romfs ROMFS --mod-out "<Longshot>/mods"

Mapping (docs/ARCHIPELAGO.md):
- players: Archipelago's slots 1..N are the multiworld's indices 0..N-1 (`names`);
- own items: by actor, as in a solo seed; another OoTRR player's item: by actor too (its model and the game's
  name for it); another game's item: by its Archipelago name, cleaned of the characters the mod's own formats use
  (`clean_name`), shown with the Archipelago logo (`ModBuilder._look`, `ap_model`);
- `incoming`: the items of this player found in other worlds, for Navi's balloons, as `mw_navi.incoming` gives them;
- `hints`: the player's hints (`ootrr.hints`), computed by the APWorld over every world (None: no hints, or an older
  .apworld).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import ap_logic
from .multiworld import SlotData

FORMAT = 1  # .apootrr format (the APWorld's OUTPUT_FORMAT)
SUFFIX = ".apootrr"
# characters an item name may not hold in the mod: "%" and "@" split the pickup specs (patch.remote_pickup), path
# separators and the ones Windows refuses in a file name (the builder looks for an actor pack of that name), controls
_UNSAFE = re.compile(r'[%@/\\:*?"<>|\x00-\x1f\x7f]')


def clean_name(name: str) -> str:
    return re.sub(r"\s+", " ", _UNSAFE.sub(" ", name)).strip() or "Item"


@dataclass
class ApSlot:
    """`data` for the mod builder and the bridge, plus what only Archipelago has."""
    data: SlotData
    seed_name: str
    slot: int  # Archipelago slot number (from 1)
    version: str  # OoTRR version that generated it
    foreign: dict[str, dict[str, Any]] = field(default_factory=dict)  # location -> another game's item (raw)
    raw: dict[str, Any] = field(default_factory=dict)  # the file's content


def from_json(raw: dict[str, Any]) -> ApSlot:
    if raw.get("game") != ap_logic.GAME:
        raise ValueError(f"not an {ap_logic.GAME} Archipelago file")
    if raw.get("format") != FORMAT:
        raise ValueError(f"Archipelago file format {raw.get('format')}, this OoTRR reads format {FORMAT}: "
                         "update OoTRR or the .apworld")
    slot = int(raw["slot"])
    players = {int(k): str(v) for k, v in raw["players"].items()}
    names = [players.get(i, f"Player {i}") for i in range(1, max(players) + 1)]
    own = slot - 1
    placements: dict[str, tuple[int, str]] = {loc: (own, actor) for loc, actor in raw["fixed"].items()}
    foreign: dict[str, dict[str, Any]] = {}
    for loc, value in raw["placements"].items():
        if "player" not in value:
            placements[loc] = (own, str(value["item"]))
            continue
        owner = int(value["slot"]) - 1
        if value.get("actor"):
            placements[loc] = (owner, str(value["actor"]))
        else:
            placements[loc] = (owner, clean_name(str(value["item"])))
            foreign[loc] = dict(value)
    incoming = [(int(sender) - 1, str(item)) for sender, item in raw.get("incoming", ())]
    data = SlotData(str(raw["seed_name"]), own, names, dict(raw["settings"]), int(raw["seed"]), 1, placements,
                    incoming, raw.get("hints"), dict(raw.get("entrances") or {}), dict(raw.get("bosses") or {}),
                    dict(raw.get("grottos") or {}))
    return ApSlot(data, str(raw["seed_name"]), slot, str(raw.get("ootrr_version", "")), foreign, raw)


def load(path: str | Path) -> ApSlot:
    with Path(path).open(encoding="utf-8") as fh:
        return from_json(json.load(fh))


def is_ap_file(path: str | Path) -> bool:
    return str(path).lower().endswith(SUFFIX)
