# Grotto inventory

Every grotto hole found in the outdoor maps (game files, update 131072, 2026-12-26).

**The inventory is verified in the files only.** In game, only the swaps described in
[GAME_KNOWLEDGE](GAME_KNOWLEDGE.md) "Grottos" were tried.

## How it was built

- A hole is an actor requesting `HidingHole_Entry_01`. Its anchors give the mouth and the room below.
- "Room content" is what sits under the mouth, at the height of the room, closest to that hole. It is a position
  filter, not something the game declares: an object can be missed or belong to a neighbouring interior.
- "Cover" is what sits on the mouth. The way to open it follows the actor's parent (cover) or name, and was
  cross-checked with the rules of the checks already in `ootrr/data`.
- Names in *italics* are locations the randomizer already shuffles (names from `ootrr/data`).

## Covers

| Cover actor | How it opens |
|---|---|
| `Land_Kokiri_HidingHoleCover_A_01`, `Land_Gerudo_HidingHoleCover_A_02` (`DisappearSrom` parent) | Song of Storms |
| `Land_HrlField_…`, `Land_Kakariko_…`, `Land_SacredForest_…`, `Land_Zora_…` covers (`BrokenBomb` parent) | Bomb |
| `Obj_BrokenRock_A_01` / `_02` (boulder) | Bomb or hammer |
| `Obj_LiftRock_B_01` | Silver rock: strength |
| `Obj_Tombstone_*` | Pull the grave |
| none | Already open |

## The holes

Child maps. Holes are numbered by their mouth's z (largest first); that number is the one
`--test-grotto <map>:N` takes.

| Map | Hole | Mouth x, y, z | Cover | Room content |
|---|---|---|---|---|
| Death Mountain Crater | 1 | -17, 125, 53 | boulder + small rocks | gossip stone, fairies, rocks *DMC Rock 1, 2, 4, 14, 15*, chest *DMC Scrub Seed Chest* |
| Death Mountain Crater | 2 | -51, 117, 0 | boulder | 2 Dinolfos, chest *DMC Grotto Chest* |
| Death Mountain Trail | 1 | -13, 140, -7 | boulder | cow, gossip stone, fairies, grass *DMT Grass 1* |
| Death Mountain Trail | 2 | -2, 120, -26 | Storms | 5 baby Dodongos, bomb flowers, rupees |
| Desert Colossus | 1 | -116, 94, -27 | silver rock | Beamos, Skulltulas, chest *Colossus Grotto Chest* |
| Gerudo Valley | 1 | 11, 91, 36 | silver rock | 3 Octoroks |
| Gerudo Valley | 2 | -45, 101, -29 | Storms | chests *GV Grotto Chest*, *GV Grotto Lens Chest*, pots *GV Pot 1-4* |
| Goron City | 1 | -42, 113, 29 | none (a Hookshot target is nearby) | chests *GC Chest 1, 2* |
| Graveyard | 1 | 21, 103, 23 | grave | chest *Graveyard Heart Piece Grave Chest* |
| Graveyard | 2 | 21, 103, 11 | grave | ReDead, chest *Graveyard Shield Grave Chest* |
| Graveyard | 3 | 4, 102, 6 | grave | nothing found |
| Hyrule Castle | 1 | 36, 117, -106 | Storms | fairies, gossip stone, pots *HC Pot 2, 3*, *HC GS 2*, cracked walls |
| Hyrule Field | 1 | -205, 138, 455 | tombstone | 4 torches, chest *LH Grotto Chest 1* |
| Hyrule Field | 2 | 40, 145, 342 | bomb | Skullwalltula, note, fairies, gossip stone |
| Hyrule Field | 3 | -156, 144, 338 | bomb | Skulltula, *HF GS 6* |
| Hyrule Field | 4 | -36, 151, 291 | bomb | 3 business scrubs, pots *HF Pot 1, 4, 5, 6* |
| Hyrule Field | 5 | 180, 157, 190 | bomb | fairies, gossip stone, rupees |
| Hyrule Field | 6 | -13, 150, 169 | bomb | nothing found |
| Hyrule Field | 7 | -258, 141, 138 | boulder | cow, Skulltula, webs, fairies, gossip stone, *HF Grass 4, 6*, pots *HF Pot 3, 7* |
| Hyrule Field | 8 | 163, 156, 27 | Storms | 2 ReDeads, chest *HF Grotto Chest 2* |
| Hyrule Field | 9 | 40, 148, 27 | bomb | business scrub *HF Deku Scrub Heart Piece* |
| Hyrule Field | 10 | -98, 147, 17 | Storms | water, fish, blue Tektite |
| Kakariko Village | 1 | -20, 102, 66 | bomb | fairies, gossip stone, water, butterfly, beehives *Kak Beehive 1-4, 9-11* |
| Kakariko Village | 2 | -27, 101, 12 | none | fairies, gossip stone, chest *Kak Grotto Chest* |
| Kokiri Forest | 1 | -52, 122, -63 | Storms | 3 Deku Scrub Brothers, chest *KF Deku Scrub Brothers Chest* |
| Lost Woods | 1 | 28, 100, -28 | boulder | grass *LW Grass 1-9* |
| Lost Woods | 2 | 4, 99, -48 | none | Forest Stage (scrubs), sign |
| Lost Woods | 3 | 20, 100, -76 | boulder | business scrubs, *LW Deku Scrub Nut Upgrade* |
| Sacred Forest Meadow | 1 | -2, 100, 51 | Storms | 2 Wolfos, fairy fountain, chest *SFM Grotto Chest* |
| Sacred Forest Meadow | 2 | -4, 100, 2 | none | nothing found |
| Sacred Forest Meadow | 3 | 1, 114, -85 | bomb | fairies, gossip stone, time blocks, chest *SFM Scrub Seed Chest* |
| Zora's Domain | 1 | 17, 100, -18 | bomb | blue rupees |
| Zora River | 1 | -16, 115, 15 | none | cucco, fairies, gossip stone, grass *ZR Grass 3*, chest *ZR Scrub Seed Chest* |
| Zora River | 2 | 5, 114, -16 | boulder + small rocks | water, climbable wall |
| Zora River | 3 | -78, 99, -17 | Storms + small rocks | butterflies, fairies, gossip stone, pots *ZR Pot 1-4* |

