# Installation and usage guide

This guide is for someone who wants to **play** the randomizer without knowing the code. To contribute, see
[`AGENTS.md`](../AGENTS.md) and [`CONTRIBUTING.md`](../CONTRIBUTING.md).

The randomizer comes in two forms:

| | In-game menu (recommended) | Mod generated on PC |
|---|---|---|
| Where settings are chosen | In the game, after "New Game" | On the command line, before generating |
| New seed | Every new game, nothing to reinstall | One installation per seed |
| Features | All (shops, Deku Scrubs, adult start…) | All (shops on the app's "Shops" page) |
| Spoiler log | `ootrr.tools.ingame_spoiler` (reads the save) | Written with the seed |
| Extra things to install | Nothing with a release (native module provided); devkitPro from source | Nothing |

---

## 1. What you need

1. **Your own copy** of *The Legend of Zelda: Ocarina of Time* (Switch 2) **and its update** (version 131072,
   called "2.0.0" in the code). No game files are provided here.
2. A Yuzu-derived emulator: **Eden** or **Fritchii**, with your own keys.
3. **Python 3.10 or newer** (Windows: tick "Add python.exe to PATH" during installation).
4. The randomizer:
   - **Easiest (Windows, no Python)**: `OoTRR-installer.exe` from the latest GitHub **release** (*Releases* tab).
     It contains everything needed: nothing else to install (skip steps 3 and 4 of this guide, see "Install" in
     chapter 5).
   - **With Python**: the latest GitHub **release** (*Releases* tab of the repository). Download the source code
     (*Source code (zip)*) **and** the `subsdk9` file (already compiled native module) from the **same** release,
     then unzip the source code and put `subsdk9` in its folder.
   - Or the up-to-date sources ("Code" button -> "Download ZIP", or `git clone`): you then need to compile the
     native module with **devkitPro** (devkitA64 + libnx, installed in `C:\devkitPro`, "Switch development"
     component of the Windows installer).

A release's `subsdk9` module only works with the source code of **that** release (it contains the logic and menu
settings of that version): do not mix versions.

## 1b. Getting your game

The randomizer contains **no game files** and distributes none: every player builds the mod from **their own
copy** of the game. From **your** console and **your** purchased game, you need:

- the game and its **update** (version 131072 / 2.0.0), copied with a console dumping tool;
- your console's **keys** (`prod.keys`, `title.keys`), placed in the emulator (see its documentation).

Then install the game **and** its update in the emulator (*File* -> *Install files to NAND*), and check that it
starts normally before going further.

## 2. Extracting the update's RomFS

The randomizer reads the game files from the **update's RomFS** (not the base game's).
With Eden / Fritchii: right-click the game -> *Dump RomFS* (or *Extract*), choosing the update, or any extraction
tool you like. You should get a folder containing `Banc`, `Event`, `Pack`, `GameData`, etc., for example:

```
D:\dumpnup\The Legend of Zelda Ocarina of Time\updates\131072\romfs
```

This path is called **ROMFS** below (put it in quotes if it contains spaces).

## 3. Installing the Python dependencies

Open a terminal in the repository folder, then:

```bash
python -m pip install -r requirements.txt
```

Check that everything is in place:

```bash
python -m ootrr --check
```

## 4. Where the mod is installed

`--install` copies the mod into `<emulator>\load\0400486024DEC000\<mod name>`:

- `%APPDATA%\fritchii` if it exists (Fritchii), otherwise `%APPDATA%\eden` (Eden);
- for another folder, set the `OOTRR_EMU_DIR` environment variable (folder that contains `load`).

Rules:

- **The emulator must be closed** during installation (otherwise files stay locked and the mod is half
  installed).
- **Only one OoTRR mod active at a time**: in the emulator, right-click the game -> *Properties* -> *Add-Ons*,
  tick only `OoTRR-menu`.

---

## 5. In-game menu (recommended)

### Install

Emulator **closed**.

- **Easiest**: run `OoTRR-installer.exe`, choose the **update's** `romfs` folder in the window that opens, and wait
  for the "Installed" message (about a minute). Windows may show a SmartScreen warning (unsigned program):
  *More info* -> *Run anyway*.

Or, in a terminal opened in the randomizer folder:

- with a **release** (native module provided, no devkitPro needed):

  ```bash
  python -m ootrr.tools.menutest --romfs "ROMFS" --native subsdk9 --install
  ```

- from the **sources** (compiles the native module with devkitPro):

  ```bash
  python -m ootrr.tools.menutest --romfs "ROMFS" --install
  ```

The command prepares the modified game files from **your** RomFS and installs everything under the name
`OoTRR-menu`. It takes a few minutes. Only redo it when you change randomizer version.
Then, in the emulator: right-click the game -> *Properties* -> *Add-Ons*, tick `OoTRR-menu`.

### Play

1. Start the game, choose **New Game**.
2. The randomizer menu opens (3 pages). Change settings with the D-pad.
3. Go to the next page with the **Next Page** button at the bottom of the page (A). **B** goes back to the previous
   page (from page 1: to the main menu). On the last page, **Start the Game** leads to the usual confirmation.
