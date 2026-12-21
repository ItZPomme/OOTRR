# Multiworld (and later coop)

Several players, each in their own game, each with their own seed (their own world, possibly their own settings).
The items of all worlds are shuffled together: a chest of Alice's world may hold Bob's Hookshot. When Alice opens it,
the server sends the Hookshot to Bob's game.

Coop (everyone on the same seed, an item found by one is given to all) comes after, on the same server and protocol.

## Status

| Part | State |
|---|---|
| Shared fill, multiworld file, spoiler (`ootrr/multiworld.py`) | done, unit tests (`tests/test_multiworld.py`) |
| Protocol (`ootrr/mw_protocol.py`) and server (`ootrr/tools/mw_server.py`) | done, unit tests with fake games |
| Per-player mod (`ootrr/tools/mw_mod.py`, `multiworld.slot_patch`) | PC-built mod. Another player's item in a plain chest: placeholder (one per chest, the item's model, "You found Bot's Hookshot!") + chest event raising `OoTRR.MW.L<n>`: **validated in game** (Longshot). In a gift or on the ground (freestanding, Gold Skulltula, pots / crates / grass / rocks): the gift or the pickup script raises `OoTRR.MW.L<n>` instead of adding an item: **validated in game** (Longshot v4.0.0, 2026-12-07: Anju's cuccos, man on the roof, windmill Piece of Heart, a Kakariko pot) |
| Eden: native module client (socket, items given in game) | to do, **nothing validated in game** |
| Longshot: control pipe client (`ootrr/longshot_control.py`) | events, GameData reads, queued writes: **used live** |
| Longshot: PC bridge (`ootrr/tools/mw_longshot.py`, items: `ootrr/mw_items.py`) | **validated in game** (Longshot v3.0.0, 2026-11-20): found chest -> CHECK, 5 received items given and kept after save + reload; Heart Containers and Pieces of Heart through the pouch action: validated 2026-12-10 (see below) |
| Desktop app: Multiworld window (`ootrr/tools/mw_app.py`), room codes (`mw_code.py`), hosting / joining (`mw_session.py`, `upnp.py`) | **partly validated** (2026-11-21): hosting from the window, UPnP opening the port on a home router, code, joining with the code (player data fetched), items received in Longshot; waiting room with each player's settings, then *Install and play* (one PC); to validate: a player on another network |

## Joining with a room code (desktop app)

The app's **Multiworld** button (footer, "+") opens the Multiworld window (`ootrr/tools/mw_app.py`):
- **Host**: your name -> *Open the waiting room*: starts the server inside the app, asks the router to open the
  port by UPnP IGD (or Linux NAT-PMP fallback, `ootrr/upnp.py`) and shows the **room code** to share. The players who join appear in the list
  with their settings (*Remove player* takes one out); *Generate and start* (seed: empty = random) generates the
  multiworld, **each player with their own settings** (the host: the app's), into
  `APPDATA/OoTRR/multiworld/mw_<hash>.json` + spoiler; the code does not change. *Host a file...* serves a
  multiworld generated before (to resume: the same code works, the file keeps the waiting room's id).
- **Join / Play** (also for the host): code -> *Look up*. While the room waits: your name -> *Join with my
  settings* (your app's settings, set before opening the window, sent as a settings string, `ootrr.race`: the same
  OoTRR version as the host is needed; joining again under the same name replaces them); the window then watches
  the room and says when the host has started. Then: your name -> *Install and play*: the app fetches **your
  player's data only** (`GETSLOT`: your world, never the others', no spoiler), builds your mod into Longshot's
  `mods/OoTRR`, starts Longshot with its control endpoint (`HOS_CONTROL=1`, `HOS_CONTROL_MEM=rw`) and runs the
  bridge in the app; the log shows who sent what to whom. On Linux the game binary is started directly and the
  endpoint is a Unix socket in a private temporary directory. On Windows every mod install into a Longshot 4 profile (solo or multiworld) also writes `HOS_CONTROL=1` to the
  profile's `longshot_env.txt` (multiworld: `HOS_CONTROL_MEM=rw` too), so the pipe is open when the game is started
  from Longshot itself. Longshot only for now; Linux multiworld is not yet
  validated in game.
- Waiting room (`tools.mw_server.Lobby`, `mw_session.Host.open_room` / `generate`, `join_room`, `room_state`):
  **validated** with the desktop app on one PC (2026-11-21): the host opened the room, a test player joined with
  other settings, *Generate and start* then *Install and play* worked (mod built, Longshot started).

The code (`ootrr/mw_code.py`, 20 characters, `K7QM-29XD-...`) holds the host's IPv4 address, the port and the room
id (the room hash, or the id of the waiting room the multiworld comes from), with a check character (a typo is caught; I/L/O read as 1/0). The address in it:
1. the router's internet address when UPnP IGD or Linux NAT-PMP opened the port (the app says which protocol answered);
2. otherwise this PC's local address: works on the same network only; for players elsewhere, open the port
   (TCP 38300) on the router by hand and type the internet address, or use a VPN (Tailscale, ZeroTier) and type its
   address (the *Address for the code* field).
Seen on 2026-11-21: UPnP opened the port on the developer's box (a first test from the command line found no
gateway: the SSDP search is now sent on every network interface). The host cannot use the internet-address code
on their own network (the box refused the connection to its own public address, "hairpinning"): the host's app
uses its own server directly, and the window also gives a **local-network code** for players at the host's place. A public relay (always reachable) would remove these cases; not done (needs
hosting).

