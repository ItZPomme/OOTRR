# Archipelago

Goal: play OoTRR in an [Archipelago](https://archipelago.gg) multiworld, with any other game. It takes three
pieces, the same as OoTRR's own multiworld (`MULTIWORLD.md`), but with Archipelago's generator, server and protocol:

| Piece | State |
|---|---|
| **APWorld**: OoTRR's logic in Archipelago's generator (`apworld/ootrr_remake/`, `ootrr/ap_logic.py`, `tools/build_apworld.py`) | done: generates with Archipelago 0.6.8, alone and with other games; **verified by tests and by OoTRR's own checkers**, not played |
| **Mod from Archipelago's output** (`.apootrr` -> the player's mod): other games' items shown with the Archipelago model, "You found Bob's Grappling Hook!" | to do (the multiworld's `slot_patch` / `mw_remote` path, with names instead of OoTRR items; model: ROADMAP "Archipelago item model") |
| **Client**: the Longshot bridge (`tools/mw_longshot.Bridge`) talking to an Archipelago server (websocket: `Connect`, `LocationChecks`, `ReceivedItems`, `Sync`, `StatusUpdate` for the goal) | to do |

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

The options are the randomizer's settings (`settings.SETTINGS`, same names and values; descriptions from there),
except those in `ap_logic.NOT_OPTIONS`: `logic` (always glitchless), `accessibility` (Archipelago's own:
full -> all, minimal -> beatable), `free_time_travel` (always on, see below), `precompleted_dungeons` and `hints`
(not supported in a multiworld yet), and the internal ones. Archipelago's own options (`start_inventory`,
`local_items`, `exclude_locations`...) work as for any game.

Output: Archipelago's zip holds a `<seed>_P<n>_<name>.apootrr` per OoTRR player (JSON): the resolved settings and
seed, dungeon entrances, the fixed placements, and every shuffled location: `{"item": actor}` for the player's own
items, `{"player", "item", "game", "classification"}` for another player's. `fill_slot_data` gives the client the
version, settings, seed and entrances.

## How it works

The .apworld holds the glue (`apworld/ootrr_remake/__init__.py`) and a copy of the logic modules and data
(`ootrr_core/`: `ap_logic`, `world`, `rules`, `search`, `fill`, `settings`, `entrances`, `keys`, `precompleted`,
`starting`, `plando`, `multiworld`, `patch`, `mw_navi`; checked to import without the rest of the package and without
zstandard). The logic reads its JSON files from disk, so a zipped .apworld extracts `ootrr_core` once into
Archipelago's cache (`Utils.cache_path("ootrr_remake", <hash of the content>)`).

- **Names and ids**: `ootrr/data/archipelago.json`. English item names (`item_names`, actor -> name; `canonical`
  when two actors share a name), ids for items and shuffled locations. Ids are only ever added (`--ids`), never
  changed. Location names are the randomizer's. `ap_logic.all_names` lists every shuffled location and item over a
  few settings sets (`NAME_PROBES`); a test checks they all have an id.
- **Settings**: `generate_early` turns the options into settings (`ap_logic.resolve_settings`: starting age and
  spawn point drawn as `ootrr.__main__` does), builds the `World`, then runs the randomizer's own pre-fill
  (`fill.prefill`: dungeon entrances, boss rewards, songs, dungeon keys, maps and compasses, which stay in their own
  world, as in OoTRR's multiworld), drawn again on a `FillError`.
- **Regions**: each region R is "R (child)" and "R (adult)", connected by R's exits with the rule checked for that
  age, and "R", reached from both, which holds R's locations. A location's rule: (adult reached R and the rule holds
  as adult) or (child reached R and it holds as child). "Menu" leads to "Root" at both ages, as `search.State` does.
- **Locations**: shuffled locations have their id; the pre-filled ones get a locked item. Fixed locations whose
  vanilla item the logic uses, and the logic's events, are event locations (no id). Events and fixed locations that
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