35 holes in the child maps.

## Adult maps

- Same content as the child map (by this filter): Death Mountain Crater, Death Mountain Trail, Desert Colossus,
  Gerudo Valley, Goron City, Lost Woods, Sacred Forest Meadow, Zora's Domain.
- **Gerudo Fortress** (adult only), 1 hole at 33, 113, -68, test 1: crates and a pot on top; flying pots,
  Skulltula, chest *GF Rupee Chest*, pot *GF Pot 9*.
- **Graveyard** has a 4th grave at -4, 103, -11 (nothing found inside).
- **Hyrule Field** has 9 holes: the child's hole 4 (business scrubs, pots) is absent, so the numbers after 3 shift
  down by one. Hole 2 also holds *HF GS 10* and *HF Crate 7*.
- **Kakariko Village, Kokiri Forest, Zora River**: same holes and checks, small differences in scenery actors.

## Differences between holes

| Holes | Difference |
|---|---|
| Hyrule Castle 1, Kakariko 2 | their exit runs `HidingHole_Exit_02`: the same steps as `_01` |
| Hyrule Field 8 and 10, Zora's Domain 1, Sacred Forest Meadow 1 | the entry links no bean leaf, only the exit does: entry and exit are paired by distance |
| Hyrule Castle | one map, without an age suffix |

In all 35 child holes the arrival anchor is on the leaf and at the same height above it, so the prototype places its
arrival point the same way everywhere (in game: Kokiri Forest, Lost Woods and Kakariko 2 only).

## The setting `shuffle_grottos`

**In game** (2026-12-26, seed 1234, started as a child): the player tried 15 to 20 shuffled holes and they seemed
fine. Which holes and which ages were not noted.

Off by default. A hole may lead to the room of another one, after a loading screen; going back out returns to the hole
used. Data in `ootrr/data/grottos.json`, code in `ootrr/grottos.py`.

- Holes seen at both ages (33) are shuffled together, the two child-only ones (Hyrule Castle, Hyrule Field 4) and the
  two adult-only ones (Gerudo Fortress, Graveyard 4) among themselves. Child and adult maps share one draw.
- Logic, **with or without the setting**: every room is a region `Grotto: <name>` (the names of
  `ootrr/data/grottos.json`), reached through the mouth leading to it with what opens that mouth. Its checks are in the
  usual data files, with `"region": "Grotto: …"` and only what the room itself asks for. The setting swaps which room
  is behind which mouth; a draw leaving a check out of reach is drawn again.
- `tools.breakables` and the pot data know nothing of these regions: regenerating a file puts its grotto checks back
  in the area's region.
- The mouth rules are stricter than some of the data's own (a few holes may well open with less). They were worked out
  from the covers, not checked in game one by one.
- Multiworld and Archipelago: each world has its own draw, carried in the multiworld file and the player data.
  Not tried with a server or in game.
- No `--test-*` option is needed: `--set shuffle_grottos=true`; the spoiler lists which room is behind which hole.