4. The seed is generated at the start of the game. It is stored in the save: reloading the game gives exactly the
   same item placement.

The seed shown in the "Manual Seed" description is the one that will be used. Enable **Manual Seed** to type a seed
on the keyboard at launch (same seed + same settings = same game).

### Menu settings

**Page 1 — the world**

| Setting | Effect |
|---|---|
| Manual Seed | Off: random seed (shown). On: a keyboard opens at launch to enter it. |
| Kokiri Forest | Closed (original game), Closed Deku (exit to the field open), Open (Deku Tree open too). |
| Open Door of Time | Door of Time open from the start. |
| Free Time Travel | The Master Sword sends Link back to child at any time (otherwise the remake requires the Forest Temple). |
| Skip Child Zelda | Zelda's Letter and Lullaby at the start; the castle quest is done (the day / night cycle starts). |
| Rainbow Bridge | Condition of the bridge to Ganon's Castle: Open, Vanilla, Stones, Medallions, Dungeons, Hearts. The required number is chosen at the top of page 2. |
| Starting Age | Child (Link's house), Adult (Temple of Time, Master Sword given, open door and free time travel forced) or Random. |
| Shuffle Master Sword ("Logic" page) | The Master Sword is in a chest somewhere; the pedestal of the Temple of Time does nothing until you have it. You need it to beat Ganon. |
| Swordless Adult ("Logic" page) | With Shuffle Master Sword: you can become an adult without it, with no sword until you find it. |
| Start With Consumables | Small Deku Stick and Deku Nut bags full (10 and 20). |
| Starting Items (button at the bottom) | Any items you want from the new game, several copies allowed. They leave the item pool (a green rupee takes their place); a place that is not shuffled keeps giving its item. An upgrade comes with the ones below it. |

**Page 2 — what is shuffled**

At the top of the page, depending on the bridge condition chosen on page 1: Stones Required (1–3), Medallions
Required (1–6), Rewards Required (1–9), or Hearts Required (3 or 12) + Extra Hearts (+0 to +8).

| Setting | Effect |
|---|---|
| Dungeon Rewards | Stones and medallions shuffled between bosses and Link's pocket. |
| Heart Pieces | Freestanding Pieces of Heart (Freestanding), and boss Heart Containers too (All). |
| Gold Skulltulas | Gold Skulltulas drop a seed item (Overworld: outside dungeons; Dungeons: only in dungeons; All: all of them; Dungeons is not in the in-game menu). |
| Maps and Compasses | In place, given at the start, or removed. |
| Shuffle Ocarinas | Saria and the moat give a seed item; the 2nd ocarina obtained is the Ocarina of Time. |
| Lens Required | The logic requires the Lens of Truth for invisible passages. |

**Page 3 — shops, Deku Scrubs, songs, gifts and logic**

| Setting | Effect |
|---|---|
| Shops | 0 to 4 items per shop (8 shops) sell a seed item, once. |
| Shop Prices | Vanilla (price of the replaced item, 99 max), Affordable (10), Random (0 to 95). |
| Deku Scrubs | The 5 Deku Scrubs that sell a unique item sell a seed item. |
| Deku Scrub Prices | Vanilla (40), Affordable (10), Random (0 to 95). |
| Songs | Vanilla (songs in place), Shuffle (shuffled among the 12 song locations), Random (song locations join the pool: a song can be in a chest, and an NPC can give any item). |
| Gifts | Minigame rewards (shooting galleries, bowling, horseback archery, diving, fishing), the five bottles (Anju, Talon, market potion shop, Ghost Shop Big Poes, Ruto's letter), Darunia, Gerudo card, Light Arrows, Fire Arrows, man on the roof, Dampé's gravedigging tour, Great Fairies and Biggoron (Claim Check) give a seed item; the Biggoron Sword is in the item pool (new, not fully validated in game yet). |
| Adult Trade Sequence | On: the logic follows the adult trade sequence (Pocket Egg, Cojiro, Odd Mushroom, Odd Potion, Poacher's Saw, Broken Goron's Sword, Prescription, Eyeball Frog, Eyedrops, Claim Check) and Biggoron can give any item. Off: Biggoron only gives an item you never need to finish. |
| Logic | Glitchless (default: the seed can always be finished without glitches) or No Logic (items anywhere, only the placement rules are kept: the seed is very likely impossible to finish without glitches, for players who want that). The spoiler log says when a seed is not beatable. |

Always on in the menu: cutscenes with no effect on the game, and the cutscenes the game lets you skip with + / X,
are not played (what they do is kept: items, quest steps, world changes). The ending, the credits, the last fights
against Ganondorf and Ganon, and a few scenes that change the time of day are still played (skip them with +).

Also always on: **progressive items** (new, not fully validated in game yet). The first item of a chain you find
is always the first step, whatever the seed put there: Hookshot then Longshot; Bow then the bigger quivers;
Slingshot then the bigger bullet bags; Deku Stick and Deku Nut capacity upgrades; Bomb Bag then the bigger bags;
Goron's Bracelet, Silver Gauntlets, Golden Gauntlets; Silver then Golden Scale; Adult's then Giant's Wallet; Fairy Ocarina then Ocarina of Time (menu only). With the in-game menu this works everywhere. With a PC-built mod
(desktop app, Longshot), chests and NPC gifts are progressive. Gifts are exact; a progressive chest is always a
small chest, and you always end with the biggest quiver / bullet bag / bomb bag, but chests may skip the medium
one. Deku Scrubs and ground items give the item as placed (for the Hookshot, strength and the scales, progressive only
when the seed put every copy in a chest or a gift).

### Seeing your game's spoiler log

Without building anything: the tool reads the seed and settings from the most recent save.

```bash
python -m ootrr.tools.ingame_spoiler --romfs "ROMFS"
```

- `--slot 2`: a specific save slot;
- before playing, with the seed shown in the menu and the chosen settings:
  `python -m ootrr.tools.ingame_spoiler --seed 727557 --set shuffle_shops=4 --set starting_age=adult`
  (setting names: `python -m ootrr --list-settings`).

The spoiler is written to `output\OoTRR_menu_<seed>_<hash>_spoiler.txt`: start, required items, playthrough by
spheres and content of each location.

---

## 6. Mod generated on PC (no menu)

One seed = one mod. Settings are given on the command line:

```bash
python -m ootrr --seed 1234 --romfs "ROMFS" --install --set open_forest=open --set shuffle_hearts=all
```

- `--set name=value` (repeatable) or `--settings file.json` (template: `settings.example.json`);
- `python -m ootrr --list-settings` lists all settings and their values;
- the mod is installed as `OoTRR`; the spoiler and patch are in `output\`;
- without `--romfs`, only the seed is generated (spoiler + patch), no mod.

Shuffled shops are only available with the in-game menu. The other way round, the dungeon key settings
(`small_keys`, `boss_keys`, "Dungeons" page of the desktop app) only exist for the PC-built mod:

- `own_dungeon`: small keys stay in their dungeon, the keys lying on the ground included (a key may move to
  another chest of the same room); boss keys go anywhere in their dungeon;
- `any_dungeon`: in any dungeon; `random`: in any chest of the world;
- `removed`: small keys: no key in the chests, every dungeon starts with all its keys (go and open the locked doors);
  boss keys: owned from the start;
- `key_locations = ground`: ground checks in their own dungeon (a boss's Heart Container, a Gold Skulltula's drop)
  may hold a small key, and vanilla ground-key spots (such as the Shadow Temple giant pot) become checks too; boss
  keys stay in chests;
- a key found outside its dungeon says "You got a door key!" (the key of the Treasure Chest Shop): it still counts
  for its own dungeon (the spoiler log tells which one, e.g. `OoTRR_SmallKey_ForestTemple`).

These settings are **not validated in game yet** (feedback welcome).

Also PC-only: `gerudo_card` ("Gerudo Card" on the app's "Shuffle" page). `random` (default): the Gerudo Membership
Card is in the item pool and the Gerudo who gives it gives a seed item; `vanilla`: she gives the card, as in the
original game. The in-game menu always shuffles it with the gifts.

The card is what makes you a member (PC-built mod): with it, the fortress guards let you pass and talk to you,
the gatekeeper opens the desert gate and the training ground guard lets you in, even before you free the
carpenters. The carpenter rescue (the card's check) can still be done with the card in hand. Without the card,
the guards still send you to prison, rescue or not.

House of Skulltula (Kakariko): the 10, 20, 30, 40 and 50-token rewards give a seed item (with the other gifts),
and the logic counts your Gold Skulltula tokens: a reward never holds an item you need before you can have its
tokens. The father says what his next reward is ("Reward: ..." after his line about the next count of
tokens; PC-built mod), and each cursed son names his own ("For 10 tokens: ..."). Also PC-only: `skulltula_reward_100` ("100 Skulltulas" on the "Shuffle" page) puts the 100-token reward in
the pool too (the father's first reward; off: 200 rupees, as in the original game). Not validated in game yet.

Also PC-only: `gerudo_fortress` ("Carpenters" on the "World" page). `normal` (default): free the 4 carpenters of
the Gerudo Fortress to get the Gerudo Membership Card check; `fast`: the first carpenter you free is enough (the
other three stay in their cells). Validated in game. Coming from Gerudo Valley, let the carpenter boss stop you in
front of the fortress first: he starts the rescue quest.

Also PC-only: `ganon_boss_key` ("Ganon's Boss Key" on the "Dungeons" page). `boss_keys` (default, "Same"): like the
other boss keys. The other values ignore `boss_keys`: `vanilla`: in its chest; `removed`: owned from the start;
`random`: in any chest of the world. The rainbow bridge's conditions also exist: `stones`, `medallions`, `dungeons` (stones + medallions) or `hearts`: you own
Ganon's Castle boss key once you enter the castle's main room with `ganon_boss_key_count` of them; no message is shown,
the key should appear on the dungeon's map screen. Its chest in the tower then holds a seed item.
Verified in the files, **to validate in game**.

**Keys tab (Longshot 4 only).** When small or boss keys are shuffled, installing the seed also adds the
`ootrr-keys` Longshot mod: a **Keys** tab in the Select (Minus) menu, after the Map, with every dungeon's small keys
in hand and whether you own its boss key. A seed with vanilla or removed keys switches it off again. There is no
such tab on Eden. Validated in game (2026-12-22).

Also PC-only: `skip_trials` ("Skip Trials" on the "World" page). On: the six trials of Ganon's Castle are completed
from the start, so the barrier around the tower is down and you can go straight up to Ganondorf. The trial rooms can
still be visited for their chests (and the castle's small key); Light Arrows are still needed for Ganondorf. Validated
in game.

Also PC-only: `skip_tower_collapse` ("Skip Tower Collapse" on the "Dungeons" page). On: once Ganondorf is beaten you go
straight to Ganon's arena instead of escaping the collapsing tower with Zelda. Nothing in the tower is randomized, but
you lose its pots between the two fights. Validated in game.

Also PC-only: `hints` ("Hints" on the "Logic" page; command line `--set hints=items`). Every gossip stone talks to you, no Mask
of Truth needed, and tells you where one of your important items is ("They say that the Hookshot can be found in the
Fire Temple."). Items you need to finish the seed come first; each hint is on three stones, in different areas, so you can
find it again if you miss one. When you meet Ganondorf, he
tells you where the Light Arrows are. In a multiworld seed you only get hints about your own items, and a hint names
the player whose world holds the item. Texts in English, and in French in the French game. Validated in game.
Also in Archipelago (option `hints` of the YAML): an item in another game's world is named with that game's location
("...in Bob's world, in Mushroom Cave Chest.").

With `--set hints=items_foolish` ("Items + foolish areas" in the app), up to 4 of the 13 hints are *foolish* hints instead:
"They say that plundering Zora's Domain is a foolish choice." That area of your world hides nothing useful: the seed can
be finished without anything placed in it, and it holds no major item (Hookshot, Light Arrows... even ones the seed does not
strictly need). Skip it. Bigger areas are named more often. Not yet validated in game.

Also PC-only: `free_scarecrow` ("Free Scarecrow" on the "Comfort" page). On: where Pierre the scarecrow can be
called (the spots with a scarecrow marker, e.g. in the Fire Temple or at Lake Hylia), just take out the ocarina and he
appears; no need to learn or play the Scarecrow's Song. Validated in game (Lake Hylia).

Also PC-only: `planted_beans` ("Planted Beans" on the "Comfort" page). On: every soft soil is already planted, so
the bean plants are there as an adult without buying beans. Not yet validated in game.

Also PC-only: `dampe_single_race` ("One Dampe Race" on the "Minigames" page). On: winning Dampé's race once gives both
rewards, the Hookshot chest and then the Piece of Heart chest. Not yet validated in game. With or without it, talking to
Dampé at the goal with the Hookshot in hand now offers to race again.

Also PC-only: `chest_appearance` ("Chest Looks (CSMC)" on the "Chests" tab or the "Logic" page). On "Contents", you know what a chest holds
before opening it: pink with a heart (Piece of Heart or Heart Container), light grey with a key (small key), the boss
key chest, a big chest with yellow straps and a Triforce (major item), Archipelago's colours and logo (another
player's item), and the usual small chest for everything else. Not yet validated in game.

On the "Chests" tab you can also pick the wood and straps colour of each of the five chests (click a colour;
right-click: Random, then the default), with a picture of the result. The colours are yours only, like those of the
"Colours" tab, and apply when Chest Looks is on. The Forest Temple boss key chest is always big (so that it turns
with its room as usual) and shows what it holds with its colours and emblem. The boss key chest keeps the game's look. If you recolour the junk
chest, ice trap chests keep the original brown, which tells them apart.

Always: adult Mido listens to Saria's Song without being talked to first, and the Forest Stage's sign in the Lost Woods
names, on its second page, what the Skull Mask and the Mask of Truth win. Not yet validated in game.

Also PC-only: `short_memory_game` ("Short Memory Game" on the "Minigames" page). On: the Skull Kids' ocarina game in the
Lost Woods pays its final reward (the Piece of Heart place) as soon as you win the first phase, instead of 5 rupees
and two more phases. Validated in game.

Also PC-only: `cheap_great_fairies` ("Cheap Great Fairies" on the "Shops" page). On: every Great Fairy asks 25 rupees
for her reward (Din's already does) instead of 50, 100, 200, 300 or 500. The messages show the new price. Validated in game.

Also PC-only: `easy_fishing` ("Easy Fishing" on the "Minigames" page). On: at the fishing pond, a bass of any size wins
the prize as a child and as an adult, and the bass bite sooner, tire at once and are harder to lose. The sinking lure
still wins nothing. Validated in game.

Also PC-only: `ice_traps` ("Ice Traps" on the "Shuffle" page). Off: no chest freezes Link. Normal (default): the six
ice traps of the game are shuffled among the chests. Chilly, Frozen, Blizzard and Ice Age: 25, 50, 75 and 100 % of the most traps possible, in place of
green and blue rupees (about 7, 14, 21 and 28 traps with the default settings). With
traps on, child Link can be frozen as well (the game never freezes him). In Archipelago it is an option too, and a chest holding a
trap is not a check. In game, a chest turned into a trap freezes Link, and a former
trap chest of the Gerudo Training Ground opens.

**Breakables** pages (pots, crates, grass, rocks and pillars, then big rocks, beehives, palm fruits, trees and ice). Also PC-only: `shuffle_pots`: off / overworld / dungeons / all. A shuffled pot drops
an item of the seed instead of its usual drop (hearts, rupees...), and its vanilla drop joins the item pool. Only
items that can lie on the ground go in a pot (rupees, songs, medallions, bags...). The respawning pots, large pots and the Dream World are left alone. A broken pot (crate, grass, rock) comes back
until you pick up its item; after that it stays gone. A rupee from one of these objects is picked up without
stopping Link (and without a message).

A pot, crate, grass, rock or other breakable standing at the same place for the child and the adult is one check:
take its item at either age and it is gone at both. The Market is the exception (two different places).

Also PC-only: `unchecked_tint` ("Yellow unchecked pots", needs `shuffle_pots`). A pot that still holds its seed item
is tinted yellow. Every shuffled pot comes back when you reload the area, holding its item, until you pick the item
up; then it stays gone (one saved flag per pot, also for progressive items such as the Golden Scale). Exceptions: a bow / slingshot step is tracked by the last step's flag, and a Piece of
Heart or Heart Container pot keeps its item forever (it can be farmed).

Also PC-only: `shuffle_pillars` ("Spirit Pillars"). The 18 pillars of the three Iron Knuckle rooms of the Spirit
Temple drop an item of the seed instead of their hearts. Break them with the Megaton Hammer or
explosives (the Iron Knuckle's axe works too). Like the pots, a pillar comes back until you pick up its item, and it is
tinted by `unchecked_tint` and `breakable_appearance`; the pieces of a broken pillar keep their stone look.

Also PC-only, on the second Breakables page: `shuffle_boulders` ("Big Rocks": hammer or bombs),
`shuffle_beehives` (Kakariko's hidden grotto), `shuffle_palm_fruits` (Desert Colossus), `shuffle_trees` (roll into
the tree; the tree stays) and `shuffle_ice` ("Ice Pillars": Ice Cavern and Ganon's Castle, not the stalactites).
They take the same colours; trees are coloured by their leaves (palm trees by their trunk).

Also PC-only: `lens_of_truth_walls` ("Lens of Truth Walls", off by default). On: the 13 breakable wall models
disappear while the Lens of Truth is active; their collision stays in place.

Also PC-only: `breakable_appearance` ("Breakable Looks (CSMC)"): with `contents`, a shuffled breakable
shows what it holds: pink (Piece of Heart, Heart Container), silver (small key), purple (boss key), red (major
item), blue (another player's item). Junk keeps its usual look (yellow with `unchecked_tint`).

Also PC-only: `precompleted_dungeons` ("Pre-completed Dungeons" on the "Shuffle" page): None, 1 to 8, or Random (0 to
8). The seed picks that many dungeons among the eight with a boss reward and treats them as already beaten:

- you start with their stone or medallion (shuffled rewards: whatever their boss holds); the spoiler log lists them;
- nothing useful is hidden inside: every shuffled check of the dungeon holds junk, and foolish hints never waste a
  stone on it. Its shuffled keys, map and compass leave the pool; shuffled keys are owned from the start instead, so
  the dungeon can still be explored (vanilla keys stay in their chests);
- the world changes the boss brings are applied when they are known: a pre-completed Deku Tree opens the forest exit
  (the Kokiri in front of the bridge is gone, as with "Closed Deku"); a pre-completed Water Temple fills Lake Hylia
  and thaws Zora's River, Domain and Fountain. King Zora stays frozen (melt him for the Zora Tunic) and the ice sheet of
  Zora's Fountain stays, so the adult way to the Ice Cavern does not change. The other six bosses change nothing outside
  their dungeon here.

Validated in game with the Deku Tree and the Water Temple pre-completed. Not available in a multiworld.

Also PC-only: `shuffle_bosses` ("Bosses" on the "Dungeons" page). On: the boss door of a dungeon may lead to another
dungeon's boss. Beating it completes the dungeon whose door you used: its heart, its stone or medallion, and its way out.
The spoiler log lists the bosses. If you die and come back to a fight that does not start (Barinade), walk back out
through the door and enter again. Also available in a multiworld and in Archipelago (not yet validated in game there).

Also PC-only: `shuffle_dungeon_entrances` ("Dungeon Entrances" on the "Dungeons" page). On: a dungeon's door may lead
to another dungeon (the eight dungeons, Bottom of the Well, the Ice Cavern and the Gerudo Training Ground; not Ganon's
Castle), and leaving through the dungeon's door brings you back to the door you used. The spoiler log lists the pairs.

- A dungeon only goes behind a door your age can use: the Jabu-Jabu and Bottom of the Well doors (child only) never
  hold an adult dungeon, and the adult doors never hold a child dungeon. The Deku Tree, Dodongo's Cavern and Spirit
  Temple doors are open to both ages; the Spirit Temple itself needs both, so it stays behind one of these three.
- The Ice Cavern only goes behind an adult door: a child can do nothing inside it.
- When the dungeon behind the Deku Tree takes adults, the rocks in the tree's mouth are removed from the adult forest and
  the Deku Tree opens its mouth for adult Link. Going in as adult is validated in game.
- What a door asks for stays with the door (e.g. the Goron Tunic at the Fire Temple's); what a dungeon asks for goes
  with it, including most of what its original door asked (e.g. the Water Temple still asks for the Iron Boots, Zora
  Tunic and Hookshot).
- How much moves depends on the other settings. With stones and medallions at their bosses, the dungeons holding a
  stone must be done before the Door of Time: Dodongo's Cavern, the Spirit Temple and Bottom of the Well keep their
  places. Shuffled rewards free the first two; Bottom of the Well mostly moves with shuffled songs too (it is drained
  with a song learnt as adult).
- Blue warps (after a boss) bring you back outside the door you used. After a first clear, you arrive in the
  dungeon's own area (where Navi names the reward), then go to that door. Jabu-Jabu still has to be fed to open his
  mouth, even if you beat Barinade behind another door. Warp songs do not change. Stuck somewhere? Call Navi (below).

Validated in game on Longshot with two swaps (Deku Tree and Dodongo's Cavern, Forest and Fire Temples); the other doors
and the blue warps of a moved dungeon have not been tried in game.

### B on choice boxes

`ignore_b_on_choices` ("Ignore B on Choices" on the "Comfort" page), off by default. In the game, B on a choice box
gives the last answer, the refusal: mashing B through a conversation turns down what is offered. On: B does nothing
there, pick an answer and press A (also to leave a shop menu). Checked in game on Navi's question; the game's own boxes
use the same setting.

### Ask Navi: boss rewards and the way back

Call Navi (D-pad right): she asks **Boss Rewards**, **Stuck?** or Cancel.

- **Boss Rewards**: she says which stone or medallion each boss gives in this seed, and which one is in Link's Pocket.
  Validated in game on Longshot. Not available with the in-game menu mod, which only asks the way back.
- **Stuck?**: she offers to bring you back to the entrance of the dungeon you are in, or to your starting point.

It also works outside, as child or adult and when Navi cannot normally be called. The way back is validated in game on
Longshot; the PC-built mod holds it for every platform, not tried on an emulator or a console yet.

The return event also resets an unfinished Bottom of the Well boss encounter when a return is chosen. If an older
save is already unable to save or use warp songs after leaving that encounter with Navi, a return from outside the
well with the fix can recover it. This recovery was validated in game on Longshot; escaping the well directly with
the fix and cancelling the question remain to be tested. Preserve the seed when updating a mod mid-playthrough.

### Desktop app and races

The desktop app (Windows release `OoTRR-App.exe`, Linux AppImage, or `python -m ootrr.tools.longshot_app`) builds the same PC mod
for Longshot or Eden, with tabs instead of `--set`: one per category of settings, then **Starting Items** (search, then
double-click an item to add or remove it). The eye button next to the seed hides it like a password, in its field and
in the log. **Install Seed** and **Multiworld** are side by side; under them, the settings strings and the spoiler log
of the installed seed. Cutscenes are always skipped when safe (`skip_cutscenes = safe`) and shuffled small keys may
always lie on the ground (`key_locations = ground`).

**Updates.** At start the app checks GitHub for a newer release (offline, it just says nothing). If there is one, the
Windows exe and the Linux AppImage show an **Update to vX.Y.Z** button (top right): one click downloads the new
version, checks its size and SHA-256 against the release, replaces the file you started and restarts the app. Your
options are kept; close the Multiworld window first. If it cannot (folder not writable, download cut or blocked, files
of a fresh release not uploaded yet), nothing is changed and the release page opens, so you can download it yourself.
Run from source, the button only opens that page. The plandomizer does not update itself. On Windows the replaced exe
stays beside the new one as `.old` until the next start. Updating the app does not change a mod already installed:
install your seed again to get the new version's fixes (not in the middle of a playthrough or race: another version
can place items differently).

**What's new** (top left) opens a window with the notes of the last 5 releases, read from GitHub (it needs a
connection).

For a race:

1. The host sets the options, presses **Install Seed**, then **Copy with Seed** (under Install Seed): a short string such
   as `R2-0VZV0RT00T4-999-HE668CBE6F0` goes to the clipboard (settings + seed + the host's seed hash; copied before
   installing, it has no `-H...` part). **Copy Settings** copies the settings only, each racer then rolls their own
   seed.
2. The others copy that string and press **Paste Settings**: every option (and the seed, if the string has one) is
   set. Don't change anything afterwards. A damaged string, or one from another string format, is refused with a
   message in the log.
3. Everyone presses **Install Seed**. Five item symbols then appear above the log (the seed's hash, as in OoT
   Randomizer; hover one to read its name). Same 5 symbols in the same order = same seed. The spoiler log names them
   on its `Hash symbols` line, and the command line prints them too. When the pasted string has the host's seed
   hash, the app also says "same seed as the host" or, in red, that the seed differs (another OoTRR version).

Everyone must use the same OoTRR version: the same string and seed give the same placement only with the same
generator (a different version gives different symbols, which shows the mismatch). Text seeds are shared as the
number the generator uses (same seed).

To build the Linux AppImage from source, install the packages in `requirements.txt`, PyInstaller, your distribution's
Tkinter package and `appimagetool`, then run `python -m ootrr.tools.build_appimage`. The app detects Longshot's native
`longshot` executable and writes its mod to the selected Longshot folder; the AppImage does not include game files.

### Plandomizer (choose where items are)

`OoTRR-Plando.exe` from the release (or `python -m ootrr.tools.plando_app`) opens a window to build a seed by hand.
It uses the same game, emulator and RomFS folders as the desktop app:

- **Starting age** and **Start point** (top): child or adult, and where Link appears (the list of
  `data/spawns.json` for that age; "Default" = Link's house / Temple of Time).
- **Starting items…**: choose items Link receives at the start. If a selected item is in the shuffled pool, that
  copy is replaced by a green rupee; items not in the pool are added as extra starting items. Only items supported by
  the game's pouch action are listed; dungeon maps and compasses use `maps_compasses`, and dungeon keys use their key
  settings. The tunics appear as `Armor_Adult_Goron` and `Armor_Adult_Zora` (their game actor names); `Goron_Tunic`
  and `Zora_Tunic` are logic aliases, not pouch actor names. The selection is saved in the plando file and included
  in the spoiler.
- **Settings…**: the same settings as the desktop app. The list of locations follows them (scrubs, Skulltulas,
  songs... only appear when they are shuffled).
- **Locations** (left, by region): select one, then double-click an item on the right. "(Random)" leaves it to the
  generator. Boss reward locations take stones and medallions (with `shuffle_rewards = shuffled`), song locations take
  songs (with `shuffle_songs = shuffle`; with `random` they are normal locations). An item placed twice (a second
  Hookshot) replaces a rupee.
- **Check** generates the seed and writes its spoiler in `%APPDATA%\OoTRR\plando`; **Install** (bottom: Longshot or
  Eden, game closed) also builds the mod `OoTRR`, like the desktop app: it replaces the installed seed. Start a new
  game.

Every other item is placed by the generator with the logic: the seed stays finishable, and a plando that cannot be
finished (the Hammer in a chest that needs the Hammer) fails with a message. **Save** writes a JSON file you can
reopen or generate from the command line: `python -m ootrr --plando FILE.json --romfs ROMFS --install`. The
in-game menu generates its own seeds: plandos only work with the PC mod.

---

## 6b. Archipelago (preview)

OoTRR can be one of the games of an [Archipelago](https://archipelago.gg) multiworld, with any other games. You play
in **Longshot 4, on Windows**, and Archipelago's own client does everything: it builds your seed's mod, installs it,
starts Longshot and sends and receives the items while you play. **Preview**: it works end to end in tests, but no
seed has been played through yet; tell us what goes wrong.

### Install (once)

1. Install **Archipelago 0.6.8** or newer for Windows (the "Setup" from
   [Archipelago's releases](https://github.com/ArchipelagoMW/Archipelago/releases)).
2. Have **Longshot 4** working with your game (section 1). The client uses the Longshot folder set in the OoTRR app
   if you have one, otherwise the installed Longshot.
3. Download **`ootrr_remake.apworld`** from the [latest OoTRR release](https://github.com/ItZPomme/OOTRR/releases/latest)
   and **double-click it**: Archipelago installs it. Or copy it by hand into Archipelago's `custom_worlds` folder
   (`C:\ProgramData\Archipelago\custom_worlds`). Restart the Archipelago Launcher.

Update OoTRR: click **APWorld** at the top of the OoTRR app (it downloads the latest release's `.apworld` into
Archipelago's `custom_worlds`; close the Launcher first), or download it and install it the same way (it replaces the
old one). Everyone in a room
should use the same version: the client builds your mod with its own version.

### Create a room (the host)

1. Each player writes a YAML file for their game. For OoTRR, the easiest is the desktop app: set your options and
   starting items, press **Export YAML** (under Install Seed), type your name, tick DeathLink if you want it, and
   save the file (colours are not part of it; Logic and Free Time Travel are Archipelago's: always glitchless,
   time travel always free). Or, by hand, download **`OoTRR-Archipelago-template.yaml`** from the
   same release as the `.apworld` (or, in the Launcher, **Generate Template Options** and take
   `Ocarina of Time Remake.yaml`). Set `name:` (your slot name) and change the options you want: each one is
   described above it, with its possible values; they are the randomizer's settings, as in the app. The app's
   "Random" values are written `randomized` (`random` in a YAML is Archipelago's own draw among all the values).
   Time travel is always free in Archipelago.
2. Put every player's YAML in Archipelago's `Players` folder, then **Generate** in the Launcher. The game is written
   to Archipelago's `output` folder (`AP_<number>.zip`). The host needs the `.apworld` to generate.
3. Host the room: **Host** in the Launcher (pick the zip), or upload the zip on
   [archipelago.gg](https://archipelago.gg/uploads) to get a room on the website. Give the players the address
   (e.g. `archipelago.gg:38281`) and the password if there is one.

### Play (each OoTRR player)

1. **Close Longshot** (its mod files are locked while it runs).
2. In the Archipelago Launcher, open **Ocarina of Time Remake Client** (in the clients list).
3. At the top of the client, type the room's address and click **Connect**, then type your **slot name** (the
   `name:` of your YAML) and the password if asked. A room link from the website (`archipelago://...`) also works.
4. The client then:
   - builds your mod with Longshot's game files (the first time takes a minute) and installs it as Longshot's
     `OoTRR-Archipelago` mod (the app's `OoTRR` mod is kept);
   - switches `OoTRR-Archipelago` on and the other OoTRR mods off;
   - starts Longshot: **start a new game** (or load this seed's save).
5. **Keep the client open while you play.** It sends the locations you find, gives you the items others find for
   you (Navi tells you who sent them), and when you **beat Ganon** (the final blow with the Master Sword) your
   goal is sent to the room. Other games' items in your world show the Archipelago logo.
6. **DeathLink** (`death_link: true` in your YAML, off by default): when another DeathLink player dies, Link dies
   too (a fairy in a bottle saves him, as usual), and when Link dies, they die. A death received while Link is
   inside a house, a shop or a cutscene waits until he is outside or in a dungeon.

Later: open the client and connect again. If this seed's mod is still installed, it is not built again; Longshot is
started and the items received while you were away are given.

Client commands (type them in the client's bottom bar):

| Command | What it does |
|---|---|
| `/play` | Installs the mod if needed, starts Longshot and the link with the game again (e.g. after closing Longshot). |
| `/rebuild` | Builds and installs the mod again (close Longshot first). |
| `/longshot <folder>` | Uses this Longshot folder (Longshot 4: its profile folder). Without a folder: shows the one used. |

Limits for now: Windows only; the client leaves only `OoTRR-Archipelago` on (to play a solo seed again, install it from the app, which switches
`OoTRR` back on);
every check you make shows in the client ("Pomme found their X"), your own items included (not the start items);
not played through yet. More details: [`ARCHIPELAGO.md`](ARCHIPELAGO.md).

## 7. Saves

Games are in the emulator's saves. To keep a copy (emulator closed):

```bash
python -m ootrr.tools.saves backup before_gohma
python -m ootrr.tools.saves list
python -m ootrr.tools.saves restore before_gohma
```

When the mod changes (repository update), an old game may be regenerated differently on load: start a new game
after each update.

## 8. Troubleshooting

- **Endless loading or crash**: close the emulator and look at the end of the log
  `%APPDATA%\fritchii\log\eden_log.txt` (or `%APPDATA%\eden\log\…`). Lines starting with `OoTRR:` come from the
  native module (seed, settings read, items given). Attach this file when you report a problem, with the seed and
  settings.
- **The menu does not appear after "New Game"**: check that `OoTRR-menu` is the only OoTRR mod ticked and that it
  contains `exefs\subsdk9` (otherwise compilation failed: run `menutest` again and read the error).
- **"devkitPro not found"**: you are installing from a release: add `--native subsdk9` (`subsdk9` file from the
  same release, in the randomizer folder).
- **"cannot compile the native module"**: devkitPro must be in `C:\devkitPro` with devkitA64.
- **Installing changes nothing**: the emulator was open during installation; close it and run the command again.

## 9. Status and limitations

Features **validated in game**: shuffled chests, freestanding hearts, Gold Skulltulas, Deku Scrubs, shops (one
purchase per item), boss rewards (Link's pocket), open forest, Door of Time, free time travel, bridge (open), maps
and compasses at the start, Saria's items shuffled, starting consumables, day / night cycle with "Skip Child
Zelda", shuffled songs, Master Sword guard, "Next Page" button and B to go back.

Features **not validated in game yet** (feedback welcome): adult start, bombs from a chest without a bag (rupees
instead), shuffled Ocarina of Time (moat), high random Deku Scrub prices, some gifts (man on the roof, Dampé's
tour, Fire Arrows).

Not shuffled: NPCs (except Saria, songs and gifts), minigame chests (keys: see the `small_keys` and `boss_keys`
settings of the PC-built mod). Remaining work:
[`ROADMAP.md`](ROADMAP.md).