Command line equivalents: `python -m ootrr.tools.mw_host FILE` (server + code), `python -m ootrr.tools.mw_join CODE
[--player NAME]` (names, or the player data file), then `tools.mw_mod` and `tools.mw_longshot` accept that file
instead of the whole multiworld file (`multiworld.load_slot`).

## Usage (what exists today)

```bash
python -m ootrr.multiworld --players 2 --names Alice,Bob --seed 1234 -o output/mw.json
python -m ootrr.multiworld --config players.json --seed 1234 -o output/mw.json
python -m ootrr.tools.mw_server output/mw.json --port 38300
python -m ootrr.tools.mw_mod output/mw.json --slot 2 --romfs "<profile>" --mod-out "<profile>/mods"   # Longshot 4
python -m ootrr.tools.mw_longshot output/mw.json --slot 2 --server HOST:38300   # Longshot started with HOS_CONTROL=1, HOS_CONTROL_MEM=rw
```

**Bosses** (`shuffle_bosses`): each player who turns it on has their own draw, kept in the multiworld file and in their
player data (`bosses`) and listed in the .txt spoiler. Every player needs a version of OoTRR that knows it. Verified in
the files, not yet played in a multiworld.

**Log of the exchanges** (`ootrr/mw_log.py`): the server writes every exchange to `<file>.log` and sends it to every
game; each bridge writes them to `<file>_p<slot>.log` (`--log` for another path), plus a line when an item has really
been given in its game. Items are named as the game writes them (`ActorMsg/PouchContent`, from Longshot's RomFS or
`--romfs`; actor name otherwise):

```
[2026-11-20 23:42:14] Bot -> Pomme: Deku Shield (Bottom of the Well Lens of Truth Chest)
[2026-11-20 23:42:15] Pomme -> Bot: Din's Fire (Bottom of the Well Red Rupee Chest 2)
[2026-11-20 23:42:31]   given in game: Deku Shield (from Bot, Bottom of the Well Lens of Truth Chest)
```

`players.json`: `{"players": [{"name": "Alice", "settings": {"shuffle_songs": "shuffle"}}, {"name": "Bob"}]}`.
The generator writes the multiworld file (placements of every world, as `[owner, item]` pairs; `owner` = index of
the receiving player, from 0) and a text spoiler next to it (`.txt`). The server keeps its progress in
`<file>.state.json` (written after every change, atomically): it can be stopped and started again.

## Generation

- Per world (`fill.prefill`, the start of the single-world fill, same random draws): fixed locations, shuffled
  rewards and songs, plando, dungeon keys, maps and compasses. **They stay in their own world.**
- Progression of every world: assumed fill over the locations of every world at once. Reachability sweeps every world
  together (`MultiState`): an item found in world A for player B goes into B's inventory.
- **Progressive chains** with a logic item (Hookshot, bow, slingshot, bomb bags, strength, scales; `strict_chains`):
  in chests, gifts, ground pickups and shuffled Deku Scrub sales, where the PC-built mod gives the next step
  (GAME_KNOWLEDGE, "Progressive ground items" and "Progressive Deku Scrub sales"). Copies of a chain may be split
  between worlds: own supported locations and the bridge all give the next step (`patch.progressive_chains` with
  `progressive_remote`). The
  game's pouch count reads `PouchData.<item>.StockNum` (decompiled, main 0x17a580), which the bridge writes.
  **Verified in the files and by tests** (chain classification and chest, gift and received-copy ordering);
  scrub sale flow changes are not yet validated in game. `multiworld.fixed_chains` remains for any chain with an
  unsupported source. A multiworld in progress: reinstall the mod (*Install and play*);
  the multiworld file keeps the version that made it, so its hash does not change with an update.
- Items placed in random order with one sweep each (as Archipelago does). The single-world order (fewest possible
  locations first) costs one sweep per remaining item per step: N^3 with N players, minutes for 4.
  Measured: 0.2 s for 2 players, 1.3 s for 4, ~6 s for 8 (default settings).
- **Child / adult**: in this remake Link only goes back to child after the Forest Medallion, so the logic only lets
  the child use items found as child (`search.State`). A received item comes whenever the other player finds it,
  whatever the receiver's age: it counts **for the receiver's adult only** (both ages once he can go back). Sound but
  conservative.
- Not supported yet: plando, `logic = none`. Up to 16 players.
- The native in-game generator is not involved: a multiworld is always generated on the PC.

## Hints

