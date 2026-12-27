"""Settings as the desktop app shows them: pages, titles, captions and value labels.

One table for both front-ends: titles, captions and value labels come from the in-game menu texts
(`ingame_menu.TEXTS_EN`), so a setting reads the same in the app and in the native menu. This module only adds
the app's page layout, the texts of the settings the native menu has no row for, and which settings a PC-built mod
cannot apply (`NATIVE_ONLY`). `tests/test_settings_ui.py` checks that every setting has exactly one place here.
"""

from __future__ import annotations

from typing import Any

from . import ingame_menu
from . import settings as settings_mod

# (page title, settings shown on that page, in order); at most 8 rows per page
PAGES: list[tuple[str, list[str]]] = [
    ("World", ["starting_age", "open_forest", "open_door_of_time", "free_time_travel",
               "bridge", "bridge_count", "skip_trials", "gerudo_fortress"]),
    ("Shuffle", ["shuffle_rewards", "shuffle_songs", "shuffle_ocarinas", "shuffle_skulltulas",
                 "adult_trade_sequence", "gerudo_card", "precompleted_dungeons",
                 "ice_traps", "shuffle_grottos"]),
    ("Breakables", ["shuffle_pots", "shuffle_crates", "shuffle_grass", "shuffle_rocks", "shuffle_pillars",
                    "unchecked_tint",
                    "breakable_appearance", "shuffle_boulders", "shuffle_beehives", "shuffle_palm_fruits",
                    "shuffle_trees", "shuffle_ice"]),
    ("Shops", ["shuffle_shops", "shop_prices", "shuffle_scrubs", "scrub_prices", "cheap_great_fairies"]),
    ("Dungeons", ["shuffle_dungeon_entrances", "shuffle_bosses", "maps_compasses", "small_keys", "boss_keys", "ganon_boss_key",
                  "ganon_boss_key_count", "skip_tower_collapse"]),
    ("Comfort", ["skip_child_zelda", "fast_songs", "start_with_consumables", "complete_mask_quest",
                 "fast_bunny_hood", "blue_fire_arrows", "free_scarecrow", "planted_beans"]),
    ("Minigames", ["cucco_count", "big_poe_count", "short_memory_game", "easy_fishing", "skulltula_max_reward",
                  "skulltula_reward_100", "dampe_single_race"]),
    ("Logic", ["logic", "logic_lens_required", "accessibility", "hints", "ignore_b_on_choices",
               "chest_appearance", "shuffle_master_sword", "swordless_adult"]),
]
MAX_ROWS = 8
# a page with more rows than that shows them on several sheets: page -> rows of the first one
SHEETS = {"Breakables": 7, "Shuffle": 8}

# settings that only the native module can apply (the generator refuses them for a PC-built mod): not shown
NATIVE_ONLY: dict[str, str] = {}
# settings the app does not show: they always keep the generator's default
HIDDEN: dict[str, str] = {
    "shuffle_gifts": "always on (gifts are always in the item pool)",
    "shuffle_hearts": "always all (Pieces of Heart and Heart Containers are always in the item pool)",
    "open_kakariko": "not supported by the patcher (settings.GAME_LOCKED)",
    "spawn_point": "internal, set by the adult start",
    "precompleted_mask": "internal, drawn by the seed from precompleted_dungeons",
    "key_locations": "always Chests + Ground (FORCED)",
    "skip_cutscenes": "always safe (FORCED)",
}
# hidden settings the front-ends always set to this value instead of the generator's default (app, plandomizer,
# multiworld and Archipelago; the command line keeps the generator's defaults)
FORCED: dict[str, Any] = {"key_locations": "ground", "skip_cutscenes": "safe"}

