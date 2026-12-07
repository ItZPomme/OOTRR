# File formats

All readers/writers are in `ootrr/formats/` and rewrite the original files **byte for byte** when nothing changes
(verified for BYML, RESTBL, BFEVFL RELT, MSBT).

| Format | Files | Module | Notes |
|---|---|---|---|
| Zstandard + dictionaries | `*.zs` | `zs.py` | dictionaries in `Pack/ZsDic.pack.zs` (zs, bcett.byml, pack, bkprb) |
| SARC | `Pack/**/*.pack.zs`, `Mals/*.sarc.zs` | `sarc.py` | the writer keeps each file's alignment |
| BYML v7 | maps `Banc/**`, `GameData`, `RSDB`, parameters `*.bgyml` | `byml.py` | U32/I64/U64/F64 types preserved; identical subtrees deduplicated |
| RESTBL | `System/Resource/ResourceSizeTable*.rsizetable.zs` | `restbl.py` | size reserved per file; map = decompressed size + 292 |
| GameData | `GameData/GameDataList*.byml.zs` | `gamedata.py` | 32-bit MurmurHash3 of the name; `#hash` for an unknown name; expressions |
| BFEVFL | `Event/EventFlow/*.bfevfl.zs` | `evfl.py` | see below |
| MSBT | in `Mals/<language>.*.sarc.zs` | `msbt.py` | UTF-8; LBL1 (hash ×0x492) + TXT2 |
| AINB | `Logic/*.logic.module.ainb` | `modbuild._write_logic` | uncompressed; only same-length string replacement is supported |

## BFEVFL (event scripts)

- Header: `0x18` offset of the RELT table, `0x1C` size; absolute 64-bit pointers.
- RELT: list of every pointer location (one section covering the file). Any change that adds data rebuilds RELT
  (`evfl.build_relt`).
- Flowchart ("EVFL"): `+0x10` counts (actors, actions, queries, events, entry points), `+0x28` actors, `+0x30`
  events, `+0x38` entry point dictionary, `+0x40` entry points.
- Actor 0x38: name, secondary name, argument, actions (array of string pointers), queries, parameters; `+0x30`
  action count, `+0x32` query count.
- Event 0x30: name, `+8` type (0 action, 1 query, 2 fork, 3 join, 4 sub-flow), `+0x0A` next (or case count),
  `+0x0C` actor, `+0x0E` action/query, `+0x10` parameters, `+0x18` cases (query) or sub-flow script, `+0x20`
  sub-flow entry point.
- A query case: 8 bytes (`u32` value, `u16` event). 0 = yes.
- Entry point 0x20: `+0x1C` first event.
- Parameters: container (type 1) + "DIC" dictionary + values; strings often stored right after their value.
- To add steps without shifting the file, the actor and event arrays are **copied to the end of the file** with the
  new elements (existing indices do not change).

Tool: `python -m ootrr.tools.events --romfs ROMFS <script> [--entry E | --find TEXT]`.

## Maps (Banc)

`Banc/<Area>/<Area>_{Child,Adult}_{Dynamic,Static}.bcett.byml.zs`: `Actors` (Gyaml, Hash, SRTHash, Translate,
Rotate, Dynamic, Presence, Links, Phive), `AiGroups` (logic modules and their actors), `FarDeleteGroups`,
`SimultaneousGroups`, `Rails`. A given chest has the same hash in the child and adult maps.

## Static compound collision (`Phive/StaticCompoundBody/<area>/<map>_X?_Z?.*.bphsc.zs`)

The collision of many map actors is baked per map cell: deleting or changing the actor in the Banc does not change it.
Decoded only as far as removing an actor's shapes (`ootrr/formats/bphsc.py`):

- u32 at `0x10` / `0x14`: start / end of the actor link table;
- link, 32 bytes: u32 first and last instance index (`0xFFFFFFFF`: none), u64 actor hash, u32 SRTHash, 12 zero bytes;
- instance (in the first Havok tagfile), 64 bytes: rotation quaternion, translation (3 floats, world) + u32 flags,
  scale (3 floats) + u32 `0xFFFF0000 | index`, u32 shape offset + 12 zero bytes.

A shape is removed by moving its translation far down: same file size, and the search tree is left as it is.

## Longshot 4 install (`ootrr/longshot_profile.py`)

Longshot 4.0 (2026-12) no longer extracts the game: everything is under `%LOCALAPPDATA%\Longshot\data`.

- `profiles/<name>/profile.json`: `"game"` (the .nup), `"version"` (id of `versions/<id>`), `"mods"` (ordered list of
  `{"id": "local/<folder>", "path": "mods/<folder>", "on": bool}`; a lower entry wins a file). Once
  `"mods_recorded"` is set, a folder copied into `mods/` later **starts off** until the list switches it on.
  `trust.json`: hashes of mods with code the player accepted. Saves in `saves/`.
- `versions/<id>/Longshot.exe`: the builder; `Longshot.exe play --profile <dir>` starts the game
  (`builds/default/longshot-game.exe`, sandboxed, the .nup handle passed by the builder).
- `versions/<id>/builds/default/data/longshot_romfs.idx` ("LSRI" v1): where each RomFS file lies in the .nup
  (reader: Longshot's `host/romfs_index.c`). Header: magic, u32 version, u32 count, u32, u64 .nup size, 32-byte
  hash of the .nup's TOC (= .nup header 0x18-0x38), u32 path length, u32 names length, the .nup path padded to 8;
  32-byte entries (u64 offset, u64 file size, u64 stored size, u32 name offset, u16 name length, u8 zstd, u8 0);
  the names, concatenated, right after the entries. A file with zstd = 1 is stored in the .nup as a plain zstd
  frame of its bytes (seen in another player's .nup, 2026-12-06; none in ours).

`--romfs <profile>` copies the files the builder reads (about 190 MB of 26 GB: no Tex, Model, Sound, TerrainArc...,
except the pot tint's) to `%LOCALAPPDATA%\OoTRR\romfs-cache\<hash>` once; checked identical to the extracted
update RomFS (v4.0.0, 2026-12-06: same 15,768 files, same mod built for a seed).
