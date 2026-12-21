# Archipelago

Goal: play OoTRR in an [Archipelago](https://archipelago.gg) multiworld, with any other game. It takes three
pieces, the same as OoTRR's own multiworld (`MULTIWORLD.md`), but with Archipelago's generator, server and protocol:

| Piece | State |
|---|---|
| **APWorld**: OoTRR's logic in Archipelago's generator (`apworld/ootrr_remake/`, `ootrr/ap_logic.py`, `tools/build_apworld.py`) | done: generates with Archipelago 0.6.8, alone and with other games; **verified by tests and by OoTRR's own checkers**, not played |
| **Mod from Archipelago's output** (`.apootrr` -> the player's mod, `ootrr/ap_slot.py`, `tools.mw_mod`) | done: built from a real Archipelago output with other games and **verified in the files** (`tools.verify`: 0 errors; texts "You found Hiker's Golden Feather!"); another game's item shows the Archipelago logo (`ootrr/ap_model.py`, **validated in game** 2026-12-07, Longshot test mod: chests and ground); not played |
| **Client**: "Ocarina of Time Remake Client" in Archipelago's Launcher (`apworld/ootrr_remake/client.py`, `ootrr/ap_play.py`): connect, the mod is built and installed, Longshot started, the bridge runs; also the bridge on its own (`ootrr/ap_client.py`) | done: in Archipelago 0.6.8 (Windows), connects, builds the mod from the slot data (`tools.verify` 0 errors) and installs it (a test Longshot folder); bridge items checked through a real server with fake games; goal on Ganon's final blow; **not played** in Longshot |
| **DeathLink** (YAML `death_link`): Link's deaths sent to the room, the others' deaths kill Link | done: bridge and both clients covered by tests with fake games and fake servers, **validated in game** (Longshot, 2026-12-07, the bridge's logic on a test mod: a received death kills Link, the game over and Try Again; Link's own death sent once, the received one not sent back); **validated in a real room** (archipelago.gg, two OoTRR players, 0.32.0: deaths and items arrive at once) |

## Building and installing the APWorld

```bash
python -m ootrr.tools.build_apworld            # output/ootrr_remake.apworld
python -m ootrr.tools.build_apworld --install  # + copy into C:\ProgramData\Archipelago\custom_worlds (or --install DIR)
python -m ootrr.tools.build_apworld --ids      # after adding locations or items: give them ids first
```

The game is called **Ocarina of Time Remake** in Archipelago (`ap_logic.GAME`); a player's YAML:

```yaml
name: Pomme
game: Ocarina of Time Remake
Ocarina of Time Remake:
  shuffle_songs: shuffle
  small_keys: any_dungeon
```

The desktop app's **Export YAML** button writes a player's own file from the app's settings (`ap_logic.player_yaml`:
chosen name, starting items as `start_inventory`, `accessibility` all -> full / beatable -> minimal, DeathLink).

In a YAML, Archipelago reads `random` as "draw any value", so the randomizer's own `random` choices are named
`randomized` in Archipelago (`ap_logic.AP_CHOICE_NAMES`: e.g. `shuffle_songs: randomized` for songs anywhere,
`gerudo_card: randomized` for the card in the item pool). A bare number is a choice's index, so numeric values are
quoted (`ap_logic.yaml_value`).

A ready player's YAML, every option described with its values, is attached to each release
(`OoTRR-Archipelago-template.yaml`, `python -m ootrr.tools.build_apworld --template FILE`, `ap_logic.yaml_template`).

The options are the randomizer's settings (`settings.SETTINGS`, same names and values; titles and descriptions in
English as the app shows them, `settings_ui`),
except those in `ap_logic.NOT_OPTIONS`: `logic` (always glitchless), `accessibility` (Archipelago's own:
full -> all, minimal -> beatable), `free_time_travel` (always on, see below), and the internal ones (`precompleted_mask`: `precompleted_dungeons`
is an option, the seed draws which dungeons; their locations hold locked junk and are always in logic). Archipelago's own options (`start_inventory`,
`local_items`, `exclude_locations`...) work as for any game.