# texts of the settings without a row in the native menu, in the menu's format (title, caption, {value: label})
APP_TEXTS: dict[str, tuple[str, str, dict[str, str]]] = {
    "bridge_count": ("Bridge Count", "Number of stones, medallions, rewards or hearts needed to open the rainbow "
                     "bridge.", {}),
    # the app's own texts: the native menu's row has no "dungeons" (its option type has 3 values in the game)
    "shuffle_skulltulas": ("Gold Skulltulas", "Off: tokens. Overworld: Gold Skulltulas outside dungeons drop an item "
                           "of the seed. Dungeons: only those in dungeons. All: both.",
                           {"off": "Off", "overworld": "Overworld", "dungeons": "Dungeons", "all": "All"}),
    # PC-only: the PC-built mod sets the pots' Drop__DropActor
    "shuffle_pots": ("Pots", "Off: vanilla pots. Overworld: pots outside dungeons drop an item of the seed. Dungeons: "
                     "pots in dungeons (junk only). All: both. Only items that can lie on the ground go in a pot.",
                     {"off": "Off", "overworld": "Overworld", "dungeons": "Dungeons", "all": "All"}),
    # PC-only: a yellow copy of the shuffled pots' actor and model (the native menu's mod is built once)
    "unchecked_tint": ("Yellow Unchecked Pots", "Pots that still hold an item of the seed are yellow; breaking one "
                       "removes it. Needs the Pots shuffle. Crates, grass, rocks and pillars are tinted too.", {}),
    # PC-only: same mechanism as the pots (the PC-built mod sets Drop__DropActor and makes them respawn)
    "shuffle_crates": ("Crates", "Off: vanilla wooden crates. Overworld: crates outside dungeons drop an item of the "
                       "seed. Dungeons: crates in dungeons (junk only). All: both. Only items that can lie on the "
                       "ground. They come back until the item is taken.",
                       {"off": "Off", "overworld": "Overworld", "dungeons": "Dungeons", "all": "All"}),
    "shuffle_grass": ("Grass", "Off: vanilla grass. Overworld: cuttable grass outside dungeons drops an item of the "
                      "seed. Dungeons: grass in dungeons (junk only). All: both. Only items that can lie on the "
                      "ground. It comes back until the item is taken.",
                      {"off": "Off", "overworld": "Overworld", "dungeons": "Dungeons", "all": "All"}),
    "shuffle_rocks": ("Small Rocks", "Off: vanilla small rocks. Overworld: liftable rocks outside dungeons drop an "
                      "item of the seed. Dungeons: rocks in dungeons (junk only). All: both. Only items that can "
                      "lie on the ground. They come back until the item is taken.",
                      {"off": "Off", "overworld": "Overworld", "dungeons": "Dungeons", "all": "All"}),
    # PC-only: the PC-built mod patches the count in the game files; the native menu has no row (its mod is
    # built once, so the counts would need a runtime hook) and always plays the vanilla counts
    "cucco_count": ("Anju's Cuccos", "Number of cuccos Anju needs in her pen before she gives her reward. "
                    "Original game: 7.", {}),
    "big_poe_count": ("Big Poes", "Number of Big Poes the Poe buyer in the adult market needs before he gives "
                      "his reward. Original game: 5 (500 points).", {}),
    # PC-only: a start flag (quest Enum at Complete), which the native menu's mod (built once) does not set
    "complete_mask_quest": ("Mask Quest Done", "The Happy Mask Shop quest is completed from the start: nothing "
                            "to sell or pay, the shop lends every mask, Mask of Truth included.", {}),
    # PC-only: nodes added to Link's walk module (the native menu's mod is built once and has no row)
    "fast_bunny_hood": ("Fast Bunny Hood", "As in Majora's Mask: Link runs 1.5 times faster while he wears the "
                        "Bunny Hood.", {}),
    # PC-only: nodes added to the arrow and red ice AIs (the native menu's mod is built once and has no row)
    "blue_fire_arrows": ("Blue Fire Arrows", "Ice Arrows act as Blue Fire: shoot one at red ice to melt it (Ice "
                         "Cavern, King Zora). The logic accepts them instead of a bottle.", {}),
    # PC-only: key chests, start counters and chest events in the game files (the native menu's mod is built
    # once and its generator has no key logic)
    "small_keys": ("Small Keys", "Vanilla: in their chests. Own Dungeon: shuffled in their dungeon (a key only "
                   "moves to a chest of the same room). Any Dungeon: in any dungeon. Removed: none in the chests, "
                   "every dungeon starts with all its keys. Random: anywhere.", {}),
    "boss_keys": ("Boss Keys", "Vanilla: in their chest. Own Dungeon: anywhere in their dungeon. Any Dungeon: in "
                  "any dungeon. Removed: owned from the start. Random: anywhere, Ganon's Castle included.", {}),
    # PC-only: the native menu's generator always shuffles the card with the gifts (no row)
    "gerudo_card": ("Gerudo Card", "Random: the Gerudo Membership Card is in the item pool and the Gerudo who gives "
                    "it gives a seed item. Vanilla: she gives the card, as in the original game.",
                    {"random": "Random", "vanilla": "Vanilla"}),
    # PC-only: a gift of the House of Skulltula script (the native menu's mod is built once and has no row)
    "skulltula_reward_100": ("100 Skulltulas", "House of Skulltula: the 100-token reward gives a seed item instead "
                             "of 200 rupees. The 10 to 50-token rewards follow Max Skulltula Reward.", {}),
    "skulltula_max_reward": ("Max Skulltula Reward", "Highest House of Skulltula reward (10 to 50 tokens) that gives a "
                             "seed item. None: no token reward is shuffled. Lower rewards are shuffled, higher ones "
                             "stay vanilla.", {"none": "None"}),
    # PC-only: start flags (the native menu's mod is built once and has no row)
    "gerudo_fortress": ("Carpenters", "Gerudo Fortress. Normal: free the 4 carpenters to get the Gerudo Membership "
                        "Card check. Fast: the first carpenter you free is enough.",
                        {"normal": "Normal", "fast": "Fast"}),
    # PC-only: a logic module of Ganon's Castle and its key chest (the native menu's mod is built once)
    "ganon_boss_key": ("Ganon's Boss Key", "Same as Boss Keys, or on its own. Vanilla: in its chest. Removed: owned "
                       "from the start. Random: anywhere. Stones, Medallions, Dungeons, Hearts: given in the main room "
                       "of Ganon's Castle once you own enough of them.", {"boss_keys": "Same"}),
    "ganon_boss_key_count": ("Boss Key Count", "Number of stones, medallions, rewards or hearts that give Ganon's "
                             "Castle boss key.", {}),
    # PC-only: start flags (the native menu's mod is built once and has no row)
    "skip_trials": ("Skip Trials", "Ganon's Castle: the six trials are completed from the start, the barrier around "
                    "the tower is down. The trial rooms can still be visited for their chests.", {}),
    # PC-only: a script of the mod (the native menu's mod is built once and has no row)
    "skip_tower_collapse": ("Skip Tower Collapse", "No escape from the collapsing tower: after Ganondorf, Link goes "
                            "straight to Ganon's arena. No pots to refill between the two fights.", {}),
    # PC-only: the scripts of the song scenes (the native menu's mod is built once and has no row)
    # PC-only: the gossip stone texts and script, Ganondorf's line (the native menu's mod is built once)
    "hints": ("Hints", "Gossip stones talk without the Mask of Truth and tell where your important items are, each "
              "hint on three stones. Ganondorf tells where the Light Arrows are. With foolish areas, some stones "
              "also name an area of your world where nothing useful is hidden.",
              {"none": "Off", "items": "Items", "items_foolish": "Items + foolish areas"}),
    "fast_songs": ("Fast Songs", "Song locations give their item at once: no song scene, no lesson to play. Navi says "
                   "what you got.", {}),
    # PC-only: the common ocarina script (the native menu's mod is built once and has no row)
    "free_scarecrow": ("Free Scarecrow", "Take out the ocarina where Pierre the scarecrow can be called and he "
                       "appears at once: no need to play the Scarecrow's Song.", {}),
    # PC-only: every script of the game (the native menu's mod is built once and has no row)
    "ignore_b_on_choices": ("Ignore B on Choices", "B does nothing on a choice box: pick an answer and press A, so "
                            "mashing B no longer turns an offer down. Off: B answers with the refusal, as in the game.",
                            {}),
    # PC-only: the Lost Woods Skull Kids' script (the native menu's mod is built once and has no row)
    "short_memory_game": ("Short Memory Game", "Winning the first phase of the Skull Kids' ocarina game in the Lost "
                          "Woods gives the final reward at once, instead of 5 rupees and two more phases.", {}),
    # PC-only: the pond keeper's script and the bass's actor pack (the native menu's mod is built once and has no row)
    "easy_fishing": ("Easy Fishing", "A bass of any size wins the fishing pond's prize, and the bass bite sooner, tire "
                     "at once and are harder to lose. Still no prize with the sinking lure.", {}),
    # PC-only: same mechanism as the pots
    "shuffle_boulders": ("Big Rocks", "The big breakable rocks drop an item of the seed (hammer or bombs). Never "
                         "an item needed to finish."),
    "shuffle_beehives": ("Beehives", "The beehives of Kakariko's hidden grotto drop an item of the seed. Never an "
                         "item needed to finish."),
    "shuffle_palm_fruits": ("Palm Fruits", "The palm fruits of the Desert Colossus drop an item of the seed. Never "
                            "an item needed to finish."),
    "shuffle_trees": ("Trees", "Rolling into a tree drops an item of the seed. The tree stays. Never an item "
                      "needed to finish."),
    "shuffle_ice": ("Ice Pillars", "The breakable ice of the Ice Cavern and Ganon's Castle drops an item of the "
                    "seed. Never an item needed to finish."),
    "shuffle_pillars": ("Spirit Pillars", "The 18 pillars of the Spirit Temple's Iron Knuckle rooms drop an item of "
                        "the seed instead of hearts (junk only). Break them with the hammer or explosives. They come "
                        "back until the item is taken.", {}),
    # PC-only: chest actors of the maps (the native menu's mod is built once and has no row)
    "ice_traps": ("Ice Traps", "Chests that freeze Link instead of giving an item. Normal: the six traps of the game. "
                  "Above it: 25 to 100 % of the most traps possible, in place of green and blue rupees.",
                  {"off": "Off", "normal": "Normal", "chilly": "Chilly (25%)", "frozen": "Frozen (50%)",
                   "blizzard": "Blizzard (75%)", "ice_age": "Ice Age (100%)"}),
    # PC-only: the fountains' scripts and price variables (the native menu's mod is built once and has no row)
    "cheap_great_fairies": ("Cheap Great Fairies", "Every Great Fairy asks 25 rupees for her reward, instead of 25, 50, "
                            "100, 200, 300 or 500.", {}),
    "breakable_appearance": ("Breakable Looks (CSMC)", "Shuffled pots, crates, grass, rocks and pillars can show what they "
                       "hold: pink for hearts, silver for small keys, purple for boss keys, red for major items, blue "
                       "for other players' items. Junk keeps its usual look (yellow with Yellow Unchecked Pots).",
                       {"vanilla": "Vanilla", "contents": "Contents"}),
    # PC-only: chest models and actors (chests.py)
    "chest_appearance": ("Chest Looks (CSMC)", "Chests can show what they hold: hearts, small keys, boss keys, major items and "
                         "other players' items each have their own chest.",
                         {"vanilla": "Vanilla", "contents": "Contents"}),
    # PC-only: start flags of the mod
    "planted_beans": ("Planted Beans", "A magic bean is already planted in every soft soil: adult Link finds the leaf "
                      "platforms without buying or planting any.", {}),
    # PC-only: Dampé's race script
    "dampe_single_race": ("One Dampe Race", "Opening the Hookshot chest of Dampe's race makes the second chest appear "
                          "at once: one race gives both rewards.", {}),
    # PC-only: destinations of the maps' entrance actors (the native menu's mod is built once and has no row)
    "shuffle_dungeon_entrances": ("Dungeon Entrances", "A dungeon's door may lead to another dungeon; going back out "
                                  "returns you to that door. Each dungeon stays behind a door your age can use. "
                                  "Blue warps return you to that door too. Ganon's Castle does not change.", {}),
    "shuffle_grottos": ("Grottos", "A hole may lead to the room of another one, after a loading screen. Going back "
                        "out returns you to the hole you used.", {}),
    # PC-only: start flags, map actors and scripts of the mod (the native menu's mod is built once and has no row)
    "shuffle_bosses": ("Bosses", "A boss door may lead to another dungeon's boss. The heart, the stone or medallion and "
                       "the way out are those of the dungeon you are in.", {}),
    "precompleted_dungeons": ("Pre-completed Dungeons", "Dungeons already beaten when the game starts, drawn by the "
                              "seed: you own their stone or medallion and nothing useful is hidden inside. Deku "
                              "Tree: the forest exit is open. Water Temple: Lake Hylia is full.",
                              {"0": "None", "random": "Random"}),
    # PC-only: the era-change and Door of Time scripts (the native menu's mod is built once and has no row)
    "shuffle_master_sword": ("Shuffle Master Sword", "The Master Sword is in a chest somewhere: find it to become an "
                             "adult at the Temple of Time.", {}),
    "swordless_adult": ("Swordless Adult", "With Shuffle Master Sword: become an adult without it, with no sword. "
                        "It is still needed to beat Ganon.", {}),
    "accessibility": ("Accessibility", "All: every location can be reached. Beatable: only Ganon has to be "
                      "reachable, some items may be locked away.", {"all": "All", "beatable": "Beatable"}),
}
# app-only labels where the menu's are too long for the app's value cell
VALUE_OVERRIDES: dict[str, dict[str, str]] = {
    "maps_compasses": {"shuffle": "Shuffle"},
}