With `hints=items` in a player's settings, the host computes that player's hints over every world
(`multiworld.player_hints`) and puts them in the player's data (`SlotData.hints`, read back by older and newer
versions alike: a host without it gives no hints): a joiner does not know the other worlds' placements, only these
hints. A hint about an item placed in another world names that world's player ("They say that the Hookshot can be
found in Bot's world, in the Fire Temple."). See `ootrr/hints.py`. Verified in the files, not validated in game.

## Protocol

TCP, one message per line, UTF-8, tab-separated fields (location names hold spaces); see the docstring of
`ootrr/mw_protocol.py`. Port 38300 by default.

- The game says `HELLO 1 <room hash> <slot>`; the server checks the hash (the game must run this multiworld's seed),
  answers `WELCOME`.
- The game sends `CHECK <location>` when it finds a location of its world (any location: the server knows which
  items belong to others; sending all of them also lets a tracker follow the game later).
- Received items are numbered per player (`ITEM <index> <from> <item> <location>`). The game saves how many it has
  applied (GameData integer, saved with the game) and sends `SYNC <count>` after connecting and after applying items:
  the server sends again everything from `<count>`. A lost connection, a crash or a reloaded save never loses or
  duplicates an item (an index already applied is ignored).
- `GOAL` when the player beats the game: the server sends the items of that world that the other players still need
  ("release"; `--no-release` keeps them).
- A game reconnecting as the same player replaces its old connection.

## Game side

What the games need, the same for Eden and Longshot:
1. **A location holding another player's item** gives nothing to our player. Shown item: the real item model (all
   worlds are this game), text "<item> for <player>" if possible.
2. **Sending**: when such a location (or any location) is found, `CHECK` to the server.
3. **Receiving**: items arrive at any time, from another thread; they must be given **on the game thread**, at a safe
   moment (not during a cutscene, a menu or a loading), with the usual adjustments (`ingame::AdjustItem`:
   progressive items, ocarinas, bombs without a bag, rupees to the wallet, heart containers).
4. **Saved counter** of applied items (`OoTRR.MW.Received`, saved integer) and the connection settings (address,
   slot) in the save.

### Eden (and its forks): native module

- `nn::socket` is exported by the **sdk** module (446 symbols, verified in the files: `Socket`, `Connect`, `Send`,
  `Recv`, `Poll`, `GetAddrInfo`, `InetPton`...) and the game already initializes it (`main` imports
  `nn::socket::Initialize(Config)` and `IsInitialized`): our module imports them by name like `nn::swkbd`.
  Eden passes guest sockets to the host network (same approach as Super Mario Odyssey Online, exlaunch). **To
  validate in game**: connecting to 127.0.0.1 and to a LAN address from Eden.
- A network thread (like `rando/coords.cpp`) connects, reads and queues the items; a hook called every frame on the
  game thread gives them (the hook is still to be found: a node or update function run each frame in play).
- Placement of a multiworld: the module receives its world's table instead of generating it (from the mod files, or
  sent by the server after `WELCOME`); remote items: tokens whose `PouchAdd` gives nothing and sends `CHECK`.
- Address and slot: menu row + virtual keyboard (`rando/keyboard.cpp`).

### Longshot: no native code

Longshot is a static recompilation of the game (`hos` layer, log `logs/longshot_log.txt`): it loads **RomFS mods
only** (`mods/<name>/romfs`, no exefs / subsdk) and does **not** implement `nn::socket` (its log:
`unimplemented import _ZN2nn6socket10InitializeERKNS0_6ConfigE`). The game itself cannot reach the server there.

**But Longshot has a control endpoint** (found in the strings of `bin/longshot.exe`, then used live on 2026-11-17,
Longshot v3.0.0-rc.6, a save in play in Goron City): started with `HOS_CONTROL=<name>` (environment, or
`longshot_env.txt`, which only takes `HOS_` / `LONGSHOT_` switches: in its folder for Longshot 3, in the profile
folder `profiles/<name>/longshot_env.txt` for Longshot 4, seen in game 2026-12-07 with v4.0.0), it serves a JSON API on
`\\.\pipe\<name>` on Windows, or a Unix-domain socket at the specified path on Linux, no TCP. Linux requires a
private socket directory owned by the user. `HOS_CONTROL_MEM=ro` / `rw` opens guest memory reads / writes
(Longshot warns that writes can corrupt the game: throwaway save). Client: `ootrr/longshot_control.py` (its
docstring has the details), `python -m ootrr.longshot_control PlayerStatus.MaxLife`.

Verified live:
- `status`, `subscribe`, `mem_read` work. Commands also include press / stick / sequence (input), saves, teleport,
  wait, option_get / option_set, mem_write, mem_read_many, quit, relaunch.
- **Same code as Eden**: `.longshot_exefs/main` is build E0F3CCFA, and main is loaded at guest **0x80020000** (rtld
  at 0x80000000) with the same bytes as `output/native/main.bin`: every offset of the native module applies.
- **Watching the game without memory access**: `subscribe {events: ["oot"], flags: [names], changes: true}` sends, in
  play, every N frames: map, position, age, life, rupees, the watched GameData values **by name** (up to 64), and every
  changed Bool / Int / Enum / UInt value by hash. That is enough to detect found locations (a flag per location set
  by the mod, matched by its hash).