Output: Archipelago's zip holds a `<seed>_P<n>_<name>.apootrr` per OoTRR player (JSON, `format` 1): the
players' names by slot, the resolved settings and seed, dungeon entrances, bosses, the fixed placements, every shuffled
location (`{"item": actor}` for the player's own items, `{"slot", "player", "item", "game", "classification"}` for
another player's, plus `"actor"` when it is an OoTRR item), and `incoming` ([sender slot, actor] of the player's
items in other worlds, for Navi's balloons), and `hints` (the player's hints, `null` without them). `fill_slot_data` gives the client the version, settings, seed and
entrances.

## Building a player's mod

```bash
python -m ootrr.tools.mw_mod AP_<seed>_P1_Pomme.apootrr --romfs ROMFS --mod-out "<Longshot>/mods"
```

`ootrr/ap_slot.py` reads the file as OoTRR multiworld player data (`multiworld.SlotData`: Archipelago slot n is
player index n - 1, the seed name is the room hash), so the mod is built exactly as a multiworld player's
(`multiworld.slot_patch`): other players' items in plain chests, gifts and ground locations, a saved Int per such
location for the bridge, "You found Bob's X!" texts, Navi's "You received X from Y!" balloons. Another OoTRR
player's item keeps its model and the game's name for it; another game's item is shown by its Archipelago name
(characters the mod's formats use, such as `%`, `@` and path separators, are replaced by spaces) with the
**Archipelago logo** as its model, in chests and on the ground (`ootrr/ap_model.py`, below).

### The Archipelago model

`ModBuilder._look`: a remote item that is neither an actor of the game nor an OoTRR item (`ap_logic` table; OoTRR's
dungeon keys `OoTRR_SmallKey_*` / `OoTRR_BossKey_*` have no actor: the game's key models) is another game's item, shown with the
pseudo actor `Obj_Archipelago`. `ootrr/ap_model.py` builds it from the player's RomFS when the mod is built (no game
file in the repository): the Claim Check's model (`Item_ClaimCheck`: one shape, one material) renamed to
`Obj_Archipelago` and its mesh replaced by the logo of `tools/make_ap_model.py` (0.42 m tall; stored ready for the
game in `assets/archipelago/logo_mesh.bin`, so building a mod needs no numpy), its four textures
refilled with solid colours (albedo: one stripe per logo colour), the Claim Check's `ModelInfo` (renamed) and
`AnimationParam` (common item animations: spin, get demo; the Claim Check's own pose). **Validated in game**
(2026-12-07, Longshot). Another OoTRR player's dungeon keys get the game's key models (`_look`). Written once per mod:
`Model/Obj_Archipelago.Obj_Archipelago.bfres.zs`, `Tex/Mt_Obj_Archipelago_{Alb,Nrm,Rgh,AO}.bntx.zs`, RESTBL entries
from the Claim Check's (+ the model's growth). Format notes: `docs/FORMATS.md` (BFRES / BNTX). Tests:
`tests/test_ap_model.py` (`OOTRR_ROMFS` set: the built files read back, dictionaries checked against the game's).

Checked on 2026-12-07 with a real output (two OoTRR players, A Short Hike, ChecksFinder): Bob's mod (230 locations
holding other players' items, 102 of other games) built with the RomFS, `tools.verify` 0 errors, texts read back
from the mod. Not played.

## Playing: Archipelago's client

Install the `.apworld` (double-click it, or copy it into Archipelago's `custom_worlds`), then in Archipelago's
Launcher open **Ocarina of Time Remake Client** and connect (`/connect host:port`, your slot name; or the room's
`archipelago://` link). With the connection the server sends the seed's data (`slot_data["apootrr"]`, the
`.apootrr` file's content), and the client (`ootrr.ap_play.play`):

1. finds Longshot: the folder the OoTRR app uses (`%APPDATA%/OoTRR/longshot_app.json`), else the installed one;
   `/longshot <folder>` to choose (`OOTRR_LONGSHOT` for tests);
2. builds the player's mod with Longshot's game files and installs it as the `OoTRR-Archipelago` mod, unless this seed's mod
   is already there (`%APPDATA%/OoTRR/archipelago_installed.json`: OoTRR version, seed, slot, data hash); if
   Longshot runs, it waits for it to close first;
3. switches `OoTRR-Archipelago` on and every other `OoTRR*` mod off in the profile (`ap_play.activate`), then
   starts Longshot with its control pipe (`HOS_CONTROL=1`, `HOS_CONTROL_MEM=rw`);
4. runs the bridge (`tools.mw_longshot`) on the client's connection: `ap_play.ItemsHub` gives it the received
   items as multiworld messages and sends its `LocationChecks` / goal through the client
   (log: `%APPDATA%/OoTRR/archipelago/<seed>_P<slot>.log`).

Commands: `/play` (install if needed, start Longshot and the bridge again), `/rebuild` (build the mod again),
`/longshot [folder]`. The mod builder needs zstandard (and ainb, mmh3), which Archipelago does not ship: the
`.apworld` holds their wheels (`lib/`, Windows, CPython 3.11-3.13), extracted into Archipelago's cache when the
client first builds a mod; elsewhere the client says to build the mod with the OoTRR app and the `.apootrr`.

Checked on 2026-12-07 in Archipelago 0.6.8 (frozen, Python 3.13): the Launcher's client connected (stdin and the
`archipelago://` link), built Alice's and Bob's mods from the slot data into a test Longshot folder (`tools.verify`:
0 errors), skipped the build when installed again, reported a Longshot that cannot start. Not played in Longshot.

## Playing: the bridge on its own

```bash
python -m ootrr.tools.mw_longshot AP_<seed>_P1_Pomme.apootrr --server archipelago.gg:38281 --password PASSWORD
```

The same bridge as OoTRR's own multiworld (`tools.mw_longshot`, Longshot started with `HOS_CONTROL=1` and
`HOS_CONTROL_MEM=rw`): with an `.apootrr` file, `--server` is the Archipelago server (default `localhost:38281`;
`ws://` or `wss://` may be given, else wss is tried first, then ws). `ootrr/ap_client.py` speaks Archipelago's JSON
protocol and gives the bridge the multiworld protocol's messages, so `Bridge` is unchanged:

| Bridge | Archipelago |
|---|---|
| `HELLO` | `Connect` (after `RoomInfo`, whose seed name must be the file's, and the data package), `items_handling` 0b111: every item; the bridge skips the player's own items whose location the game already reported (it gave them itself), so an item sent from the console (`/send_location`, release) is given |
| `WELCOME` | `Connected` (the slot must be the file's) |
| `ERROR` | `ConnectionRefused` (wrong password, name...), another seed or slot |
| `CHECK <location>` | `LocationChecks` |
| `ITEM <index> <from> <actor> <location>` | `ReceivedItems` (index 0: the whole list; a gap: `Sync`); from the server (start inventory, `!getitem`): our own slot |
| `SYNC <count>` | the received items from `<count>` are given to the bridge again |
| `GOAL` | `StatusUpdate` 30: Ganon's final blow (below) |
| `REWARD <actor>` | `Set` of the data storage key `ootrr_rewards_<team>_<slot>` (`update` {actor: true}): a boss reward owned (below) |
| `INFO <text>` | `PrintJSON` (players', items' and locations' names from the data package) |

`ootrr/websocket_client.py` is a small WebSocket client on the standard library (ws and wss, permessage-deflate),
so the desktop app needs no new dependency.

Own items: an Archipelago mod (`slot_patch(..., report_own=True)`: `ap_play`, `tools.mw_mod` with an `.apootrr`)
also raises the saved Int of the locations holding the player's own items where it can (`multiworld._report_own`),
and the bridge watches them too, so the room prints "Pomme found their X (location)" and `!collect` and trackers
see them:
- gift steps (NPCs, scenes, Great Fairies...: `World.gift_edits`): a "set the Int" step before the gift
  (`ModBuilder._own_gift_counters`);
- chests (`multiworld.own_chest_reported`, progressive, bomb and conditional ones included: the `Obj_TBox_A_06` AI
  reads `GetEventName` too): the remote chests' event (`OoTRR_MW_L<rank>`, a copy of the boss key chest script: it
  plays `Dm_SY_Treasurebox`, which adds the chest's item and counts a key of the current dungeon, then raises the
  Int); a key of another dungeon is counted by the same event (`patch["mw_event_keys"]`);
- ground items (freestanding, Gold Skulltulas, pots / crates / grass / rocks: `multiworld.own_ground_reported`): a
  pickup of their own (`ZZ_OoTRR_MW_P<rank>`, `patch.own_pickup`) whose pickup script sets its saved flag
  `OoTRR_Pot_P<rank>` and gives the item, as the pots tracked one by one;
- songs: `HavePlayedEvent.<scene>` (`world.SONG_SCENES`), set by the game when the song's scene plays and by the mod's
  fast_songs stand-ins;
- shop articles: the place's flag `OoTRR.ShopSold.<n>`, set by `DisplayShop` after the purchase as for the per-level
  places (`ModBuilder._shop_sold_flags`, the item bought or the article's name);
- Deku Scrubs: their common script cannot tell which scrub sells the player's own items, so each item they sell has an Int
  (`OoTRR.AP.Scrub<n>`) raised by each purchase (`ScrubBusiness_BuySuccess`); the bridge checks that item's scrubs
  in order (`patch["multiworld"]["groups"]`): two scrubs selling the same item may be reported in the other order.
- chests keeping a story event of their own (`keep`, `multiworld.KEEP_EVENTS`): the event stays; an event of one
  chest (Nabooru's, Ruto's, the Longshot's, Sheik's Serenade) gets a "set the Int" step at the start of its own entry
  point, in its own script (`ModBuilder._keep_event_counters`); an event shared by several chests (Mido's house,
  Dampé's race) gets a renamed copy per chest, whose entry point sets the chest's Int first
  (`ModBuilder._write_keep_copies`, RSDB rows copied from the shared one).
**Verified in the files, to validate in game** (in particular Gold Skulltula tokens given by a pickup of their own,
the shop flags of non-progressive articles, and the copies of Mido's and Dampé's events). A small key on the ground
is given by the chests' key action (`GameSystemActor.EventGetDungeonSmallKey`, counted in the current dungeon); a bow /
slingshot step on the ground by Link's level, the weapon with its small bag. The two ocarina locations: Saria's gift
as a gift, the moat's at the start of `DoorOfTime_GetOcarinaOfTime` (`multiworld.OCARINA_REPORTS`). A chest keeping
its vanilla item whose event is the item's own (`drop`: Kokiri Sword, maps, boss keys) gets the remote event too (the
plain chest animation). Not reported: start items and boss rewards (the boss rewards are not locations). The songs and
ocarinas left in place (vanilla songs, songs shuffled among themselves, Shuffle Ocarinas off) are real checks holding
their item (`multiworld.reported_fixed`), reported as above; Song from Impa is a start location with Skip Child Zelda.
Another location that is not shuffled (Gold Skulltulas off, for instance) is an Archipelago event without an address:
it is no check, so it never shows in the client.

Boss rewards: they are no Archipelago locations (the pre-fill puts them on the bosses, `fixed` in the slot data
says which boss holds which), so the server never learns them, and trackers could not show them. The bridge of an
Archipelago seed (`Bridge(..., rewards=True)`: `ap_client`, `ap_play`; never on OoTRR's own server, which refuses
unknown messages) watches the game's `IsGet.<reward>` Bools (`ap_logic.REWARD_ACTORS`, the flags the runtime graph
already reads, e.g. `IsGet.Item_Medal_Forest`), among the changed values or read at connection and after a loading,
and sends `REWARD <actor>` once per run; the clients write it to the room's data storage
(`ap_logic.reward_packet`: key `ootrr_rewards_<team>_<slot>`, `{actor: true}`). The PopTracker pack of
OOTRR-Tracker watches that key. **Verified by tests** (fake game, fake server), not yet seen in game.

Goal: beating Ganon, i.e. the final blow with the Master Sword (Y) once he is down. That blow runs
`Defeat_Ganon:InsideGanonCastle_Dungeon_BossDie_2`, whose first write is the Bool
`FinalBattleField_DefeatGanonStart` (`mw_longshot.GOAL_FLAG`), before the cutscenes and the credits; the bridge sends
`GOAL` when it changes to true, or when it reads it true at connection or after a loading (beaten while the bridge
was off). The dream world's Ganon rematch (`DreamBossStage:Rematch_Ganon_demo`) sets the same Bool, then clears it:
ignored on the `Banc/DreamWorld` maps. Read in the files, not yet seen in game.

Checked on 2026-12-07: `ArchipelagoServer.exe` hosting a two-OoTRR-players output with a password; two bridges on
fake games found each other's items, received them (`ITEM`, the received counter at 2 each) with the server's
`ItemSend` lines as INFO; a wrong password is refused (`InvalidPassword`). Not played in Longshot.

### DeathLink

Archipelago's `death_link` option (the YAML, off by default) is written to the `.apootrr` / slot data
(`"death_link": true`); the client then connects with the `DeathLink` tag (the bridge on its own: `ap_client.ApSession`;
the Launcher's client: `CommonContext.update_death_link`).

- **Sending** (`mw_longshot.Bridge._watch_life`): Link's life (`life` of Longshot's `oot` events, quarter hearts)
  falls to 0, then either a loading follows (Retry, back to the title) or it stays at 0 for `DEATH_CONFIRM` (12 s):
  the bridge sends `DEATH`, the client a `Bounce` (`"<name> died."`). Back above 0 without a loading (a fairy in a
  bottle) is no death.
- **Receiving**: a `Bounced` with the `DeathLink` tag (not our own: same `time` as the last one sent) becomes
  `DEATH <source> <cause>` for the bridge, which writes the saved Int `OoTRR.MW.DeathRequest` (`mw_items.DEATH_REQUEST`)
  = 1 and calls Navi (D-pad right, as for the pouch items: only on the maps with Navi's way back, outside and the
  dungeons, while Link is free; elsewhere the death waits; first press 1 s after the write). The way back's event
  (`ModBuilder._mw_pouch_actions`) first branches on that Int: 1 -> set it to 0, then
  `Player_Event.EventTriggerHealLife` (Dampé's race's) with `Value` -400 (`mw_items.DEATH_DAMAGE`, quarter hearts):
  a real death, so the game's own game over, or a bottled fairy. The bridge then ignores Link's next
  death for `DEATH_ECHO` (60 s): it is not sent back. A request left at connection is cleared. Already dead when a
  death comes: dropped.
- **[game]** (Longshot v4.0.0, 2026-12-07, multiworld test mod, `Bridge` on the real game with a fake server): a
  received death killed Link 1.5 s later (life 12 -> 0, "Game Over", Try Again reloads the map with full life), not
  sent back; a death the bridge did not ask for was sent once, after Try Again. With a fairy in bottle A
  (`BottleItem` = `Fairy` written through the pipe): the fairy revived Link (life 0, then 12 again 5.6 s later, no
  loading, bottle empty), and no death was sent, for a received death or his own. Tried first and dropped: an
  `EventTransition` to `DmF_SY_GameOver` (the steps of its entry `Start_Delayed`) from the way back's event: the
  event ran (request cleared), nothing happened.
- **[game]** in a real room (archipelago.gg, two OoTRR players on the Launcher's client, 2026-12-07): with 0.30.0 the
  deaths reached the room ~5 minutes late (the bridge behind the game after map changes, see
  `mw_longshot.APPLY_EVERY`); with 0.32.0 (batched scan, `Longshot.get_ints`) deaths and received items arrive at
  once.

## How it works

The .apworld holds the glue (`apworld/ootrr_remake/__init__.py`) and a copy of the logic modules and data
(`ootrr_core/`: `ap_logic`, `world`, `rules`, `search`, `fill`, `settings`, `entrances`, `keys`, `precompleted`,
`starting`, `plando`, `multiworld`, `patch`, `mw_navi`; checked to import without the rest of the package and without
zstandard). The logic reads its JSON files from disk, so a zipped .apworld extracts `ootrr_core` once into
Archipelago's cache (`Utils.cache_path("ootrr_remake", <hash of the content>)`).

- **Names and ids**: `ootrr/data/archipelago.json`. English item names (`item_names`, actor -> name; `canonical`
  when two actors share a name), ids for items and shuffled locations. Ids are only ever added (`--ids`), never
  changed. The steps of a progressive chain share one name ("Progressive Bomb Bag", "Progressive Hookshot"...), which
  `canonical` maps to the chain's first actor; `old_names` still reads the names of rooms made by older versions.
  Location names are the randomizer's. `ap_logic.all_names` lists every shuffled location and item over a
  few settings sets (`NAME_PROBES`); a test checks they all have an id.
- **Settings**: `generate_early` turns the options into settings (`ap_logic.resolve_settings`: starting age and
  spawn point drawn as `ootrr.__main__` does), builds the `World`, then runs the randomizer's own pre-fill
  (`fill.prefill`: dungeon entrances, bosses, boss rewards, songs, dungeon keys, maps and compasses, which stay in their own
  world, as in OoTRR's multiworld), drawn again on a `FillError`.
  With full accessibility the pre-fill is drawn again when it leaves a check out of reach (`fill.prefill_fits`):
  shuffled rewards could put a medallion behind the door that asks for it.
- **Regions**: each region R is "R (child)" and "R (adult)", connected by R's exits with the rule checked for that
  age, and "R", reached from both, which holds R's locations. A location's rule: (adult reached R and the rule holds
  as adult) or (child reached R and it holds as child). "Menu" leads to "Root" at both ages, as `search.State` does.
- **Locations**: shuffled locations have their id; the pre-filled ones get a locked item. Fixed locations whose
  vanilla item the logic uses, and the logic's events, are event locations (no id), except the songs and ocarinas
  (`multiworld.reported_fixed`, not a start location): a real check with its item locked, so the room shows it. Events and fixed locations that
  even every item cannot reach are left out (Archipelago's "full" accessibility asks every location, events
  included).
- **Inventory**: the rules ask `state.has(logic name, n)`; `World.collect` / `remove` keep the randomizer's logic
  counters in Archipelago's inventory under prefixed keys (`ap_logic.apply`, `RuleState`).
- **Other games' items** only go where the game can give them away (`multiworld.remote_kind`: plain chests, gifts,
  ground items); other locations take the player's own items, with the randomizer's placement rules
  (`World.can_place`). `no_progression` locations are excluded locations.

### Time travel is always free

In the remake, the Master Sword only sends Link back to childhood after the Forest Temple; OoTRR's logic then lets
the child use only what he found as child (`search.State`). In Archipelago an item from another world arrives at
any time, so it can only count for the adult. Both ways were tried (2026-12-07, Archipelago 0.6.8, many shuffled
locations):
- an item not placed yet counted for the child too: Archipelago's fill placed it where only the adult goes, and the
  seed was unbeatable (1 seed in 3);
- counted for the adult only (sound): the fill ran out of locations the child reaches without items (5 seeds in 6).
OoTRR's own multiworld retries a failed fill; Archipelago does not. So the APWorld always plays with
`free_time_travel` (the randomizer's default). Making it optional would need the child's items placed in the
player's own world by OoTRR before Archipelago's fill.

## Checks

- `tests/test_archipelago.py`: id table, options, inventory counters equal `World.collect`'s (items taken away
  too), the region model reaches what `search.State` reaches, the build. With `OOTRR_AP_DIR` set to an Archipelago
  install, `GenerateTest` builds and installs the .apworld, generates two OoTRR players with it, and checks the
  result with `multiworld.check`.
- Seen on 2026-12-07 (Archipelago 0.6.8): one player with the defaults or with most shuffles on (songs, rewards, keys
  anywhere, Gold Skulltulas, scrubs, shops, ocarinas, maps, dungeon entrances, pots), 5 seeds each; two OoTRR players;
  two OoTRR players with A Short Hike and ChecksFinder. All generated in about 1 to 2 s; every OoTRR-only result
  passed `fill.check` / `multiworld.check` (beatable, no location out of reach), and no other player's item was in a
  location that cannot give it.

## Colours

Cosmetic colours are each player's own: the mod is built with those of the desktop app's **Colours** tab on that
PC (README, "Colours"). Nothing to put in the room or the YAML.
The `.apworld` carries numpy and astc-encoder-py for Archipelago's own Python (3.13, Windows); a source install
on another Python needs them from pip, else the colours are skipped. Changing the colours rebuilds the mod at the
next connection. Not tried in game in Archipelago yet.