SHOWN = [name for _, names in PAGES for name in names]
LISTS = ("start_with", "tricks")  # lists: no setting row, their own tab or window
BRIDGE_MAX = settings_mod.COUNT_LIMITS  # highest count per condition (bridge and ganon_boss_key)
CONDITION_OF = {count: name for name, count in settings_mod.COUNT_SETTINGS.items()}


# display order where it differs from the generator's (settings.SETTINGS, whose indexes the native code stores)
CHOICE_ORDER = {"shuffle_skulltulas": ("off", "overworld", "dungeons", "all")}


def defaults() -> dict[str, Any]:
    """The settings a front-end starts from: the generator's defaults, with the FORCED values."""
    return {**settings_mod.defaults(), **FORCED}


def int_range(name: str, values: dict[str, Any]) -> tuple[int, int]:
    """(lowest, highest) value the app offers for an integer setting."""
    if name in CONDITION_OF:
        return 1, BRIDGE_MAX.get(values[CONDITION_OF[name]], 9)
    return settings_mod.INT_RANGES[name]


def enabled(name: str, values: dict[str, Any]) -> bool:
    """False when the setting has no effect with the other values (row greyed out)."""
    if name in CONDITION_OF:
        return values[CONDITION_OF[name]] in BRIDGE_MAX
    if name == "swordless_adult":
        return bool(values["shuffle_master_sword"])
    if name == "scrub_prices":
        return bool(values["shuffle_scrubs"])
    return True


def _texts(name: str) -> tuple[str, str, dict[str, str]]:
    if name in APP_TEXTS:
        return APP_TEXTS[name]
    return ingame_menu.TEXTS_EN[name]


def title(name: str) -> str:
    return _texts(name)[0]


def caption(name: str) -> str:
    """One-paragraph description (the menu's line breaks are for its narrow text box)."""
    return " ".join(_texts(name)[1].replace("\n", " ").split())


def choices(name: str) -> list[Any]:
    """Values offered by the app, in order."""
    _, allowed, _ = settings_mod.SETTINGS[name]
    if allowed is bool:
        return [True, False]
    if allowed is int:
        raise ValueError(f"{name}: integer setting, no fixed list")
    return list(CHOICE_ORDER.get(name, allowed))


def value_label(name: str, value: Any) -> str:
    if value is True:
        return "On"
    if value is False:
        return "Off"
    text = VALUE_OVERRIDES.get(name, {}).get(str(value)) or _texts(name)[2].get(str(value))
    return text or str(value).replace("_", " ").title()