- **Reading any GameData Int / Bool from the PC**: the lookups of the game's `GetInt` (0x163d20) and `GetBool`
  (0x3744460), decompiled and re-implemented over `mem_read`: values equal to those of the event stream.

The **PC bridge** (`ootrr/tools/mw_longshot.py`): Longshot pipe <-> multiworld server.
- **Found locations**: another player's item may go into a plain chest, a gift or a ground location
  (`multiworld.remote_kind`; a shop or a Deku Scrub too, see below; never the ocarina scenes, nor a chest that keeps
  its own event or is conditional). With default settings: 88 + 9 plain chests, 43 gifts and 24 freestanding items and boss hearts;
  shuffled Gold Skulltulas and pots add theirs (a 2-player test seed with both: ~395 locations of one world held the
  other's items). The ground and gift limits on items (`World.can_place`) do not apply to another player's item,
  which is never given there; only "no progression here" does (`multiworld._accepts`).
- **Shops and Deku Scrubs** (**verified by tests only, to validate in game**): the article / the scrub sells the
  location's key `ZZ_OoTRR_MW_A<rank>` (as the chests': never put in the pouch), with the owner's item model and texts
  ("Bob's Hookshot"). A shop place reports by its "sold" flag `OoTRR.ShopSold.<n>` (the price then becomes unpayable);
  a scrub by `OoTRR.MW.L<rank>`, raised on `ScrubBusiness_BuySuccess`. Each scrub has its own key, so it is known
  which one sold. Unknown until tried: whether the game lets Link buy a `NotPushToPouch` item (the pouch check of
  `DisplayShop` / the scrub's sale) and how the get demo plays.
- **Plain chests** (validated in game, 2026-11-20): the chest gives its own copy of `Obj_MiniGame_SmallKey` ("door key", not put in the pouch),
  `ZZ_OoTRR_MW_A<rank>` (`multiworld.remote_actor`; the `ZZ_` prefix keeps the PouchActorInfo rows after every vanilla one, see GAME_KNOWLEDGE "Rows added to PouchActorInfo", `ModBuilder._write_mw_actors`), whose get texts name the owner:
  "You found Bot's Purple Rupee!" / "It is on its way to Bot's game." (`_mw_texts`, English in every language,
  the item's name as the game writes it; **validated in game**, Longshot, 2026-11-21), and the model of the owner's
  item (`_use_item_model`, rupees included; Link holds Bot's Hookshot: **validated in game**, 2026-11-21; a rupee's
  model not seen in game yet). Its `GetEventName` runs
  a copy of the boss key chest script whose added action is "`OoTRR.MW.L<rank>` + 1" (saved Int,
  `ModBuilder._write_key_flows`). The bridge sees the Int in the `changed` values of the `oot` events -> `CHECK`;
  at connection and after each loading it reads every watched Int again.
- **Gifts** (**validated in game**, Longshot v4.0.0, 2026-12-07: `Kak Anju as Child`, `Kak Man on Roof`: text box "You found Bot's Red Rupee!", nothing given, CHECK sent): every changed gift of a PC-built mod is
  already a silent one-step gift (`ModBuilder._progressive_gift`: no get window, a text box or Navi's balloon after
  the script). A gift holding another player's item names its key `ZZ_OoTRR_MW_A<rank>` as its step
  (`multiworld._remote_gifts`): the gift writes `OoTRR.MW.L<rank>` = 1 instead of the pouch add, then the usual
  "You got X!" box says "You found Bob's Hookshot!". The scene's own item display is skipped as for any changed gift.
  A gift that tells "already given" from its vanilla item (Great Fairies, `IsGet.<item>`) can be repeated: the
  Int is only set to 1 again.
- **Ground items** (**validated in game**, Longshot v4.0.0, 2026-12-07: `Kak Windmill Freestanding PoH` with Navi's "You found Bot's Green Rupee!", nothing given; `Kak Pot 11` and `KF Pot 2`-`6` sent, the pots then empty; Gold Skulltula drops `Kak GS 3`, `Kak GS 6`, `HC GS 1`, `HC GS 2`): a freestanding item, a Gold
  Skulltula drop or a shuffled pot / crate / grass / rock holding another player's item drops a pickup of its own,
  `ZZ_OoTRR_MW_P<rank>` (`patch.remote_pickup`: the placeholder's pouch row, the owner's item's look; named to sort
  after the vanilla PouchActorInfo rows). The pickup script (`Dm_SY_Get`, the pots' path of `_ground_pre_add`) knows
  it by name, sets its own saved flag `OoTRR_Pot_P<rank>` (a pot then shows as emptied), writes
  `OoTRR.MW.L<rank>` = 1, Navi says "You found Bob's Hookshot!" and the pickup goes away: nothing is added.
- **Gold Skulltula drops** (solo and multiworld, `patch.skulltula_changes`) are copies of the token
  `Obj_Token_Gold` (`patch.TOKEN_BASE`: its AI, physics and attention) with the item's look, plus `DefaultAutoGet` in
  a PouchContentParam of their own: they float as a token and are taken on contact, and Navi names the owner
  **[game]** (Longshot v4.0.0, 2026-12-07, HC GS 2). Before: a Heart Container's copy fell like a recovery heart and
  needed the action button (Navi silent then); the token's physics alone made the drop fall through the floor. The
  Market guard house Skulltula dropped nothing with shuffled pots: a map handles at most about 40 different drops
  (GAME_KNOWLEDGE, "Drop limit per map"; breakables are hidden in the app until fully tested).
  A small key dropped by a Skulltula (`key_locations = ground`) now also comes from the token copy: not tested.
- **Navi's balloons for these**: one per (owner, item), not per location (`ModBuilder._balloon_key`): with shuffled
  pots, hundreds of locations may hold the others' items, more than the 271 free balloon numbers (test seed: 43
  balloons for 346 gift and ground locations).
- **A copied chest script must be renamed**: with its template's name (`ForestTemple_Gimmick`, the file and
  flowchart names inside the `.bfevfl`) the chest never opened, no error; renamed (`replace_strings`), it opens and
  runs **[game]**. Same code for the small / boss keys of another dungeon (`keys.py`), which had never been tested:
  they should now work too (to validate).
- **Received items** (`mw_items.ItemGiver`): queued GameData writes, given when Link is in play (no scene, no
  loading), counted in the saved Int `OoTRR.MW.Received` (`SYNC`). Validated **[game]**: Hookshot, progressive bomb
  bag (Large -> Small) + 20 bombs, Bow + small quiver + 30 arrows, rupees, all kept after save + reload.
  The bridge now also ensures the Bow's small quiver is present if a larger quiver arrived first (unit-tested;
  **to validate in game**).
  - **Only queued writes count**: writing a value's entry directly (+0x1c, even with its +0x0c "written" flag) is
    shown for a while but lost after save + reload, and leaves a stale entry (the rupees and the pouch live in other
    objects, which only queued writes reach).
  - **The queue append must be atomic**: the game queues its own writes every frame (`PlayerStatus.Life` / `MaxLife`
    sit in the Int queue), so an entry and a count written in two frames lost writes (seen: rupees, a Piece of
    Heart). Pipelined requests are served within one frame (six reads, one frame number): `Longshot._queue` sends
    read count / write entry / write the count's two low bytes / read back in one batch and checks them.
  - **Ammunition needs its own flag**: 20 bombs written with the bag stayed invisible until `IsGet.Item_Bomb` was set
    (the real bomb bag chest sets it, hash 0x2bb00768) **[game]**.
  - **Heart Containers and Pieces of Heart** (reported 2026-12-10: the fourth piece gave no life). Written, they do
    not work: `PlayerStatus.MaxLife` + 4 plays the sound but goes back to 12: the game
    rewrites `Life` / `MaxLife` into GameData from Link's data every frame. Both are now given by the game's own pouch
    action (`mw_items.POUCH_ACTIONS`, the last two codes, as the bags: the game's add raises the maximum itself, as in
    the chests and the bosses' scripts) **[game]** (Longshot v4.1.0, 2026-12-10: 2 containers and 5 pieces received, MaxLife 12 -> 24 = 6 hearts, piece
    counter 1, kept; the HUD gauge and an age change not checked); the writes below stay the fallback when the
    game never answers. The native module's note says max life
    is recomputed at an age change; there is no Heart Container counter (`PouchData.Obj_Heart_Container.StockNum`
    does not exist). To find.
  - **Items logged "nothing given"** (seen in game, 2026-11-24: Deku Shield, bottle), now written as the game does,
    **verified in the files, to validate in game**: shields (`TBox_Shield_*` counted as `Weapon_Shield_*`); bottles (no
    counter: first slot `PlayerStatus.AssignableItem.BottleInfo.Bottle<A-E>` whose `IsValid` is false, content in its
    Enum `BottleItem`, as `PouchAdd` 0x110d570 does; first use of the Enum write queue); songs (`IsGet.Item_Melody_*`
    only, no counter); Ruto's letter also sets `Get_StoneOfWater_GetRutoLetter` (the quest step itself is not
    advanced: reading the letter should do it). Magic jars still give nothing.
  - **Bags** (2026-12-07): a Large Bomb Bag received without a bag showed 40 white bombs (not the full-bag green)
    and the first bomb used emptied the bag **[game]**. The bag in use is the String64 GameData
    `CurrentExpansionActor_<MaxNumGameData>` (`Bomb`, `Arrow`, `DekuSeed`, `DekuNut`, `DekuStick`, `Rupee`; the bare
    actor name, e.g. `Item_BombBag_Medium` in a save), which sets the maximum; IsGet / StockNum writes leave it
    empty, and Longshot's pipe has no String64 write. Every bag (bomb bags, bow + small quiver, quivers, slingshot +
    small seed bag, seed / nut / stick bags, wallets) now goes through the game's pouch action, like the Gauntlets
    and ocarinas. A bow or slingshot received after a bigger quiver / seed bag is still written (the action would put
    the small one back). 20 pouch actions: two request Ints (`OoTRR.MW.PouchActionRequest` codes 1-15,
    `...Request2` codes 16-30 as 1-15), one Int branch each (16 cases at most). If the game never runs the action, the
    fallback write also empties the smaller bags' StockNum. **Verified in the files, to validate in game.**
  - **Scales** (2026-12-20): a received scale written to GameData was owned but not equipped **[game]**. Both scales are
    now pouch actions, given by the grant mod (the Silver Scale given so arrives equipped, 2026-12-15) or by the
    dispatcher (26 actions; not validated in game by that route). The bridge and the installed mod must match:
    reinstall the multiworld mod.
  - **Received items and derived values** (2026-11-25, **to validate in game**): strength, magic and double defense also
    write what the game derives (`PlayerStatus.LiftGrade`, `MPMax` / `MP`, an unnamed Bool); the first magic upgrade
    received is the single magic; rupees stop at the wallet's limit (200 / 500 / 1000).
  - **Reported; test dispatcher implemented, not validated in game**: Silver Gauntlets received as adult appeared in
    the inventory but did not let Link lift silver blocks; a received ocarina was not assigned to a D-pad button,
    including after saving and reloading. The Multiworld build now defers the Goron/Silver/Gold Gauntlets and both
    ocarinas to a registered EventFlow, which calls `PouchSystemActor.EventTriggerAddOrRemovePouchContent`; the
    Longshot bridge counts each item only after the EventFlow's saved acknowledgement. The generated event and mod
    were verified from the files. The ocarina's D-pad assignment is fixed **[validated in game, 2026-11-30]** (the
    action now runs when Navi is called, see below); the Goron Bracelet given so works (2026-11-30); the Silver
    Gauntlets as adult still need an in-game test.
  - An item logged "nothing given" is counted as received: it is not sent again unless an older save is loaded.
  - Not seen in game yet: Pieces of Heart (same problem expected), seeds with the Slingshot
    (`PouchData.Item_DekuSeed.StockNum` exists, not filled yet), swords, magic. No get-item window: the bridge prints
    the received item.
  - **Navi says it** ("You received Hookshot from Bob!", two lines when long; `ootrr/mw_navi.py`, GAME_KNOWLEDGE "Navi's
    balloons"): **validated in game** (Longshot v3.2.0, 2026-11-25, server + bridge + bots, 4 players): own line for
    each item, several items one after the other, progressive step really given, during a fight. The mod holds one
    balloon per (sender, item) pair (`incoming` in the player's data: pairs without locations; 40 to 70 for 2 to 4
    players, 271 at most) and one "a gift from Bob" per sender. The bridge resets the balloon's played flag, asks for
    it, waits for the flag, asks again every 8 s (8 times); at most 20 waiting. Not said: a mod built before (its saved
    Int `OoTRR.MW.Navi.<hash>` is missing: reinstall with *Install and play*) or a host whose version does not give
    `incoming`. Asked during a loading: said once the bridge has read the chests again (about 15 s).
- `GOAL`: sent on Ganon's final blow (the Bool `FinalBattleField_DefeatGanonStart`, `mw_longshot.GOAL_FLAG`; read in
  the files, not yet seen in game).
