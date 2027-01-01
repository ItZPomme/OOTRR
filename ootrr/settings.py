"""Réglages du randomizer : valeurs par défaut, validation, chargement."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

# Réglages qui décrivent le comportement du jeu. Le patcher ne sait pas encore
# modifier ces comportements : pour jouer, garde les valeurs du jeu d'origine.
GAME_LOCKED = {"open_kakariko": False}
# values of small_keys and boss_keys (see data/keys.json and World key methods)
KEY_MODES = ("vanilla", "own_dungeon", "any_dungeon", "removed", "random")

# nom -> (valeur par défaut, valeurs autorisées ou type, description)
SETTINGS: dict[str, tuple[Any, Any, str]] = {
    "bridge": ("vanilla", ("open", "vanilla", "stones", "medallions", "dungeons", "hearts"),
               "Condition du pont arc-en-ciel : open, vanilla (jeu d'origine), stones, medallions, "
               "dungeons (pierres + médaillons) ou hearts (cœurs) ; le nombre est bridge_count"),
    "bridge_count": (6, int, "Nombre de pierres / médaillons / récompenses / cœurs requis pour le pont"),
    "open_forest": ("closed", ("closed", "closed_deku", "open"),
                    "Kokiri Forest: closed = original game; closed_deku = the exit to the bridge is open from the start "
                    "(the Kokiri who blocks it is removed); open = the Deku Tree too (Mido is removed)"),
    "open_door_of_time": (False, bool, "Porte du Temps ouverte dès le départ (jeu d'origine : non ; dans le remake, la porte demande le Rubis Goron et le Saphir Zora)"),
    "open_kakariko": (False, bool, "Garde du Mont du Péril ouvert sans la lettre (jeu d'origine : non)"),
    "maps_compasses": ("vanilla", ("vanilla", "start_with", "shuffle", "removed"),
                       "Cartes et boussoles : à leur place, possédées dès le départ, mélangées dans leur "
                       "propre donjon, ou retirées (remplacées par des rubis)"),
    "shuffle_hearts": ("all", ("none", "freestanding", "all"),
                       "Cœurs posés au sol : freestanding = les 13 quarts de cœur libres deviennent des "
                       "emplacements mélangés ; all = aussi les 8 réceptacles des boss (vérifié en jeu avec Gohma)"),
    "shuffle_scrubs": (False, bool,
                       "Peste Mojo vendeurs : les 5 qui vendent un objet unique (quarts de cœur de la plaine et du "
                       "cratère, améliorations des bâtons et des noix) vendent une fois l'objet placé, 40 rubis"),
    "shuffle_shops": ("off", ("off", "1", "2", "3", "4"),
                      "Boutiques : nombre d'articles par boutique (8 boutiques, sans les masques) qui vendent "
                      "un objet de la seed, une seule fois"),
    "shop_prices": ("vanilla", ("vanilla", "affordable", "random"),
                    "Prix des articles mélangés : vanilla = prix de l'article remplacé ; affordable = 10 rubis ; "
                    "random = 0 à 95 rubis tirés par la seed (achetables sans bourse)"),
    "scrub_prices": ("vanilla", ("vanilla", "affordable", "random"),
                     "Prix des Peste Mojo mélangées : vanilla = 40 rubis ; affordable = 10 rubis ; "
                     "random = 0 à 95 rubis tirés par la seed"),
    # "dungeons" comes last: the native menu and generator store the value's index
    "shuffle_skulltulas": ("off", ("off", "overworld", "all", "dungeons"),
                           "Gold Skulltulas that drop the item placed instead of their token: overworld = those "
                           "outside dungeons; dungeons = those in dungeons; all = both"),
    "skip_cutscenes": ("none", ("none", "safe"),
                       "safe: cutscenes with no effect on the game are marked as already seen from the new "
                       "game, and the cutscenes the game lets you skip (+ / X) are never played; their effects "
                       "are kept (list in data/cutscenes.json); big chests open like small ones"),
    "shuffle_rewards": ("vanilla", ("vanilla", "shuffled"),
                        "Pierres et médaillons : vanilla = à leur place ; shuffled = mélangés entre les 8 boss "
                        "et la poche de Link (donnée au départ, la scène de Rauru est sautée)"),
    "free_time_travel": (True, bool,
                         "L'épée de légende renvoie Link enfant à tout moment (jeu d'origine du remake : "
                         "seulement après le Temple de la Forêt)"),
    "skip_child_zelda": (False, bool,
                         "Lettre de Zelda et Berceuse de Zelda dans l'inventaire dès la nouvelle partie "
                         "(plus besoin de passer par la cour du château)"),
    "logic": ("glitchless", ("glitchless", "none"),
              "glitchless: every item is placed so that the seed can be finished without glitches (the logic, "
              "data/rules); none: no logic, items are placed at random (only the placement constraints are "
              "kept: ground items, maps and compasses in their dungeon) and the seed may be impossible to finish"),
    "logic_lens_required": (True, bool, "La logique exige le Monocle de Vérité pour les passages invisibles"),
    "accessibility": ("all", ("all", "beatable"),
                      "all : tous les lieux atteignables ; beatable : seul Ganon doit être battable"),
    "shuffle_ocarinas": (False, bool,
                         "Ocarinas mélangés : l'Ocarina des fées (Saria, au pont) et l'Ocarina du Temps (douves) "
                         "rejoignent le pool, un objet de la seed est donné à leur place ; désactivé : à leur place "
                         "d'origine. Dans le jeu, le deuxième ocarina obtenu est toujours l'Ocarina du Temps"),
    "shuffle_gifts": (True, bool,
                      "Cadeaux mélangés : récompenses de mini-jeux (tirs, bowling, tir à cheval, plongée, pêche), "
                      "Anju, Darunia, carte Gerudo, Flèches de lumière et Grandes Fées donnent un objet de la seed"),
    "adult_trade_sequence": (False, bool,
                             "Adult trade sequence in the logic: the vanilla quest (Pocket Egg -> Cojiro -> Odd "
                             "Mushroom -> ... -> Claim Check) is followed by the logic and Biggoron's gift can be "
                             "any item; off: Biggoron only gives an item that is never needed (the Biggoron Sword "
                             "is in the item pool either way)"),
    "start_with_consumables": (False, bool,
                               "Bâtons Mojo et noix Mojo au maximum du premier sac (10 bâtons, 20 noix) dès le départ"),
    "starting_age": ("child", ("child", "adult", "random"),
                     "Âge de départ : child (jeu d'origine), adult (au Temple du Temps, Porte du Temps ouverte et voyage "
                     "temporel libre imposés, épée de légende donnée ; Link redevient enfant par l'épée) ou random (tiré par la seed)"),
    "shuffle_songs": ("vanilla", ("vanilla", "shuffle", "random"),
                      "Chants : vanilla = à leur place ; shuffle = mélangés entre les 12 emplacements de chants ; "
                      "random = les emplacements de chants rejoignent le pool (un chant peut être n'importe où, "
                      "n'importe quel objet peut être donné à la place d'un chant)"),
    "spawn_point": (0, int,
                    "Internal: spawn point (rank in data/spawns.json + 1, 0 = Link's house), set by the adult "
                    "start; leave at 0"),
    "cucco_count": (7, int,
                    "Number of cuccos Anju (Kakariko, child) needs in her pen before she gives her reward "
                    "(1 to 7; original game: 7)"),
    "big_poe_count": (5, int,
                      "Number of Big Poes the Poe buyer (Ghost Shop, adult market) needs before he gives his "
                      "reward (1 to 5; the remake gives it at 500 points = 5 Big Poes)"),
    "complete_mask_quest": (False, bool,
                            "Happy Mask Shop quest completed from the new game: no mask to sell or pay for, the "
                            "shop lends every mask, Mask of Truth included (the Keaton Mask still needs the "
                            "Kakariko gate opened, as in the original game)"),
    "fast_bunny_hood": (False, bool,
                        "Bunny Hood as in Majora's Mask: Link runs 1.5 times faster while he wears it"),
    "blue_fire_arrows": (False, bool,
                         "Ice Arrows act as Blue Fire: shooting one at red ice melts it (Ice Cavern, King Zora); "
                         "the logic then accepts Ice Arrows instead of a bottle of Blue Fire"),
    # dungeon keys (data/keys.json); PC-built mod only. Added last: the native menu numbers settings in this order
    "small_keys": ("vanilla", KEY_MODES,
                   "Small keys: vanilla = in their original chests; own_dungeon = shuffled in their own dungeon, ground keys included "
                   "(prudent logic: a key may only move to another chest of the same room); any_dungeon = in any "
                   "dungeon; removed = no small key in the chests, each dungeon's counter starts with all its "
                   "keys (locked doors can be opened from the start); random = anywhere in the world"),
    "boss_keys": ("vanilla", KEY_MODES,
                  "Boss keys: vanilla = in their original chest; own_dungeon = anywhere in their own dungeon; "
                  "any_dungeon = in any dungeon; removed = owned from the start (boss doors open); "
                  "random = anywhere in the world (Ganon's Castle included)"),
    # PC-built mod only (the native menu has no row: its generator always shuffles the card with the gifts)
    "gerudo_card": ("random", ("random", "vanilla"),
                    "Gerudo Membership Card: random = in the item pool, the Gerudo who gives it gives a seed item "
                    "(with the other gifts); vanilla = given by that Gerudo, as in the original game"),
    # PC-built mod only (start flags of the mod; the native menu's mod is built once)
    "gerudo_fortress": ("normal", ("normal", "fast"),
                        "Gerudo Fortress carpenters: normal = free the 4 carpenters to get the Gerudo Membership "
                        "Card check; fast = the first carpenter freed is enough (the rescue counter starts at 3)"),
    # PC-built mod only (key items given by ground items); added last, see small_keys
    "key_locations": ("chests", ("chests", "ground"),
                      "Where shuffled small keys may go: chests = chests only; ground = chests and ground items "
                      "(freestanding and boss Heart Containers, Pieces of Heart, Gold Skulltula drops), and the "
                      "vanilla ground-key spots become checks; a ground "
                      "item only holding a small key of the dungeon it lies in (the game adds a ground key to the "
                      "dungeon of the current map). Boss keys stay in chests"),
    # PC-built mod only (start flags of the mod); added last, see small_keys
    "skip_trials": (False, bool,
                    "Ganon's Castle trials completed from the new game: the six barriers and the one around the "
                    "tower are down (the trial rooms stay open for their chests); Light Arrows are still needed "
                    "for Ganondorf"),
    # PC-built mod only (a logic module of Ganon's Castle and the key chest); added last, see small_keys
    "ganon_boss_key": ("boss_keys", ("boss_keys", "vanilla", "removed", "random", "stones", "medallions", "dungeons",
                                     "hearts"),
                       "Ganon's Castle boss key: boss_keys = like the other boss keys; otherwise whatever boss_keys "
                       "says: vanilla = in its chest; removed = owned from the start; random = anywhere in the world; "
                       "stones, medallions, dungeons (stones + medallions) or hearts = given on entering the castle's "
                       "main room once the player owns ganon_boss_key_count of them, its chest holds a seed item"),
    "ganon_boss_key_count": (6, int, "Number of stones / medallions / rewards / hearts that give Ganon's Castle boss "
                             "key (ganon_boss_key)"),
    # PC-built mod only (script Defeat_Ganon); added last, see small_keys
    "skip_tower_collapse": (False, bool,
                            "No escape from the collapsing tower: after Ganondorf, Link goes straight to Ganon's "
                            "arena (no pots to refill between the two fights)"),
    # PC-built mod only (parent scripts of the song scenes)
    "fast_songs": (False, bool,
                   "Song locations give their item at once, straight into the inventory: no song scene, no lesson "
                   "(Saria, Malon, windmill, every Sheik, the moat, the Royal Family's tomb); Navi says the item"),
    # PC-built mod only (gossip stone texts and script, Defeat_Ganon); added last, see small_keys
    "hints": ("none", ("none", "items", "items_foolish"),
              "Hints: none = the game's rumours; items = every gossip stone talks without the Mask of Truth and "
              "says where an important item of yours is (way of the hero first, each hint on three stones), and "
              "Ganondorf says where the Light Arrows are. In a multiworld seed a hint names the world of the "
              "player who holds the item; items_foolish = the same, and up to 4 of the hints name a foolish area "
              "of your world, where nothing useful is hidden (needed by nobody, no major item)"),
    # PC-built mod only (chest models and actors, chests.py); added last, see small_keys
    "chest_appearance": ("vanilla", ("vanilla", "contents"),
                         "contents = a chest shows what it holds (CSMC): pink with a heart (Piece of Heart, Heart "
                         "Container), small grey with a key (small key), the boss key chest, big with a Triforce (major "
                         "item), Archipelago colours (another player's item), the plain small chest for the rest"),
    # PC-built mod only (start flags of the mod); added last, see small_keys
    "planted_beans": (False, bool,
                      "Magic beans already planted in every soft soil from the new game: adult Link finds the leaf "
                      "platforms without buying or planting a bean"),
    # PC-built mod only (Dampé's race script); added last, see small_keys
    "dampe_single_race": (False, bool,
                          "Dampé's race: opening the Hookshot chest makes the second chest (the Piece of Heart place) "
                          "appear at once, so one race gives both rewards"),
    # PC-built mod only (common ocarina script Dm_SY_Ocarina); added last, see small_keys
    "free_scarecrow": (False, bool,
                       "Free Scarecrow: taking out the ocarina at a spot where Pierre the scarecrow can be called "
                       "makes him appear at once, without playing the Scarecrow's Song"),
    # PC-built mod only (a gift of the House of Skulltula script); added last, see small_keys
    "skulltula_reward_100": (False, bool,
                             "House of Skulltula 100-token reward in the item pool: the father's first reward "
                             "(200 rupees in the original game) gives a seed item; off: 200 rupees, as in the "
                             "original game. The 10 to 50-token rewards follow skulltula_max_reward"),
    # PC-built mod only (the House of Skulltula script); added last, see small_keys
    "skulltula_max_reward": ("50", ("none", "10", "20", "30", "40", "50"),
                             "Highest House of Skulltula token reward (10 to 50 tokens) that is in the item pool: "
                             "none = no token reward is shuffled (the father gives his vanilla rewards); 20 = the "
                             "10 and 20-token rewards are shuffled, the others stay vanilla. Gold Skulltula tokens "
                             "above that count are never needed by the logic"),
    # PC-built mod only (price variables and rupee tests of the fountains' scripts); added last, see small_keys
    "cheap_great_fairies": (False, bool,
                            "Every Great Fairy asks 25 rupees instead of 25, 50, 100, 200, 300 or 500 (Din's already "
                            "does)"),
    # PC-built mod only (destinations of the maps' entrance actors, data/entrances.json); added last, see small_keys
    "shuffle_dungeon_entrances": (False, bool,
                                  "Dungeon entrances shuffled between the eight dungeons, Bottom of the Well, the "
                                  "Ice Cavern and the Gerudo Training Ground (not Ganon's Castle); leaving a dungeon "
                                  "brings you back to the entrance you used. A dungeon only goes to an entrance that "
                                  "lets in the age it needs; blue warps bring you back to that entrance too"),
    # PC-built mod only (copied grotto scripts)
    "shuffle_grottos": (False, bool,
                        "Grotto rooms shuffled: a hole may lead to the room of another one, in another area (with a "
                        "loading screen); going back out returns you to the hole you used. Holes that only one age "
                        "sees trade among themselves"),
    # PC-built mod only (script of the Lost Woods Skull Kids); added last, see small_keys
    "short_memory_game": (False, bool,
                          "Ocarina Memory Game (Lost Woods, the Skull Kids): winning the first phase gives the final "
                          "reward (the Piece of Heart place), instead of 5 rupees and two more phases"),
    # PC-built mod only (actor field Drop__DropActor of the pots, data/pots.json); added last
    "shuffle_pots": ("off", ("off", "overworld", "dungeons", "all"),
                     "Pots that drop the item placed instead of their usual drop: overworld = those outside "
                     "dungeons; dungeons = those in dungeons; all = both. Only items that can lie on "
                     "the ground go in a pot"),
    # PC-built mod only (a yellow copy of the pot's actor and model, ootrr/pot_tint.py); added last
    "unchecked_tint": (False, bool,
                       "Shuffled pots are yellow until you break them (a pot is gone once checked); off: vanilla "
                       "look. Needs shuffle_pots"),
    # PC-built mod only (coloured copies of the breakables, ootrr/pot_tint.py); added last
    "breakable_appearance": ("vanilla", ("vanilla", "contents"),
                       "contents = a shuffled pot, crate, grass, rock or pillar shows what it holds (CSMC): pink (Piece of "
                       "Heart, Heart Container), silver (small key), purple (boss key), red (major item), blue (another "
                       "player's item), its usual look for the rest. Needs the matching shuffle"),
    # PC-built mod only (same mechanism as the pots: data/crates.json, grass.json, rocks.json); added last
    "shuffle_crates": ("off", ("off", "overworld", "dungeons", "all"),
                       "Wooden crates that drop the item placed instead of their usual drop (same values as "
                       "shuffle_pots)"),
    "shuffle_grass": ("off", ("off", "overworld", "dungeons", "all"),
                      "Cuttable grass that drops the item placed instead of its usual drop (same values as "
                      "shuffle_pots)"),
    "shuffle_rocks": ("off", ("off", "overworld", "dungeons", "all"),
                      "Small liftable rocks that drop the item placed instead of their usual drop (same values as "
                      "shuffle_pots)"),
    # PC-built mod only (same mechanism as the pots: data/pillars.json)
    "shuffle_pillars": (False, bool,
                        "The 18 pillars of the Spirit Temple's Iron Knuckle rooms drop the item placed instead of "
                        "their hearts. Broken with the hammer or explosives. Tinted like the pots"),
    # PC-built mod only (start flags, map actors and scripts of the mod; ootrr/precompleted.py); added last
    "shuffle_boulders": (False, bool,
        "Big breakable rocks drop an item; PC-built mod only"),
    "shuffle_beehives": (False, bool,
        "Kakariko's beehives drop an item; PC-built mod only"),
    "shuffle_palm_fruits": (False, bool,
        "Desert Colossus palm fruits drop an item; PC-built mod only"),
    "shuffle_trees": (False, bool,
        "Trees drop an item when Link rolls into them; PC-built mod only"),
    "shuffle_ice": (False, bool,
        "Breakable ice pillars drop an item; PC-built mod only"),
    "precompleted_dungeons": ("0", ("0", "1", "2", "3", "4", "5", "6", "7", "8", "random"),
                              "Dungeons completed from the new game, among the 8 with a boss reward: their reward "
                              "is given at the start, their checks only hold junk (foolish), and the world changes "
                              "of their boss that are known are applied (Deku Tree: the forest exit opens; Water "
                              "Temple: Lake Hylia is full and the Zora areas thaw). random = 0 to 8, drawn by the "
                              "seed; which dungeons is drawn by the seed"),
    "precompleted_mask": (0, int,
                          "Internal: the pre-completed dungeons (bit i = dungeon i of data/precompleted.json), "
                          "drawn by the seed from precompleted_dungeons; leave at 0"),
    # PC-built mod only (the pond keeper's script and the pond bass's parameters); added last, see small_keys
    "easy_fishing": (False, bool,
                     "Easier, quicker fishing for both ages: the pond's prize is paid for a bass of any size (original "
                     "game: 50 cm as a child, 60 cm as an adult), and the pond's bass are keener on the lure, hold it "
                     "longer, tire at once and are harder to lose. The sinking lure still wins no prize"),
    # PC-built mod only (map actors of the mod); added last, see small_keys
    "ice_traps": ("normal", ("off", "normal", "chilly", "frozen", "blizzard", "ice_age"),
                  "Ice trap chests: off = no trap, the six trap chests hold blue rupees or other items; normal = the "
                  "six traps of the game are in the item pool; chilly / frozen / blizzard / ice_age = 25 / 50 / 75 / "
                  "100 % of the most traps possible, taking the place of green and blue rupees"),
    # PC-built mod only (actions of the intro); a list, not a choice. Added last, see small_keys
    "start_with": ("", str,
                   "Items Link has from the new game, comma-separated item names, repeated for several copies (e.g. "
                   "Item_Hookshot,Item_Bottle,Item_Bottle). Each copy leaves the item pool (a rupee takes its place). "
                   "An upgrade comes with the steps below it (Item_Longshot: Hookshot and Longshot)"),
    # PC-built mod only (every script of the game); added last, see small_keys
    "ignore_b_on_choices": (False, bool,
                            "B does nothing on a choice box: pick an answer and press A. Original game: B answers "
                            "with the last choice, the refusal, so mashing B through a conversation turns offers down"),
    # logic only: the rules that call trick(name), data/tricks.json
    "tricks": ("", str,
               "Tricks the logic may require, comma-separated names of data/tricks.json (e.g. "
               "lensless_wasteland,botw_lensless). See docs/TRICKS.md"),
    # added last, see small_keys
    "shuffle_bosses": (False, bool,
                       "Bosses shuffled between the eight boss rooms: a boss door may hold another dungeon's boss, "
                       "if the age getting there can beat it. The heart, the reward and the way out are those of the "
                       "door's dungeon"),
    # PC-built mod only (era-change and Door of Time scripts); added last, see small_keys
    "shuffle_master_sword": (False, bool,
                             "Master Sword shuffled: it is placed in a chest, and child Link can only become an adult "
                             "once he has found it (an adult start still gives it, unless swordless_adult)"),
    "swordless_adult": (False, bool,
                        "With shuffle_master_sword: Link can become an adult without the Master Sword, and then has "
                        "no sword until he finds it (still needed for Ganon). Needs shuffle_master_sword"),
    # PC-built mod only (cracked wall rows in GameActorInfo); added last to preserve the existing setting order
    "lens_of_truth_walls": (False, bool,
                            "Cracked walls disappear while the Lens of Truth is active; their collision stays in place"),
}
# settings that are a condition with a count: {condition: count setting}; the count's limit per condition
COUNT_SETTINGS = {"bridge": "bridge_count", "ganon_boss_key": "ganon_boss_key_count"}
COUNT_LIMITS = {"stones": 3, "medallions": 6, "dungeons": 9, "hearts": 20}


class SettingsError(ValueError):
    pass


@lru_cache(maxsize=None)
def tricks() -> dict[str, dict[str, str]]:
    """{name: {"title", "description"}} of data/tricks.json, in file order."""
    with (Path(__file__).parent / "data" / "tricks.json").open(encoding="utf-8") as fh:
        return json.load(fh)["tricks"]


def defaults() -> dict[str, Any]:
    return {k: v[0] for k, v in SETTINGS.items()}


def _coerce(name: str, value: Any) -> Any:
    default, allowed, _ = SETTINGS[name]
    if allowed is bool:
        if isinstance(value, str):
            low = value.lower()
            if low in ("true", "1", "yes", "oui", "on"):
                return True
            if low in ("false", "0", "no", "non", "off"):
                return False
        if isinstance(value, bool):
            return value
        raise SettingsError(f"{name} : booléen attendu, reçu {value!r}")
    if name == "tricks":  # kept as one sorted string without duplicates
        value = value.split(",") if isinstance(value, str) else value
        if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
            raise SettingsError(f"{name}: a list of trick names expected, got {value!r}")
        names = sorted({v.strip() for v in value if v.strip()})
        unknown = [v for v in names if v not in tricks()]
        if unknown:
            raise SettingsError(f"tricks: unknown {', '.join(unknown)} (known: {', '.join(tricks())})")
        return ",".join(names)
    if allowed is str:  # a list of item names (start_with), kept as one sorted string; names checked by World
        if isinstance(value, str):
            value = value.split(",")
        if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
            raise SettingsError(f"{name}: a list of item names expected, got {value!r}")
        return ",".join(sorted(v.strip() for v in value if v.strip()))
    if allowed is int:
        try:
            return int(value)
        except (TypeError, ValueError):
            raise SettingsError(f"{name} : entier attendu, reçu {value!r}") from None
    if value not in allowed:
        raise SettingsError(f"{name} : valeur {value!r} invalide (choix : {', '.join(allowed)})")
    return value


def build(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = defaults()
    for name, value in (overrides or {}).items():
        if name.startswith("_"):
            continue
        if name not in SETTINGS:
            raise SettingsError(f"réglage inconnu « {name} » (connus : {', '.join(SETTINGS)})")
        settings[name] = _coerce(name, value)
    for name, count in COUNT_SETTINGS.items():
        limit = COUNT_LIMITS.get(settings[name])
        if limit is not None and not 0 <= settings[count] <= limit:
            raise SettingsError(f"{count} must be between 0 and {limit} for {name}={settings[name]}")
    for name, (lo, hi) in INT_RANGES.items():
        if not lo <= settings[name] <= hi:
            raise SettingsError(f"{name} must be between {lo} and {hi}")
    return settings


# fixed ranges of integer settings (the COUNT_SETTINGS depend on their condition, see build)
INT_RANGES = {"cucco_count": (1, 7), "big_poe_count": (1, 5), "precompleted_mask": (0, 255)}


def unsupported_by_patcher(settings: dict[str, Any]) -> list[str]:
    return [f"{k}={settings[k]!r}" for k, v in GAME_LOCKED.items() if settings[k] != v]


def load(path: str | Path | None, cli_overrides: list[str] | None = None) -> dict[str, Any]:
    raw: dict[str, Any] = {}
    if path:
        with Path(path).open(encoding="utf-8") as fh:
            raw = json.load(fh)
    for entry in cli_overrides or []:
        if "=" not in entry:
            raise SettingsError(f"--set attend nom=valeur, reçu « {entry} »")
        key, value = entry.split("=", 1)
        raw[key.strip()] = value.strip()
    return build(raw)
