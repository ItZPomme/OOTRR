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
| BFRES v10 | `Model/<project>.<fmdb>.bfres.zs` | `nx_res.py`, `ap_model.py` | relocation table, string pool, dictionaries; see below |
| BNTX | `Tex/<name>.bntx.zs` (one texture each) | `nx_res.py`, `bntx.py` | layout and solid-colour fill; see below |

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

## BFRES (models) and BNTX (textures) **[files]** (2026-12-07)

What `ootrr/formats/nx_res.py`, `bntx.py` and `ap_model.py` rely on (checked on the game's files; the edited model
is validated in game, 2026-12-07):
- Both share the Switch header (relocation table offset u32 @0x18, file size @0x1C, first block u16 @0x16) and the
  relocation table `_RLT`: sections (u64, offset u32, size u32, first entry u32, entry count u32), entries (offset
  u32, struct count u16, pointers per struct u8, gap u8 in 8-byte units). Every pointer is an absolute u64 file
  offset listed there, so a region can grow: pointers after it, later sections and entries, the `_STR` block size
  (it spans to the relocation table) and the header move (`NxRes.insert`).
- Strings: `_STR` block, u32 count @+0x10, then u16 length, characters, NUL, aligned on 2 (the first is empty).
  Name dictionaries (magic 0 in BFRES, `_DIC` in BNTX): u32 count, then root + one 16-byte node per key (u32
  reference bit, u16 left, u16 right, u64 key): a Patricia tree on the key's bits, bytes counted from the end of
  the string (`build_dict`, identical to every dictionary of the files tried). A same-length rename rewrites the
  string and rebuilds the dictionaries that hold it.
- BFRES v10 (version bytes `00 04 0a 00`): model array @0x28, model dict @0x30, GPU memory pool info pointer @0xB0
  (u32 flags, u32 size, u64 offset of the buffer region: index buffers then vertex buffers; offsets in the meshes and
  vertex buffers are relative to it). FMDL: name @0x08, skeleton @0x18, vertex buffers @0x20, shapes @0x28,
  materials @0x38, u16 counts @0x68. FVTX: attributes @0x08 (16 bytes each: name, u16 format, u16 offset, u16
  buffer), buffer sizes @0x30, strides @0x38, region offset u32 @0x48, attribute / buffer count u8 @0x4C / 0x4D,
  vertex count u32 @0x50. FSHP (0x60): meshes @0x18 (one per LOD, 0x38 each: sub-meshes, index buffer size
  pointer @0x18, region offset u32 @0x20, primitive 3 = triangles, index format 1 = u16, count, first vertex, u16
  sub-mesh count), bounding boxes @0x38 (centre + extent, sub-meshes + 1 per LOD), bounding sphere @0x40, u8 mesh
  count @0x5B. FMAT: textures (names) @0x20, u8 texture count @0xA3. Item models' vertices: `_p0` half x4,
  `_n0` / `_t0` 10-10-10-2 SNORM, `_u0` UNORM16 x2, `_i0` u8 x4, stride 24; textures are separate files named by
  the material (`Mt_<item>_Alb` / `_Nrm` / `_Rgh` / `_AO`).
- Link's models (`Player_Adult` / `Player_Child`, read by `ootrr/preview3d.py`): `_p0` float x3, `_u0` UNORM16 /
  SNORM16 / half x2 (format 0x1201 / 0x1202 / 0x1205). FSHP: vertex buffer @0x10, bone list u16 @0x20, u16 index
  @0x50, material u16 @0x52, vertex buffer index u16 @0x56, u16 bone count @0x58, u8 skin count @0x5A. Shapes with a
  skin count above 1 are stored in model space (bind pose), rigid ones (skin count 1: the eyes, the child's headband)
  in their bone's space; their `_i0` (u8) picks a bone of the shape's list. FSKL @FMDL+0x18: bones @0x10 (0x58 each:
  name, u16 parent @0x22, s16 smooth / rigid matrix @0x24 / 0x26, u32 flags @0x2C with bit 12 = Euler XYZ, scale
  @0x30, rotation @0x3C (4 floats), translation @0x4C), u16 bone / smooth / rigid counts @0x38. The iris texture
  is drawn shrunk inside the eye's white by the shader. Hair and the child's face are BC7 (format 0x20).
- BNTX texture info `BRTI`: mip count u16 @0x16, format u32 @0x1C (kind << 8 | 1 UNORM / 2 SNORM / 6 SRGB: 0x34 ASTC
  8x8 albedo, 0x2F ASTC 5x5 normal, 0x1D BC4 roughness / AO), width / height @0x24 / 0x28, block height log2 in GOBs
  @0x34 (0 for the item textures), name @0x60, mip offsets @0x70. Block linear (GOBs), each mip on its own. Inside a GOB the
  sectors are in the order of desktop NVIDIA GPUs (byte address bits 4..8 = y0, y1, x4, y2, x5), **not** the first
  Switch's: with the other order, decoded textures look jagged (2026-12-14). A solid colour is one ASTC void-extent
  block.

## Effects (`BFFH`, `ootrr/formats/vfx.py`) **[files]** (2026-12-14)
`PtclBin` of an effect file. Only what colours need is known: u64 @0x1018 = string pool; effect set records near
the start (u64 name, u64 emitters, u64 count | 8 << 32), a set's data runs to the next set's. Fields are
`8-byte id, u32, u32 type, value`: type `0x0C0D` = 3 floats + 0 inline; types `0x10851` / `0x6851` / `0xA851` =
8 bytes, u64 offset of the keys, u32 count, u32 16, the keys' bounds (highest then lowest r, g, b, 8 zero bytes),
then the keys (`r, g, b, time`, linear, often above 1). `vfx` keeps the bounds in step with the keys. Curves are told
apart from colours only by saturation: a set's grey keys are left alone. The last set is followed by the shaders
(`BNSH`), inside the same data. **[game]** (2026-12-14): the data's colours only drive the lights; the particle
colours are **compiled into those shaders** (NVIDIA code, 16-byte instructions, 32-bit float constant at +4): keys,
differences, slopes and intercepts of each gradient segment, in MOV (0x802) / FFMA (0x423, constant added, third
operand at byte 8 multiplied) instructions; FSETP (0x80B) compares the time. `vfx.patch_shaders` finds a shader by
the gradient's rare values and rescales each matching constant (slope or value told by whether an FFMA multiplies
its register): the spin attack's swirl turned red in game. Shaders are shared by effects with the same gradient.
The interface layouts use the same container.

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
