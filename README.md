# OoT Remake Randomizer

Randomizer for the *Ocarina of Time* remake (Switch 2), built on the principles of OoT Randomizer: region graph,
child / adult logic, "assumed fill" placement that guarantees beatable seeds, spoiler log by spheres. It produces a
**LayeredFS mod** (modified files only): the original game files are never touched and are not in this repository.

**To play** (installation, menu settings, spoiler, troubleshooting): [`docs/GUIDE.md`](docs/GUIDE.md).
**On Archipelago** (install the `.apworld`, create a room, play with the client): [`docs/GUIDE.md`, section 6b](docs/GUIDE.md#6b-archipelago-preview).

Contributors and AI agents: start with [`AGENTS.md`](AGENTS.md), then
[`docs/GAME_KNOWLEDGE.md`](docs/GAME_KNOWLEDGE.md), [`docs/FORMATS.md`](docs/FORMATS.md),
[`docs/ROADMAP.md`](docs/ROADMAP.md) and [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Status

- All chests are shuffled (114, or 134 with maps and compasses), except minigame chests and the Boss Rush chests.
  The 37 small key chests and 6 boss key chests join them with `small_keys` / `boss_keys` (PC-built mod only,
  **not validated in game yet**).
- Freestanding Pieces of Heart, boss Heart Containers, stones and medallions can be shuffled.
- Open forest, open Door of Time, free time travel, bridge conditions, starting items, many skipped cutscenes.
- In progress: Deku Scrub salesmen, Skulltulas, shops (mechanisms validated, logic to write), in-game setting
  questions.

## Usage

Python 3.10+, then once: `python -m pip install -r requirements.txt` (installs `zstandard`).
You need the RomFS extracted from **your own copy** of the game (the update's one: `updates\<version>\romfs`).

```bash
python -m ootrr --seed 1234 --romfs "PATH\TO\updates\<version>\romfs" --install
```

- `--install` copies the mod into `<emulator>\load\0400486024DEC000\OoTRR` (emulator closed). Detected folder:
  `%APPDATA%\fritchii` (recent Fritchii), otherwise `%APPDATA%\eden`; override with the `OOTRR_EMU_DIR` variable.
- `output\OoTRR_<seed>_<hash>_spoiler.txt`: required items, playthrough by spheres, content of each location.
- `output\OoTRR_<seed>_<hash>_patch.json`: everything the mod applies.
- Without `--romfs`, only the seed is generated (spoiler + patch).
- Settings: `--set name=value` (repeatable) or `--settings file.json` (see `settings.example.json`).

### Desktop app and races

`python -m ootrr.tools.longshot_app` (or `OoTRR-App.exe`, built by `python -m ootrr.tools.build_longshot_app`)
installs a seed for Longshot or Eden, with one tab of settings per category and a **Starting Items** tab. The eye
button hides the seed like a password. The app, the plandomizer, the multiworld and Archipelago always use
`skip_cutscenes = safe` and `key_locations = ground`. **Copy Settings** / **Copy with Seed** put a short,
versioned settings string on the clipboard (`R2-<settings><check>[-<seed>[-H<seed hash>]]`, `ootrr/race.py`; format 2 since the key settings), **Paste Settings**
applies one: the same string with the same seed and OoTRR version builds exactly the same seed. After an install the
app draws the seed's 5 **hash symbols** (32 items of the game, drawn by the app, no game file); the spoiler log and
the command line name them (`Hash symbols: ...`) so racers can compare. Once the host has installed the seed, their
**Copy with Seed** also carries the seed hash, and a racer's app then says after the install whether they got the
same seed. See [`docs/GUIDE.md`](docs/GUIDE.md).

On Linux, build a distributable AppImage with `python -m ootrr.tools.build_appimage`. Install the packages in
`requirements.txt`, PyInstaller, your distribution's Tkinter package, and `appimagetool` first. The app supports
Longshot's native `longshot` executable and the AppImage does not bundle game files.
Published GitHub releases automatically receive the Linux AppImage, standalone Linux apps, and Windows executables
from the release's tagged source.

## Settings

`python -m ootrr --list-settings` gives the up-to-date list.

| Setting | Values | Effect |
|---|---|---|
| `open_forest` | `closed`, `closed_deku`, `open` | Blocking Kokiri removed, invisible walls disabled |
| `open_door_of_time` | yes / no | Door open; letter and lullaby at the start; the Ocarina of Time stays in the moat (visible with the 3 stones) and gives the Song of Time |
| `skip_child_zelda` | yes / no | Zelda's letter and lullaby at the start, castle quest done (day / night cycle) |
| `starting_age` | `child`, `adult`, `random` | Starting age; adult = Temple of Time, open door and free time travel forced, Master Sword given |
| `start_with_consumables` | yes / no | 10 Deku Sticks and 20 Deku Nuts at the start |
| `start_with` | item names, comma-separated (default none) | Items Link has from the new game, repeated for several copies (`--set start_with=Item_Hammer,Item_Bottle,Item_Bottle`). Each copy leaves the item pool and a green rupee takes its place; a location that is not shuffled keeps giving its item. An upgrade comes with the steps below it (Longshot: Hookshot and Longshot). App: **Starting Items** tab; carried by the settings string. PC-built mod only (not an Archipelago option: use `start_inventory` there); verified in the files, **to validate in game** |
| `cucco_count` | 1 to 7 (default 7) | Cuccos Anju needs in her pen before her reward (PC-built mod only; verified in the files, **to validate in game**) |
| `big_poe_count` | 1 to 5 (default 5) | Big Poes the Poe buyer needs before his reward; the remake gives the bottle at 500 points = 5 Big Poes (PC-built mod only; verified in the files, **to validate in game**) |
| `fast_bunny_hood` | yes / no (default no) | Link runs 1.5 times faster while he wears the Bunny Hood, as in Majora's Mask (PC-built mod only; **validated in game** in Longshot) |
| `blue_fire_arrows` | yes / no (default no) | Ice Arrows act as Blue Fire: shooting one at red ice melts it (Ice Cavern, King Zora, who then gives the Zora Tunic); the logic accepts Ice Arrows, the Bow and magic instead of a bottle (PC-built mod only; **validated in game** in Longshot) |
| `complete_mask_quest` | yes / no (default no) | Happy Mask Shop quest completed from the start: nothing to sell or pay, every mask can be borrowed, Mask of Truth included; Keaton still after the Kakariko gate (PC-built mod only; verified in the files, **to validate in game**) |
| `shuffle_songs` | `vanilla`, `shuffle`, `random` | Songs in place, shuffled among themselves, or in the pool |
| `shuffle_ocarinas` | yes / no | Fairy Ocarina (Saria) and Ocarina of Time (moat) shuffled; no = in place |
| `shuffle_gifts` | yes (default) / no | 26 shuffled gifts: Fire Arrows (Lake Hylia), the 5 bottles (Anju, Talon, market potion shop, 5 Big Poes, Ruto's letter), adult Anju's Pocket Egg, Biggoron (Claim Check; the Biggoron Sword joins the pool), man on the roof (Kakariko), Dampé's gravedigging tour, shooting gallery, bowling, horseback archery, diving, adult fishing, Darunia, Gerudo card, Light Arrows, 6 Great Fairies (verified in the files, **to validate in game**; tokens with the native menu) |
| `adult_trade_sequence` | yes / no (default no) | The logic follows the vanilla adult trade sequence (Pocket Egg -> ... -> Claim Check, then Biggoron) and Biggoron's gift can be any item; off: Biggoron only gives an item that is never needed. The trade items themselves are not shuffled (verified in the files, **to validate in game**) |
| `free_time_travel` | yes (default) / no | The sword sends you back to child at any time (the remake requires the Forest Temple) |
| `bridge`, `bridge_count` | `open`, `vanilla`, `stones`, `medallions`, `dungeons`, `hearts` + number | Rainbow bridge condition |
| `shuffle_rewards` | `vanilla`, `shuffled` | Stones and medallions shuffled between bosses and Link's pocket |
| `shuffle_hearts` | `none`, `freestanding`, `all` (default) | Freestanding Pieces of Heart (and boss Heart Containers) shuffled |
| `maps_compasses` | `vanilla`, `start_with`, `shuffle`, `removed` | Maps and compasses |
| `small_keys` | `vanilla` (default), `own_dungeon`, `any_dungeon`, `removed`, `random` | Small keys of the 8 dungeons with keys (Forest, Fire, Water, Shadow, Spirit, Bottom of the Well, Gerudo Proving Grounds, Ganon's Castle). `own_dungeon`: a key only moves to another chest of the same room (prudent logic, see below); `removed`: no key in the chests, each dungeon's key counter starts full; `random`: any chest of the world. PC-built mod only, **not validated in game** |
| `boss_keys` | same values | Boss keys (6 dungeons, Ganon's Castle included). `removed`: owned from the start. PC-built mod only, **not validated in game** |
| `ganon_boss_key`, `ganon_boss_key_count` | `boss_keys` (default), `vanilla`, `removed`, `random`, `stones`, `medallions`, `dungeons`, `hearts` + number | Ganon's Castle boss key. `boss_keys`: like the other boss keys; `vanilla`: in its chest; `removed`: owned from the start; `random`: any chest of the world; `stones` / `medallions` / `dungeons` / `hearts`: given on entering the castle's main room once you own that many stones / medallions / rewards / hearts, and its chest holds a seed item (PC-built mod only; verified in the files, **to validate in game**) |
| `key_locations` | `chests` (default), `ground` | Where shuffled small keys may go. `ground`: ground checks in their own dungeon (boss Heart Containers, Pieces of Heart, Gold Skulltula drops) and vanilla ground-key spots such as the Shadow Temple giant pot become checks too. Boss keys stay in chests. PC-built mod only. Always `ground` in the app, the plandomizer, the multiworld and Archipelago |
| `skip_trials` | yes / no (default no) | Ganon's Castle trials completed from the start: the six barriers and the one around the tower are down, the trial rooms stay open for their chests; the logic no longer needs the castle's small key for Ganon, Light Arrows still needed (PC-built mod only; **validated in game** in Longshot) |
| `skip_tower_collapse` | yes / no (default no) | No escape from the collapsing tower: after Ganondorf, Link goes straight to Ganon's arena, without the tower's pots to refill in between (PC-built mod only; **validated in game** in Longshot) |
| `skulltula_reward_100` | yes / no (default no) | House of Skulltula (Kakariko): the 100-token reward gives a seed item instead of 200 rupees. The 10, 20, 30, 40 and 50-token rewards are shuffled with the gifts up to `skulltula_max_reward`; each reward asks its number of Gold Skulltula tokens in the logic, and the father names his next reward. PC-built mod only (app: Minigames page, "100 Skulltulas"); verified in the files, **to validate in game** |
| `skulltula_max_reward` | none / 10 / 20 / 30 / 40 / 50 (default 50) | Highest House of Skulltula token reward that gives a seed item: `none` shuffles no token reward, `20` shuffles the 10 and 20-token ones, the others stay vanilla. PC-built mod only (app: Minigames page, "Max Skulltula Reward"; Archipelago option of the same name); verified in the files, **to validate in game** |
| `hints` | none / items / items_foolish (default none) | Gossip stones talk without the Mask of Truth and say where an important item of yours is (way of the hero first, each hint on three stones of different areas); Ganondorf says where the Light Arrows are. Multiworld: a hint names the player whose world holds the item. `items_foolish` swaps up to 4 hints for foolish areas of your world (nothing useful hidden there). PC-built mod only (app: Logic page, "Hints"); **validated in game** (stones and Ganondorf, Longshot) |
| `fast_songs` | yes / no (default no) | Song locations give their item at once, straight into the inventory, and Navi says what it was: no song scene, no lesson, no text (Saria, Malon, windmill, every Sheik, the moat's Ocarina of Time and Song of Time, the Sun's Song at the Royal Family's tomb). PC-built mod only (app: Comfort page); **validated in game** for Saria, Sheik in Sacred Forest Meadow, Nocturne, Requiem and the moat, the others to test |
| `planted_beans` | yes / no (default no) | The eleven soft soils are planted from the new game: no Magic Bean to buy or plant. PC-built mod only (app: Comfort page); verified in the files, **to validate in game** |
| `dampe_single_race` | yes / no (default no) | One won race against Dampé gives both rewards: the Hookshot chest, then the Piece of Heart chest in its place. PC-built mod only (app: Minigames page, "One Dampe Race"); verified in the files, **to validate in game** |
| `chest_appearance` | vanilla / contents (default vanilla) | `contents`: a chest shows what it holds. Piece of Heart or Heart Container: small, very pale pink, red straps, a heart. Small key: small, light grey, black straps, a key. Boss key: the boss key chest. Major item: big, yellow straps, a Triforce. Another player's item (Archipelago, multiworld): small, Archipelago's colours and logo. The rest: the plain small chest. The painted emblem replaces the ring on the front. The Forest Temple boss key chest keeps its own actor, so that it turns with its room as in the vanilla game: it shows its contents in the big size only (the boss key chest itself for a boss key; this chest **validated in game** in Longshot). Lens of Truth chests cannot grow (a major item gets a small Triforce chest); ice traps and the treasure chest game are left as they are. The wood and straps of the junk, heart, key, major and Archipelago chests can be recoloured (app: Chests tab, or `--color chest_<junk|heart|key|major|ap>_<wood|straps>=#RRGGBB`); like the other colours they change neither the seed nor the race hash. PC-built mod only (app: Chests tab or Logic page, "Chest Looks (CSMC)"; Archipelago option of the same name); verified in the files, **to validate in game** |
| `free_scarecrow` | yes / no (default no) | Taking out the ocarina at a spot where Pierre the scarecrow can be called makes him appear at once, without the Scarecrow's Song (as OoT Randomizer's Free Scarecrow). Outside the logic. PC-built mod only (app: Comfort page); **validated in game** (adult, Lake Hylia) |
| `short_memory_game` | yes / no (default no) | Lost Woods Skull Kids' ocarina memory game: winning the first phase gives the final reward (the Piece of Heart place) instead of 5 rupees, then two more phases. Outside the logic. PC-built mod only (app: Minigames page); **validated in game** |
| `shuffle_pots` | off / overworld / dungeons / all (default off) | Pots drop an item of the seed instead of their usual drop (only items that can lie on the ground; dungeon pots hold junk only). A broken object comes back until its item is picked up, then stays gone. An object standing at the same place at both ages is one check, taken at either (not in the Market); this goes for every breakable. Respawning pots, large pots and the Dream World are left alone. PC-built mod only. **Logic unfinished: a seed with pots, crates, grass or rocks on may be impossible to beat for now** |
| `unchecked_tint` | yes / no (default no) | A shuffled pot still holding its seed item is tinted yellow. Every shuffled pot comes back when the area is reloaded: with its item until you pick it up, then it is gone (a saved flag per pot). Rupees from these objects are taken without stopping Link. Needs `shuffle_pots`. PC-built mod only; **validated in game** except Piece of Heart / Heart Container pots (see ROADMAP) |
| `shuffle_pillars` | true / false (default false) | The 18 pillars of the Spirit Temple's Iron Knuckle rooms drop the item placed instead of their hearts (junk only) |
| `shuffle_boulders` | true / false (default false) | The 68 big breakable rocks drop an item (hammer or bombs). PC-built mod only; junk only |
| `shuffle_beehives` | true / false (default false) | The 7 beehives of Kakariko's hidden grotto drop an item. PC-built mod only; junk only |
| `shuffle_palm_fruits` | true / false (default false) | The 20 palm fruits of the Desert Colossus drop an item. PC-built mod only; junk only |
| `shuffle_trees` | true / false (default false) | 45 trees drop an item when Link rolls into them; the tree stays. PC-built mod only; junk only |
| `shuffle_ice` | true / false (default false) | The 173 breakable ice pillars of the Ice Cavern and Ganon's Castle drop an item. PC-built mod only; junk only |
| `breakable_appearance` | vanilla / contents (default vanilla) | `contents`: a shuffled breakable (pot, crate, grass, rock, pillar, big rock, beehive, palm fruit, tree, ice) shows what it holds (CSMC, one solid colour): pink (Piece of Heart, Heart Container), silver (small key), purple (boss key), red (major item), blue (another player's item). Junk keeps its usual look (yellow with `unchecked_tint`). The colours can be changed for each object (app: Breakables pages 3 to 12; `--color breakable_OBJECT_LOOK=#RRGGBB`, OBJECT `pot`, `crate`, `grass`, `rock`, `pillar`, `boulder`, `hive`, `palm`, `tree` or `ice`, LOOK `junk`, `heart`, `key`, `boss`, `major` or `ap`). PC-built mod only |
| `cheap_great_fairies` | yes / no (default no) | Every Great Fairy asks 25 rupees for her reward instead of 25, 50, 100, 200, 300 or 500 (Din's already does). PC-built mod only ("Shops" page). |
| `easy_fishing` | yes / no (default no) | Fishing pond, both ages: a bass of any size wins the prize (original game: 50 cm child, 60 cm adult), the pond's bass bite sooner, hold the lure longer, tire at once and are harder to lose. No prize with the sinking lure, as before. Outside the logic. PC-built mod only (app: Minigames page); **validated in game** |
| `ice_traps` | off / normal / chilly / frozen / blizzard / ice_age (default normal) | Chests that freeze Link instead of giving an item. off: none (the six trap chests of the game hold something else); normal: the six traps of the game, shuffled among the chests; chilly / frozen / blizzard / ice_age: 25 / 50 / 75 / 100 % of the most traps possible (never fewer than normal), taking the place of green and blue rupees (about 7 / 14 / 21 / 28 with the default settings). Child Link can be frozen too (the game never freezes him). In Archipelago it is an option too, and a chest holding a trap is not a check. PC-built mod only (app: Shuffle page). Validated in game: a chest turned into a trap freezes Link, and a former trap chest (Gerudo Training Ground) opens |
| `ignore_b_on_choices` | yes / no (default no) | B does nothing on a choice box: pick an answer and press A. Off: as in the game, B gives the last answer (the refusal). Outside the logic. PC-built mod only (app: Comfort page); **validated in game** on Navi's question |
| `shuffle_dungeon_entrances` | yes / no (default no) | Dungeon entrances shuffled between the eight dungeons, Bottom of the Well, the Ice Cavern and the Gerudo Training Ground (not Ganon's Castle); going back out returns you to the entrance you used. When a dungeon for adults is behind the Deku Tree, its rocks and their baked collision are removed and its mouth opens for adults (adult going in: **validated in game**). The logic only puts a dungeon behind a door that lets in the age it needs, and the Ice Cavern only behind a door for adults; a moved dungeon's blue warp brings you back to the entrance used (a first clear goes through the dungeon's own area, where the reward is recorded). PC-built mod only (app: Dungeons page); **validated in game** (Longshot, Deku Tree <-> Dodongo's Cavern and Forest <-> Fire Temple; the other doors and the blue warps of a moved dungeon not tried in game) |
| `shuffle_bosses` | yes / no (default no) | A boss door may lead to another dungeon's boss, if the age that gets there can beat it. The heart, the stone or medallion, the quest and the way out stay those of the dungeon whose door you used. Each of the eight doors and eight bosses was **validated in game** in one test build; other pairs, seeds with it on, and dying or quitting in a moved fight are not yet. PC-built mod only (app: Dungeons page), also in a multiworld and an option in Archipelago (**to validate in game** there) |
| `shuffle_master_sword` | yes / no (default no) | The Master Sword is in a chest (in place of a rupee) and child Link can only use the Temple of Time's pedestal once he has it. An adult start still gives it, unless `swordless_adult`. Beating Ganon needs it. PC-built mod only (app: Logic page), not in Archipelago. The chest, the refusing pedestal and becoming an adult are **validated in game** |
| `swordless_adult` | yes / no (default no) | With `shuffle_master_sword`: Link can become an adult without the Master Sword and then has no sword until he finds it. The logic only sends a swordless adult into a dungeon with the Megaton Hammer or the sword. Arriving as an adult without a sword is **validated in game** |
| `precompleted_dungeons` | 0 to 8 / random (default 0) | Dungeons already beaten at the start, drawn by the seed among the eight with a boss reward (random: 0 to 8 of them). Their stone or medallion is given at the start, their shuffled checks only hold junk (foolish hints never name them), their shuffled keys, map and compass leave the pool (shuffled keys are owned instead), and the known world changes of their boss are applied: Deku Tree = the forest exit opens; Water Temple = Lake Hylia is full and the Zora areas thaw (King Zora's ice and the Zora's Fountain ice sheet stay, so the Zora Tunic and the adult way to the Ice Cavern are kept). The six other bosses change nothing outside their dungeon here. The spoiler log lists them. Not in a multiworld. PC-built mod only (app: Shuffle page); **validated in game** (Longshot, Deku Tree + Water Temple) |
| `skip_cutscenes` | `none`, `safe` | Cutscenes without effect marked as seen, cutscenes the game lets you skip (+ / X) never played (their effects kept), Rauru and Saria skipped (Saria's gift at the bridge is given silently and Navi names it; the Poe Sisters, Darunia and Ruto temple scenes, Mido's scenes after Saria's Song and the royal tomb blowing open are not played: **to validate in game**; adult Mido says nothing whatever the setting), interrupting Kokiri disabled; big chests open like small ones (**validated in game**); no scene after a boss, the stone or medallion is given silently and Navi names it (**validated in game** for Barinade behind another entrance, the other bosses to test). Always `safe` in the app, the plandomizer, the multiworld and Archipelago |
| `logic` | `glitchless`, `none` | `glitchless`: the seed can always be finished without glitches; `none`: no logic, items placed at random (placement constraints kept), the seed is very likely impossible to finish without glitches |
| `logic_lens_required`, `accessibility` | | Logic options |

Test options (outside the logic, for in-game experiments): `--test-chest`, `--test-pickup`, `--test-drop`,
`--test-scrub`, `--test-set`, `--test-flag`, `--test-give ITEM` (starting inventory) and
`--test-start BANC=POINT` (e.g. `HyruleField_Child=HyruleField_FrontOfMarket`).

## Colours

**Music** (cosmetic, like the colours: not a setting, not in the seed or the race hash): `--music shuffle` makes the
game's themes play in the place of one another, drawn by the seed (the same seed gives the same music). A theme is a
set of files: one for a temple or a house, an intro and several layers for the Deku Tree, Ice Cavern, Spirit Temple,
Jabu-Jabu, Ganon's Castle, the Lost Woods, the generic dungeon theme (Dodongo's Cavern and the Gerudo Training Ground), and for each time of day of the Kokiri Forest, Kakariko, the Market and the
Gerudo Fortress. A set plays another one's streams in order: its layers get the other's layers (silence when the other
has fewer), so a rich theme given to a one-file place plays only its main layer. Fight themes trade among themselves.
Not moved: jingles and cutscene music.
**No battle music**: in the Music tab, set *Enemy battle* to *Off*, or `--music-theme BGM_EnemyBattle=off`: fighting an
enemy no longer changes the music (mini-boss and boss themes stay). Lon Lon Ranch and this option are **validated in
game**. The mod grows by about 250 MB. Command
line, and in the app's **Music** tab (a list of zones: click one to pick Random, Original or another zone's song; the
choices are saved with the app and also used by multiworld and Archipelago builds).
**Custom songs**: the tab's *Files…* and *Folder…* buttons take `.bwav` files (the game's stream format: stereo
DSP-ADPCM), audio files (WAV, **MP3**, OGG, FLAC, M4A, Opus: converted on the way, through PyAV, installed with the
app) and N64 music packs (`.ootrs`, `.mmrs`, `.zseq`: the app asks once for your Ocarina of Time / Majora's Mask ROM,
keeps its path and plays the notes with the game's instruments; fanfares, ocarina-song jingles and sound effects of
a pack are left out, they are not songs) and add them to the list; `python -m ootrr.tools.bwav_encode SONG.wav`
converts a song yourself (loop points with `--loop-start` / `--loop-end`, MP3 / OGG / FLAC need PyAV or `ffmpeg`). A custom
song plays on the zone's main layer (the zone's other layers are silent), so zones made of several layers (Deku Tree,
dungeons) may be silent in some rooms. On the command line: `--music-theme kokiri_day=custom:Song.bwav`
(`--music-folder` names the folder). No song is bundled: everyone imports their own.
**Sound effects**: the app's **Sounds** tab lists the sounds of the OoT Randomizer's options (items, voices, misc: Hover /
Iron Boots, Boomerang, Hookshot chain, arrows, Slingshot, Bombchu, bomb explosion, Navi, horse, Cucco, Daybreak, Nightfall,
menu cursor / select, Low HP, Silver Rupee jingle, refills). Each one can play another sound of the game, a random one of
its category, a file of yours (*Files…*: WAV, MP3, OGG, FLAC, M4A, BWAV), or be *Disabled* (silent); like the music it changes neither the seed nor
the race hash. Command line: `--sound SOUND=random|vanilla|disabled|OTHER|custom:FILE` (`--list-sounds`). Validated in game with test swaps
(menu and gameplay sounds).
**N64 music packs** (`.ootrs`, `.mmrs`, `.zseq` from the OoT / MM randomizers): `python -m ootrr.tools.n64_to_bwav
PACK_FOLDER -o OUT_FOLDER` converts a whole pack to BWAV (add `--wav` to also get a WAV of each song to listen to), then
import `OUT_FOLDER` in the Music tab. A sequence holds notes, not audio: add `--rom oot.z64` (your own Ocarina of Time NTSC-U 1.0 ROM,
never stored) and, for the `.mmrs` files, `--rom mm.z64` (Majora's Mask NTSC-U 1.0) and the notes, tempo and loops are played with the game's own instrument samples, tunings and envelopes.
A pack that brings its own soundfont (`.zbank` + `.bankmeta`, with its `.zsound` samples) is read too. Without the
ROM, a small built-in synthesiser plays the notes instead (also for the notes of a song whose instrument is not in its
bank, e.g. the synthetic waves `0x80+`). A file that cannot be read
is reported. Songs converted with the ROM instruments were **played in game** (Longshot, Mumbo's Mountain and
Treasure Trove Cove as custom songs): they sound close to the Ship of Harkinian rendering; the mixing is tuned by ear on
a few songs, so tell us about any that sound off. `--list-music` shows the themes; `--music-theme THEME=random` (trades
its song with the other random themes), `THEME=vanilla` (keeps its own) or `THEME=OTHER` (plays OTHER's song; several
themes may play the same one) chooses per theme, e.g. `--music-theme kokiri_day=BGM_ForestTemple`; the themes not named
follow `--music` (`--music vanilla` with only `--music-theme` moves just those). One-file themes and layered themes
**validated in game**; the per-theme choice **verified in the files**.

The **Colours** tab of the desktop app (click a part to pick its colour; right-click makes it **Random**, again for
the original one; **All Random** for every part; **Save…** / **Load…** keep colour sets in files, in
`OoTRR/colours` of the app's data folder by default; **3D Preview** shows Link, adult or child, with the colours of
his clothes: drag to turn him), or `--color PART=#RRGGBB` (repeatable). `--color PART=random`: the colour is drawn
when the seed is built, by the seed (the same seed draws the same colours, without changing anything else in it); the
build log prints the colours drawn:

- gear: `kokiri_cloth` (the cloth: cap, sleeves, shirt, skirt), `kokiri_vest` (the vest and the top of the
  cap), `gloves` (adult, also under the gauntlets), `boots`, `belts` (with the pouch and the adult's red belt),
  `goron_tunic`, `zora_tunic`, `master_sword_hilt`, `master_sword_blade`, `kokiri_sword_blade`, `hylian_shield`, `mirror_shield` (red parts), `fairy_ocarina`, `ocarina_of_time`,
  `slingshot` (wood), `boomerang` (wood, with its tinted stripes), `bow` (wood), `hookshot` (Hookshot and Longshot: purple and blue), `hammer`, `bomb`, `bombchu`, `bombchu_body`,
  `skulltula_token`, `navi` (her ball; her light stays white), `bunny_hood` (fur), `bunny_hood_trim` (orange parts);
- effects: `spin_attack`, `spin_charge`, `spin_charge_full`, `navi_target` (Navi's light and ball on a target), `bomb_fuse`, `bombchu_trail`,
  `dins_fire`, `farores_wind`, `nayrus_love`;
- HUD: `hearts`, `magic`.

Cosmetic only: not part of the settings or the seed. Multiworld and Archipelago builds use the colours of the app's
Colours tab on each player's PC (`tools.mw_mod` takes `--color` too); a Random part is drawn from the game and the
player's slot, so each player gets their own.
Needs numpy and astc-encoder-py (`requirements.txt`). Gear, hearts, magic, the spin attack (swirl and its ground
light), Navi's ball, the slingshot, boomerang, bow, Hookshot / Longshot, hammer, gloves under the gauntlets,
Skulltula tokens and colours drawn by the seed (`random`) **validated in game** (Longshot, 2026-12-14 / 15);
the other effects are verified in the files only. Effects sharing a compiled shader take the same colour (the spin
attack's sparks and the sword charge's).

## Tools

```bash
python -m ootrr --check                      # validate the data
python -m unittest discover -s tests         # tests (100 seeds per preset)
python -m ootrr.tools.verify --romfs ... --mod ... --patch ...   # check an installed mod
python -m ootrr.tools.events --romfs ... DoorOfTime --entry DoorOfTime_Draw   # read a game script
python -m ootrr.tools.lookup --romfs ... flag IsGet.Item_Hookshot             # flags, messages, actors, tables
python -m ootrr.tools.inventory --romfs ... --out inventory      # list every chest of the game
python -m ootrr.tools.roundtrip --romfs ...  # check BYML rewriting on every map
python -m ootrr.tools.saves backup <name>    # Eden saves (also restore, list)
python -m ootrr.tools.ingame_spoiler --romfs ...   # spoiler of the in-game menu playthrough (latest save)
python -m ootrr.tools.ingame_spoiler --seed 727557 --set shuffle_shops=4   # ... or menu seed + settings
```

A [PopTracker](https://github.com/black-sliver/PopTracker) map tracker built from this logic lives in its own
repository: [OOTRR-Tracker](https://github.com/ItZPomme/OOTRR-Tracker).

## Structure

| Path | Role |
|---|---|
| `ootrr/data/` | Items, named rules, regions, chests, cutscenes |
| `ootrr/rules.py`, `search.py`, `fill.py` | Rules, reachability, placement |
| `ootrr/world.py`, `settings.py` | World data and settings -> what the mod must do |
| `ootrr/spoiler.py`, `patch.py` | Spoiler log, JSON patch |
| `ootrr/race.py` | Settings string (copy / paste for races) and hash symbols |
| `ootrr/modbuild.py` | Mod building and installation |
| `ootrr/formats/` | Zstd, SARC, BYML, RESTBL, GameData, BFEVFL scripts, MSBT messages |
| `ootrr/tools/` | Verification, inspection, saves, test mods |
| `docs/` | Game knowledge, formats, remaining work |