- The pipe and its JSON may change with Longshot versions (seen: rc.6 -> v3.0.0 kept them); the bridge warns when
  `status` is not `"protocol": 1`. Longshot 3 installed to `Games/Longshot/<channel>/<version>`; Longshot 4 uses
  profiles (`%LOCALAPPDATA%\Longshot\data\profiles\default`) and starts the game with
  `versions/<id>/Longshot.exe play --profile <profile>` (see `ootrr/longshot_profile.py`; HOS_CONTROL through that
  command not yet checked in game).

#### Received items given by Longshot's own grant (2026-12-15) — `ootrr-grant` mod

The Navi route above has a flaw: it needs a press at a moment Link is free, and it misbehaved during fights. Longshot's
mod API has `items.grant(item, {count})` (`longshot/items`): it queues the item and gives it through the game's own pouch
action at the next frame where the game can take one (in play, not in a cutscene, not loading), the queue is kept on the PC.
**Validated in game** (Longshot 4, 2026-12-15, a throwaway test mod, adult Link in Kakariko): the Fairy Ocarina, Ocarina of
Time, Goron / Silver / Gold Gauntlets and Silver Scale arrived **equipped** (D-pad / equipment), the Zora Tunic (`Armor_Adult_Zora`) was
added (`IsGet` = 1, not seen on screen), bags too: `Item_BulletBag_Small` brought **30 seeds**, `Item_Quiver_Large` 50 arrows.
Not what one might expect: `Item_Range_SlingShot` alone gave no seed bag (grant the bag after it, as `POUCH_ACTIONS` lists);
a grant of ammunition alone (`Item_DekuSeed`, `Item_Arrow_Normal`) settles `given` and changes nothing; a quiver is not a bow.
Longshot refuses our own GameData names in a mod (`UnknownNameError` for `OoTRR.MW.*`), so the mod makes flags of its own:
- `ootrr/data/longshot_mod/ootrr-grant/` is a script mod: `mod.toml`, `src/content.ts` (its content module, run while the game starts:
  four Int flags `Req`, `Seq`, `Code`, `Ack` added to the game's own flag list with `content.flag`), `src/main.ts`, `grants.json` (the
  items it gives: code = 1 + index). `build_mod` copies it to `<profile>/mods/ootrr-grant` for a multiworld / Archipelago patch, only the
  files that changed, and switches it on with its permissions granted in `profile.json` (`longshot_profile.install_grant_mod`; the id is
  lower case so `enable_mod` leaves it on). Granted at the game's prompt instead, the permissions come after the content stage: the flags
  only exist from the next start [game, 2026-12-15].
- Longshot names a mod's flags `M` + FNV-1a (32 bits) of the mod id + `.` + id (`local/ootrr-flagtest` -> `Mc586548a.Req`, seen in its
  log); `longshot_profile.grant_flag` makes the name. They are real GameData: the control pipe finds and writes them like ours, and they
  are **not saved** (they live while the game runs).
- The bridge (`Bridge._grant_step`) asks for one actor at a time: `Code`, `Seq` (received index * 4 + part + 1), then `Req` (a new number per
  request, counted on from the running game's). The mod, in play only (`game.flags.set` refuses outside play) and while none of its grants
  waits (`items.pending()`), writes `Ack = Req` and grants it, or `Ack = -Req` without a grant (the bridge then logs "already in this
  save, not given again", no Navi balloon) when its save already had that `Seq` (`storage.save` `done`, rolled back
  with the save: after an older save is loaded the bridge asks again from the received counter, and a part given just before the save is
  not given twice). The item is counted received once every part was taken. If the flags are not in the game (the mod did not start),
  the Navi route is used, as without the mod (Eden, older installs).
- **Why not a file.** A first version (2026-12-15) wrote the requests into an `inbox.json` in the mod's folder. Longshot reloads a mod each
  time one of its files changes, and **gives again every grant made since the last save each time the mod reloads** (`items: a save was
  loaded: N grant(s) ... will be given again`, logged right after `reloading (its files changed)`). Harmless for tools and bags, not for
  hearts: four Pieces of Heart sent one at a time gave 2 pieces and 24 `MaxLife` instead of 0 and 16. A grant `key` does not stop it; a
  leading dot or a junction in the mod folder is refused by `files.json`. Through the flags, the same four pieces gave exactly one heart
  (12 -> 16 `MaxLife`, pieces back to 0), acknowledged in 0.07-0.4 s, no reload [game, 2026-12-15].
- **Longshot's replay is not what its docs say.** The docs: a grant given since the last save is given again when a save is loaded. Seen:
  a Piece of Heart granted after a save, that save loaded from the file select: **not** given again (no log line), the piece was lost;
  but given again when the mod restarts, and at the first save loaded after the game starts (grants of an earlier session went into a
  new game). So the bridge does not count on it: the received counter in the save says what to ask for again.
- **Longshot's own replays are noted, not given twice.** After a quit without saving, the first load replays the grants made since the
  save, and the bridge asks for them again (the save's counter lacks them). The `granted` event does not report hearts, so the mod
  cannot see what Longshot gives; but those are its latest grants. The mod keeps `log` (storage.global: `Room` and `Seq` of each grant
  it makes); grants waiting in Longshot's queue that it did not ask for itself (`items.pending()` minus its own) are the last ones of
  `log`, noted in `replayed` (storage.save), and their requests are answered without a grant. The bridge writes `Room` (31 bits of the
  room hash, `longshot_profile.grant_room`) with each request so another room's grants are never taken for this one's.
  [game, 2026-12-15] new game saved, six items received (a Piece of Heart among them), the game killed, the save loaded: `Longshot gives
  7 grant(s) again: #1 #5 #6 #9 #13 #17 #21`, the six repeated requests answered "already given in this save", the piece still 1.
  Again with `Ack = -Req` (same day): the bridge logged "already in this save, not given again" for the six, no balloon.
- **A mod restarted in the middle of a game** (its files changed, the mods menu): Longshot undoes the mod's unsaved writes (its `Ack`)
  and gives all its grants since the last save again, at each restart (its log: "a save was loaded: N grant(s) … given again"; see
  `mod_stopped` and `items_apply` in Longshot's sources). Tools and bags given again change nothing; hearts count again. None can be
  taken back: `items.remove` takes no container and took no piece, `PlayerStatus.MaxLife` is on Longshot's deny list for mods, and a
  queued write of it over the pipe changes nothing. So the mod, seeing at its first look a save in play with grants already
  waiting, counts the hearts among its last grants (`log` keeps each one's item) as owed (`heartDebt` in `storage.save`, in pieces:
  1 a piece, 4 a container), and the next hearts received pay it: not given, or a container given as the pieces it still adds. Link
  keeps the extra hearts until then. [game, 2026-12-15: 4 pieces (the 4th made a heart) and 2 containers given again by a restart,
  +3 hearts; 12 pieces owed, the next 3 containers not given, the piece after them given]
**Validated in game 2026-12-15**, real room (local server, a bot as the other player), the bridge and the mod through the flags: Goron
Bracelet, Slingshot with its bag (30 seeds), wallet, bomb bag, Silver Gauntlets and a Piece of Heart (exactly 1) arrived with no button
pressed, no mod reload; the game's autosave from before them loaded from the file select: all six given again, once (piece still 1).
Earlier, through the file version: the Slingshot arrived during a fight, Navi normal. Silver Gauntlets granted through the flags (after
the Goron Bracelet) to an adult save with no gauntlets: the silver rock of the Goron City maze lifted [game, 2026-12-15].

#### Tried and removed: received items given by a game scene (2026-11-20)

To get the chest's get-item animation, received items were given by a scene of our own: the bridge wrote the item's
number into a mailbox Int, a node added to Link's walk AI (`OneShotEventMemberRequestEventByEventName`, copied
from `EventProxyRequestActor`) requested an event, and the event gave the item with the game's pouch action
`EventTriggerAddOrRemovePouchContent` (Longshot v3.0.0). What was learnt (see also GAME_KNOWLEDGE, pitfalls):
- the request works, but only when Link **starts walking** (the walk module is entered); each run hides the HUD and
  stops Link for an instant, and an item the scene cannot give (a chest bundle such as `TBox_DekuNutBundle`) made it
  start again at every step;
- the get window (`GetPouchContent:GetPouchContentByActorName`) blocked inside the call (softlock) whatever the
  steps before it, the kind of event row or its `SubFlowList`; `IsGetEvent` = true on the pouch action showed nothing;
- GameData written inside a scene is queued too: a branch right after it reads the old value.
No animation came out of it and the scene disturbed play, so it was removed (user's decision): received items are
given by GameData writes (`mw_items.ItemGiver`), invisible in game, and the logs say what was received.

The same pipe-and-memory approach cannot drive Eden (no such pipe), so Eden keeps the native client.

The current pouch-action dispatcher (ocarinas, strength) goes through Navi: when the bridge has such an item, it
writes the item's code to `OoTRR.MW.PouchActionRequest` and calls Navi itself: pipe `press` D-pad right, on
the maps that have a way back (`mw_longshot.navi_maps`) while Link is free, again every 10 s (**[validated in game]**,
Longshot v3.2.0, 2026-11-30: Fairy Ocarina given 5 s after it arrived, nothing pressed by the player; Silver Gauntlets
received without strength given as the Goron Bracelet 1 s after, reported working; elsewhere the player presses it). Each entry of
the way back's script (`OoTRR_Return`, see GAME_KNOWLEDGE "Way back") first branches on that Int: 0 -> the usual
question; a code -> clear the request, `PouchSystemActor.EventTriggerAddOrRemovePouchContent` as Saria's scene does
(no get window), then `OoTRR.MW.PouchActionAck` = the code. The bridge does not advance `OoTRR.MW.Received` before
the acknowledgement, and falls back to GameData writes after 5 minutes (an ocarina given so cannot be equipped).
**Fight / busy state (2026-12-15, reported: Navi buggy for ~5 minutes after an item arrived in a fight; the 5 minutes
are `POUCH_ACTION_TIMEOUT`, **verified in the files**, the exact in-game cause is **not reproduced**).** The request Int
used to be written at once and left set up to 5 minutes, D-pad right pressed every 10 s whatever Link was doing. Now the
bridge writes it only when Link took no damage for `CALM_AFTER` (20 s; no combat flag is known, damage is the proxy),
takes it back as soon as he is hit again, and after its own press gives the call `ATTEMPT_WINDOW` (5 s): if the item is
not given, it writes 0 and waits `ATTEMPT_BACKOFF` (15 s) before the next try. Off the way-back maps the request stays
written while calm (the player presses). The DeathLink request (`_apply_death`) is not gated this way. To test in game:
receive an ocarina / bag during a fight, check Navi stays normal and the item arrives some seconds after the fight.
Fairy Ocarina received this way: on the D-pad, Navi asks nothing **[validated in game]** (Longshot v3.2.0,
2026-11-30, acknowledged 12 s after the prompt); not tested yet: save + reload, the Ocarina of Time, Gauntlets.
Tried before (Longshot, 2026-11-29/30): the request in Link's root AI never fired (an
added selector there is only evaluated on the first frame); in his walk module the event file loaded and the HUD
flashed, but the event never ran, as a copy of the moat scene `Dm_MelodyGet_Time` and of `WarpEvent` alike.

## Coop (after the multiworld)

Same server, a room kind "coop": every player runs the same seed; a location found by one player gives its item to
all the others and is marked found for everyone (`CHECKED <location>`, new message), so that opening it again gives
nothing.

## Colours

Cosmetic colours are each player's own: the mod is built with those of the desktop app's **Colours** tab on that
PC (README, "Colours"). Nothing to put in the room or the YAML.
`tools.mw_mod` also takes `--color PART=#RRGGBB`. Not tried in game in a multiworld yet.
