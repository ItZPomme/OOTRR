"""Ligne de commande.

    python -m ootrr --seed 1234
    python -m ootrr --seed 1234 --romfs "D:\\...\\romfs" --install
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path

from . import __version__, cosmetics, music as music_mod, settings as settings_mod, sounds as sounds_mod, spoiler as spoiler_mod
from .fill import FillError, generate
from .patch import build_patch, chest_changes, pickup_changes, progressive_chest, progressive_scrubs
from .world import DataError, World


def seed_to_int(seed: str | None) -> int:
    if seed is None:
        return random.SystemRandom().randrange(1, 10**9)
    if seed.isdigit():
        return int(seed)
    # une seed texte (« poulet ») donne toujours le même nombre
    return int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16)


def _parse_value(text: str):
    """"true" / "false", integer, decimal number (F32 field), "none" (field removed), a list of numbers such as
    "[0.1,171.1,-2.0]" (e.g. an actor's Translate), otherwise text."""
    low = text.strip().lower()
    if low == "none":
        return None
    if low.startswith("[") and low.endswith("]"):
        return [float(v) for v in low[1:-1].split(",")]
    if low in ("true", "false"):
        return low == "true"
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text.strip()


def _preserve_native_module(mod_dir: Path, load_dir: Path, mod_name: str) -> bool:
    target = mod_dir / "exefs" / "subsdk9"
    if target.exists():
        return False
    for existing_name in dict.fromkeys((mod_name, "OoTRR")):
        source = load_dir / existing_name / "exefs" / "subsdk9"
        if source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            print(f"Kept the native module from {source}")
            return True
    return False


def _shop_changes(patch: dict, romfs: Path, changes: dict[int, dict], pickups: dict[str, str]
                  ) -> tuple[dict[str, dict[str, dict]], dict[str, int], dict]:
    """Shuffled shops of a PC-built mod (shops.pc_item_changes): each shuffled item becomes its own article
    selling the placed item (a pickup "ITEM@<base>" added to `pickups`, sold once), at the price the native module
    would compute (shop_prices). A place selling an item of a progressive chain gets one article per step instead,
    shown by Link's level, and merchant copies (shop_levels.plan). Map changes go into `changes`; returns
    (merchant pack changes, {article: price}, the shop_levels plan or {})."""
    from . import shop_levels
    from . import shops as shops_mod
    from .formats.zs import ZsCodec
    from .patch import progressive_chains
    from .world import DATA_DIR, shop_price

    locs = sorted((c for c in patch["chests"] if c.get("shop")), key=lambda c: c["location"])
    if not locs:
        return {}, {}, {}
    pouch = patch.get("progressive_pouch") or {}
    chains = {item: chain for chain in progressive_chains(patch) for item in chain}
    codec = ZsCodec(romfs)
    slot_of = {name: body["slot"] for name, body in
               json.loads((DATA_DIR / "world" / "shops.json").read_text(encoding="utf-8"))["locations"].items()}
    settings = patch.get("settings") or {}
    gate, removed = shops_mod.kokiri_gate_changes(romfs, codec)  # Kokiri shop: the "after the Deku Tree" set
    for h, change in gate.items():
        changes.setdefault(h, {}).update(change)
    for h in shops_mod.gated_board_hashes(romfs, codec):
        changes[h] = {"__delete": True}
    for h in shops_mod.bombchu_keeper_hashes(romfs, codec):
        changes.setdefault(h, {})["Presence"] = None
    articles: dict[int, str] = {}
    slots: dict[str, dict[int, str]] = {}
    prices: dict[str, int] = {}
    places: list[dict] = []
    own_sold: list[dict] = []  # the places that are not a chain's: marked sold after a purchase
    sold_flags: dict[str, str] = {}
    price_of = shops_mod.same_item_prices(
        [(c["location"].rsplit(" Item ", 1)[0],
          tuple(chains[c["item"]]) if c["item"] in chains else (c.get("remote") or {}).get("actor", c["item"]),
          shop_price(settings, int(patch.get("seed", 0)), c["index"], c["price"])) for c in locs])
    for k, loc in enumerate(locs):
        shop = loc["location"].rsplit(" Item ", 1)[0]
        price = price_of[k]
        hashes = [int(h) for h in loc["hashes"] if int(h) not in removed]
        if loc["item"] in chains:  # one article per step (shop_levels)
            places.append({"place": k, "location": loc["location"], "shop": shop, "slot": slot_of[loc["location"]],
                           "hashes": hashes, "price": price,
                           "chain": [[st, pouch.get(st, st)] for st in chains[loc["item"]]]})
            continue
        name = f"{shops_mod.PC_TOKEN_PREFIX}{k:02d}"
        item = (loc.get("remote") or {}).get("actor", loc["item"])  # multiworld: that location's key
        pickups[name] = f"{item}@{shops_mod.PC_TOKEN_BASE}"
        # every other article: the place's saved flag "sold" is set after a purchase (the item bought, or the article),
        # and the article then costs an unpayable price (shops.set_article); multiworld._report_own: the bridge
        # watches the flag of the player's own items
        sold_flags[name] = shop_levels.SOLD_FLAG.format(k)
        own_sold.append({"talking": shop_levels.TALKING[shop], "steps": [item, name], "flag": sold_flags[name]})
        prices[name] = price
        slots.setdefault(shop, {})[slot_of[loc["location"]]] = name
        for h in hashes:
            articles[h] = name
    for h, change in shops_mod.pc_item_changes(romfs, codec, articles).items():
        changes.setdefault(h, {}).update(change)
    levels: dict = {}
    if places:
        levels = shop_levels.plan(romfs, codec, places, slots, sold_flags)
        pickups.update(levels["pickups"])
        prices.update(levels["prices"])
        for h, change in levels["changes"].items():
            changes.setdefault(h, {}).update(change)
    if own_sold:
        levels = levels or {"pickups": {}, "prices": {}, "bool_exps": {}, "saved_bools": [], "changes": {},
                            "variants": [], "sold": []}
        levels["sold"] += own_sold
        levels["saved_bools"] += [p["flag"] for p in own_sold]
    print(f"Boutiques mélangées : {len(locs)} articles ({len(places)} par niveau, "
          f"{len(levels.get('variants', []))} copies de marchands)")
    return shops_mod.pc_shopkeeper_changes(romfs, codec, slots, sold_flags), prices, levels


def build_mod(patch: dict, romfs: Path, mod_name: str, install: bool, keep_dir: Path | None,
              test_pickups: list[str] | None = None, test_chests: list[str] | None = None,
              test_sets: list[str] | None = None, test_flags: list[str] | None = None,
              test_drops: list[str] | None = None, test_start: str | None = None,
              test_give: list[str] | None = None, test_scrubs: list[str] | None = None,
              colours: dict | None = None, music: str = "vanilla",
              music_choices: dict | None = None, music_folder: Path | None = None,
              sound_choices: dict | None = None, sound_folder: Path | None = None,
              test_grotto: str | None = None) -> None:
    from .longshot_profile import enable_control, enable_mod, is_profile, resolve_romfs
    from .modbuild import ModBuilder, TITLE_ID, emulator_root

    romfs = resolve_romfs(romfs)  # a Longshot 4 profile: its game files, read from the .nup once
    changes = chest_changes(patch)
    ground_changes, pickups = pickup_changes(patch)
    # objets ramassables de test ajoutés à la main (hors logique) : HASH=OBJET
    for i, entry in enumerate(test_pickups or []):
        h, item = entry.split("=", 1)
        name = f"ZZ_OoTRR_Test_{i:03d}"
        pickups[name] = item.strip()
        ground_changes[int(h)] = {"Gyaml": name}
        print(f"Test : acteur {h} -> {name} (donne {item.strip()}, hors logique)")
    # coffres de test (hors logique) : HASH=OBJET ou HASH=OBJET@ÉVÉNEMENT
    for entry in test_chests or []:
        h, item = entry.split("=", 1)
        item, _, event = item.strip().partition("@")
        change = {"Drop__DropActor": item}
        # an item of a progressive chain: conditional chest, as in a seed (patch.progressive_chest)
        change.update(progressive_chest(item, patch.get("progressive") or [], patch.get("progressive_pouch")) or {})
        if event:
            change["GetEventName"] = event
        changes[int(h)] = change
        print(f"Test : coffre {h} -> {item}" + (f" (événement {event})" if event else "") + ", hors logique")
    # butin d'un ennemi (ex. Skulltula d'or) : HASH=OBJET -> objet ramassable sur mesure qui donne OBJET
    for i, entry in enumerate(test_drops or []):
        h, item = entry.split("=", 1)
        name = f"ZZ_OoTRR_Drop_{i:03d}"
        pickups[name] = item.strip()
        changes.setdefault(int(h), {})["Drop__DropActor"] = name
        print(f"Test : butin de {h} -> {name} (donne {item.strip()}, hors logique)")
    # Peste Mojo de test : HASH=OBJET[:PRIX] -> vend OBJET (vente unique) via le script commun
    from .patch import scrub_changes, skulltula_changes
    gs = skulltula_changes(patch, pickups)
    from .patch import progressive_drops
    drop_chains, drop_changes = progressive_drops(patch, pickups)
    for h, change in drop_changes.items():  # after skulltula_changes: the chain's Skulltulas drop by table
        gs.setdefault(h, {}).update(change)
    for h, change in gs.items():
        changes.setdefault(h, {}).update(change)
    if gs:
        print(f"Skulltulas d'or mélangées : {len(gs)} acteurs")
    from .patch import pot_changes
    pots = pot_changes(patch, pickups)
    for h, change in pots.items():
        changes.setdefault(h, {}).update(change)
    if pots:
        print(f"Pots mélangés : {len(pots)} acteurs")
    shop_packs, shop_prices, shop_levels_plan = _shop_changes(patch, romfs, changes, pickups)
    from .world import SCRUB_SECRET_LOCATION
    scrubs, scrub_sales = scrub_changes(patch)
    scrub_progressive = progressive_scrubs(patch)
    for h, change in scrubs.items():
        changes.setdefault(h, {}).update(change)
    secret = next(((i, scrub_sales[i]) for i in ((c.get("remote") or {}).get("actor", c["item"])
                   for c in patch["chests"] if c.get("scrub") and c["location"] == SCRUB_SECRET_LOCATION)), None)
    if scrubs:
        print(f"Peste Mojo mélangées : {len(scrub_sales)} objets vendus")
    for entry in test_scrubs or []:
        h, spec = entry.split("=", 1)
        item, _, price = spec.partition(":")
        scrub_sales[item] = int(price or 40)
        changes.setdefault(int(h), {}).update({
            "ScrubBusiness_ShopItemActorName0": item, "ScrubBusiness_ShopItemActorName1": None,
            "ScrubBusiness_ShopItemActorName2": None, "TalkEventName": "Enemy_Scrub_Business_DekuStickPouch_01"})
        print(f"Test : Peste Mojo {h} -> vend {item} ({scrub_sales[item]} rubis), hors logique")
    # champ quelconque d'un acteur : HASH=CHAMP=VALEUR (ex. objet vendu par une Peste Mojo)
    for entry in test_sets or []:
        h, key, value = entry.split("=", 2)
        changes.setdefault(int(h), {})[key] = _parse_value(value)
        print(f"Test : acteur {h} : {key} = {value}")
    for h, change in (patch.get("actor_changes") or {}).items():
        changes.setdefault(int(h), {}).update(change)
    if test_grotto and "=" not in test_grotto:  # one area; two holes of two maps are written by the builder
        from .grottos import test_changes
        swapped = test_changes(romfs, test_grotto)
        for h, change in swapped.items():
            changes.setdefault(h, {}).update(change)
        print(f"Test: grottos of {test_grotto} trade rooms ({len(swapped)} actors, outside logic)")
    pickups.update(patch.get("extra_pickups") or {})
    removed = patch.get("removed_actors") or []
    for h in removed:
        changes[int(h)] = {"__delete": True}
    if removed:
        print(f"Acteurs retirés des cartes : {len(removed)}")
    print(f"Construction du mod : {len(changes)} coffres et {len(ground_changes)} cœurs au sol modifiés "
          f"({len(pickups)} objets ramassables sur mesure) — lecture des cartes du jeu…")
    changes.update(ground_changes)
    with tempfile.TemporaryDirectory(prefix="ootrr_") as tmp:
        mod_dir = Path(tmp) / mod_name
        flags = dict(patch.get("start_flags") or {})
        for entry in test_flags or []:
            name, value = entry.split("=", 1)
            flags[name] = _parse_value(value)
            print(f"Test : drapeau de départ {name} = {value}")
        if flags:
            print(f"Nouvelle partie : {len(flags)} drapeaux activés dès le départ")
        if test_start and (patch.get("settings") or {}).get("starting_age") == "adult":
            # the age is not read from Sequence_IsChildhood when the arrival map is a dungeon (seen in game, 2026-12-20)
            print("Test : le départ imposé ne rend pas Link adulte (il reste enfant) ; équiper l'épée de Maître au départ")
        skips = patch.get("event_skips") or {}
        if skips:
            print(f"Scènes d'introduction sautées : {sum(len(v) for v in skips.values())}")
        start_items = list(patch.get("start_items") or []) + list(test_give or [])
        if start_items:
            print(f"Inventaire de départ : {', '.join(start_items)}")
        logic = patch.get("logic_patches") or {}
        if logic:
            print(f"Modules de logique modifiés : {', '.join(sorted(logic))}")
        for setting, label in (("cucco_count", "Anju's cuccos"), ("big_poe_count", "Big Poes for the Poe buyer")):
            value = (patch.get("settings") or {}).get(setting)
            if value is not None and value != settings_mod.SETTINGS[setting][0]:
                print(f"{label}: {value}")
        if (patch.get("settings") or {}).get("shuffle_gifts"):
            print("Cadeaux mélangés : les objets sont donnés sous leur nom (non validé en jeu hors du menu natif)")
        event_changes = patch.get("event_changes") or {}
        if event_changes:
            print(f"Récompenses de boss modifiées dans {len(event_changes)} scènes")
        builder = ModBuilder(romfs)
        builder.colours = colours or {}
        builder.music = music  # cosmetic: the themes trade places (music.py), drawn by the seed
        builder.music_seed = patch.get("seed", "")
        builder.music_choices = music_choices or {}  # {theme: random / vanilla / theme / custom:FILE} (music.check_choices)
        builder.music_folder = music_folder  # where the custom: files are (default music.custom_dir)
        builder.sound_seed = patch.get("seed", "")
        builder.sound_choices = sound_choices or {}  # {sound: random / vanilla / sound / custom:FILE} (sounds.py)
        builder.sound_folder = sound_folder  # where the custom: sounds are (default sounds.custom_dir)
        builder.scrub_secret = secret
        builder.grotto_swap = test_grotto if test_grotto and "=" in test_grotto else None
        builder.skip_collapse = bool(patch.get("skip_tower_collapse"))
        builder.free_scarecrow = bool(patch.get("free_scarecrow"))
        builder.short_memory_game = bool(patch.get("short_memory_game"))
        builder.dampe_single_race = bool(patch.get("dampe_single_race"))
        builder.ignore_b_on_choices = bool(patch.get("ignore_b_on_choices"))
        builder.hints = patch.get("hints") or None
        builder.boss_rewards = patch.get("rewards") or {}
        builder.skulltula_rewards = patch.get("skulltula_rewards") or {}
        builder.theater_prizes = {c["location"]: (c.get("remote") or {}).get("actor", c["item"])
                                  for c in patch["chests"] if c["location"] in builder.THEATER_MASKS}
        if patch.get("moat_items"):
            builder.moat_items = tuple(patch["moat_items"])
        builder.ocarina_guard = bool(patch.get("ocarina_guard", True))
        builder.title_word = patch.get("title_word") or builder.title_word
        builder.master_sword = patch.get("master_sword")
        builder.song_gives = patch.get("song_gives") or None
        builder.fast_songs = patch.get("fast_songs") or {}
        builder.saria_balloon = (patch.get("event_changes", {}).get("Dm_Kokiri_0155", {}).get(
            "Item_Ocarina_Fairy", "Item_Ocarina_Fairy") if patch.get("saria_quiet") else None)
        from .patch import progressive_songs
        builder.song_progressive = progressive_songs(patch)
        from .patch import progressive_moat
        builder.moat_progressive = progressive_moat(patch)
        builder.gift_edits = {f: [tuple(e) for e in v] for f, v in (patch.get("gift_changes") or {}).items()}
        builder.gift_progressive = patch.get("gift_progressive") or {}
        builder.ground_chains = patch.get("ground_chains") or []
        builder.pot_generic = patch.get("pot_generic") or {}
        builder.mw_remote = patch.get("mw_remote") or {}  # multiworld: other players' items in gifts / on the ground
        builder.mw_pickups = patch.get("mw_pickups") or {}
        builder.mw_own_gifts = patch.get("mw_own_gifts") or {}  # Archipelago: own gifts reported
        builder.mw_event_keys = patch.get("mw_event_keys") or {}
        builder.mw_scrub_counts = patch.get("mw_scrub_counts") or {}
        builder.mw_keep_entries = patch.get("mw_keep_entries") or {}
        builder.mw_keep_copies = patch.get("mw_keep_copies") or {}
        from .keys import key_actors, outside_counters
        builder.outside_keys = outside_counters(patch["chests"])
        builder.pickup_prices = shop_prices
        if shop_levels_plan:
            builder.shop_sold = shop_levels_plan["sold"]
            builder.merchant_variants = shop_levels_plan["variants"]
            builder.extra_saved_bools = shop_levels_plan["saved_bools"]
            builder.extra_bool_exps = shop_levels_plan["bool_exps"]
        builder.drop_chains = drop_chains
        builder.given_flags = True
        builder.collision_removals = patch.get("collision_removals") or {}
        builder.entrance_scripts = patch.get("entrance_scripts") or {}
        builder.reward_skip = bool(patch.get("reward_skip"))
        builder.event_ints = {f: [tuple(e) for e in v] for f, v in (patch.get("event_ints") or {}).items()}
        builder.event_bools = {f: [tuple(e) for e in v] for f, v in (patch.get("event_bools") or {}).items()}
        builder.event_strings = {f: [tuple(e) for e in v] for f, v in (patch.get("event_strings") or {}).items()}
        builder.schedule_flags = patch.get("schedule_flags") or {}
        builder.boss_rooms = dict(patch.get("bosses") or {})
        builder.grottos = dict(patch.get("grottos") or {})
        builder.scene_stubs = dict(patch.get("scene_stubs") or {})
        builder.build(changes, mod_dir / "romfs", flags, event_changes=event_changes or None,
                                event_skips=skips, pickups=pickups or None,
                                timeline_skips=patch.get("timeline_skips") or None,
                                timeline_fade_in=patch.get("timeline_fade_in") or None,
                                start_items=start_items, moat_gate=bool(patch.get("ocarina_moat_gate")),
                                logic_patches=logic, bool_exps=patch.get("bool_exps") or None,
                                logic_graph_edits=patch.get("logic_graph_edits") or None,
                                event_entry_gates=patch.get("event_entry_gates") or None,
                                logic_ints={m: [tuple(e) for e in v] for m, v in (patch.get("logic_ints") or {}).items()} or None,
                                start_warp=tuple(test_start.split("=", 1)) if test_start
                                else (tuple(patch["start_warp"]) if patch.get("start_warp") else None),
                                scrub_sales=scrub_sales or None,
                                scrub_progressive=scrub_progressive or None,
                                rsdb_changes=patch.get("rsdb_changes") or None,
                                pack_changes={**(patch.get("pack_changes") or {}), **shop_packs} or None,
                                ainb_edits=patch.get("ainb_edits") or None,
                                key_events={e: tuple(k) for e, k in (patch.get("key_events") or {}).items()}
                                or None,
                                mw_events=patch.get("mw_events") or None,
                                mw_actors={**(patch.get("mw_actors") or {}), **key_actors(patch["chests"])} or None,
                                mw_navi=patch.get("mw_navi") or None,
                                mw_item_actions=bool(patch.get("mw_item_actions")))
        load_dir = None
        if install:
            load_dir = emulator_root() / "load" / TITLE_ID
            load_dir.mkdir(parents=True, exist_ok=True)
            _preserve_native_module(mod_dir, load_dir, mod_name)
        if keep_dir:
            dest = keep_dir / mod_name
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(mod_dir, dest)
            print(f"Mod copié dans {dest}")
            if is_profile(keep_dir.parent) and enable_control(keep_dir.parent, bool(patch.get("multiworld"))):
                print("Longshot control pipe on (HOS_CONTROL=1)")
            if is_profile(keep_dir.parent) and enable_mod(keep_dir.parent, mod_name):
                # Longshot 4: a mod folder copied in later starts off unless the profile's list switches it on
                print(f"Mod switched on in {keep_dir.parent / 'profile.json'}")
                if patch.get("multiworld"):
                    from .longshot_profile import install_grant_mod
                    if install_grant_mod(keep_dir.parent):  # received items given by Longshot, not by Navi
                        print("Grant mod (ootrr-grant) installed and switched on")
                from .longshot_profile import set_keys_mod, wants_keys_mod
                if set_keys_mod(keep_dir.parent, wants_keys_mod(patch.get("settings") or {})):
                    print("Keys tab (ootrr-keys) installed and switched on")
        if load_dir is not None:
            test_mod = load_dir / "OoTRR-test"
            dest = load_dir / mod_name
            try:
                if test_mod.exists():
                    shutil.rmtree(test_mod)
                    print("Ancien mod de test OoTRR-test supprimé (il modifiait les mêmes fichiers).")
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(mod_dir, dest)
            except PermissionError:
                raise SystemExit("Erreur : fichiers du mod verrouillés. Ferme Eden (ou le jeu) puis relance la commande.")
            others = [p.name for p in load_dir.iterdir() if p.is_dir() and p.name != mod_name]
            print(f"Mod installé dans Eden : {dest}")
            if others:
                print(f"Attention : autres mods présents pour ce jeu ({', '.join(others)}). "
                      "S'ils modifient les mêmes fichiers, désactive-les.")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="ootrr", description="Randomizer Ocarina of Time Remake")
    p.add_argument("--seed", help="nombre ou texte ; aléatoire si absent")
    p.add_argument("--settings", help="fichier JSON de réglages")
    p.add_argument("--set", action="append", default=[], metavar="NOM=VALEUR", help="surcharge un réglage")
    p.add_argument("--out", default="output", help="dossier du spoiler et du patch (défaut : output)")
    p.add_argument("--no-spoiler", action="store_true", help="ne pas écrire le spoiler log")
    p.add_argument("--romfs", help="game RomFS (extracted updates\\...\\romfs folder, or a Longshot 4 profile folder): "
                   "builds the mod")
    p.add_argument("--install", action="store_true", help="installe le mod dans Eden (nécessite --romfs)")
    p.add_argument("--mod-name", default="OoTRR", help="nom du dossier du mod (défaut : OoTRR)")
    p.add_argument("--mod-out", help="copie aussi le mod dans ce dossier")
    p.add_argument("--color", action="append", default=[], metavar="PART=#RRGGBB",
                   help="cosmetic colour, repeatable (PART=random: drawn by the seed); parts: "
                        + ", ".join(cosmetics.PARTS))
    p.add_argument("--music", choices=music_mod.MODES, default="vanilla",
                   help="cosmetic: shuffle = the game's one-file themes (Forest / Shadow / Water Temples, Bottom of the "
                        "Well, towns' houses, bosses...) play in the place of one another, drawn by the seed")
    p.add_argument("--music-theme", action="append", default=[], metavar="THEME=CHOICE",
                   help="cosmetic, repeatable: THEME=random (trades its song), THEME=vanilla (keeps it) or THEME=OTHER "
                        "(plays OTHER's song); the themes not named follow --music. BGM_EnemyBattle=off: no battle music (the area's plays on "
                        "through fights). --list-music shows the themes")
    p.add_argument("--music-folder", type=Path, metavar="DIR",
                   help="folder of the BWAV songs a --music-theme THEME=custom:FILE.bwav plays (default: the app's "
                        "custom music folder)")
    p.add_argument("--list-music", action="store_true", help="show the themes of the music shuffle and exit")
    p.add_argument("--sound", action="append", default=[], metavar="SOUND=CHOICE",
                   help="cosmetic, repeatable: SOUND=random (another sound of its category), SOUND=vanilla, SOUND=disabled "
                        "(silent), SOUND=OTHER (plays OTHER's audio) or SOUND=custom:FILE (a file of the sounds folder). --list-sounds shows "
                        "the sounds")
    p.add_argument("--sound-folder", type=Path, metavar="DIR",
                   help="folder of the files a --sound SOUND=custom:FILE plays (default: the app's custom sounds folder)")
    p.add_argument("--list-sounds", action="store_true", help="show the sounds that can change and exit")
    p.add_argument("--test-pickup", action="append", default=[], metavar="HASH=OBJET",
                   help="test : remplace l'acteur HASH par un objet ramassable qui donne OBJET (hors logique)")
    p.add_argument("--test-chest", action="append", default=[], metavar="HASH=OBJET[@ÉVÉNEMENT]",
                   help="test : met OBJET dans le coffre HASH (hors logique), avec un événement d'ouverture optionnel")
    p.add_argument("--test-set", action="append", default=[], metavar="HASH=CHAMP=VALEUR",
                   help="test : change un champ Dynamic de l'acteur HASH (hors logique)")
    p.add_argument("--test-drop", action="append", default=[], metavar="HASH=OBJET",
                   help="test : l'ennemi HASH laisse un objet ramassable sur mesure qui donne OBJET (hors logique)")
    p.add_argument("--test-start", metavar="BANC=POINT",
                   help="test : la nouvelle partie commence ailleurs, ex. HyruleField_Child=HyruleField_FrontOfMarket")
    p.add_argument("--test-boss", action="append", default=[], metavar="DOOR=BOSS",
                   help="test: another dungeon's boss behind a boss door, e.g. \"Deku Tree=Water Temple\" (outside logic)")
    p.add_argument("--test-grotto", metavar="SPEC",
                   help="test: the grottos of an area trade rooms (LostWood), or two holes of two maps do "
                        "(LostWood:1=KokiriForest:1); outside logic")
    p.add_argument("--test-scrub", action="append", default=[], metavar="HASH=OBJET[:PRIX]",
                   help="test : la Peste Mojo HASH vend OBJET une seule fois (hors logique)")
    p.add_argument("--test-give", action="append", default=[], metavar="OBJET",
                   help="test : objet ajouté à l'inventaire de départ (hors logique)")
    p.add_argument("--test-flag", action="append", default=[], metavar="NOM=VALEUR",
                   help="test : valeur d'un drapeau GameData au début d'une nouvelle partie")
    p.add_argument("--plando", metavar="FILE",
                   help="plandomizer file (ootrr/plando.py): chosen placements, start and settings; --seed and --set "
                        "override the file")
    p.add_argument("--check", action="store_true", help="valider les données et quitter")
    p.add_argument("--list-settings", action="store_true", help="afficher les réglages disponibles")
    p.add_argument("--version", action="version", version=f"ootrr {__version__}")
    args = p.parse_args(argv)
    try:
        colours = cosmetics.parse(args.color)
    except ValueError as exc:
        p.error(str(exc))

    try:
        music_choices = music_mod.parse_choices(args.music_theme)
    except ValueError as exc:
        p.error(str(exc))
    try:
        sound_choices = sounds_mod.parse_choices(args.sound)
    except ValueError as exc:
        p.error(str(exc))
    if args.list_sounds:
        for category, title in sounds_mod.categories().items():
            print(title)
            for key, sound in sounds_mod.sounds().items():
                if sound["category"] == category:
                    print(f"  {key:18} {sound['label']} ({len(sound['entries'])} entries)")
        return 0
    if args.list_music:
        for theme in music_mod.ZONES:
            members = music_mod.GROUPS.get(theme, (theme,))
            print(f"{theme:30} {music_mod.label(theme)} ({sum(len(music_mod.THEMES[m].streams) for m in members)} files)")
        return 0

    if args.list_settings:
        for name, (default, allowed, desc) in settings_mod.SETTINGS.items():
            choices = ", ".join(allowed) if isinstance(allowed, tuple) else allowed.__name__
            print(f"{name:<22} défaut={default!r:<12} [{choices}]\n{'':<22} {desc}")
        return 0
    if args.install and not args.romfs:
        p.error("--install nécessite --romfs")

    plando = None
    start_items = []
    if args.plando:
        from . import plando as plando_mod
        try:
            plando = plando_mod.load(args.plando)
        except plando_mod.PlandoError as exc:
            print(f"Erreur : {exc}", file=sys.stderr)
            return 2
        if args.seed is None and plando.get("seed"):
            args.seed = str(plando["seed"])
        # file settings first, then --set (the command line wins)
        args.set = [f"{k}={json.dumps(v) if isinstance(v, bool) else v}" for k, v in plando.get("settings", {}).items()
                    ] + list(args.set)
    try:
        settings = settings_mod.load(args.settings, args.set)
        world = World(settings)
    except (settings_mod.SettingsError, DataError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2

    if args.check:
        print(f"Données valides : {len(world.regions)} régions, {len(world.locations)} lieux "
              f"({len(world.shuffled_locations())} coffres mélangés, {len(world.fixed_locations())} fixes), "
              f"{len(world.events)} événements, {len(world.items)} objets.")
        return 0

    if args.romfs:
        bad = settings_mod.unsupported_by_patcher(settings)
        if bad:
            print(f"Erreur : le patcher ne sait pas encore modifier le jeu pour {', '.join(bad)}. "
                  "Garde les valeurs par défaut pour générer un mod jouable.", file=sys.stderr)
            return 2

    seed = seed_to_int(args.seed)
    from .starting import resolve
    resolved = settings_mod.build(resolve(settings, seed))  # âge et point d'apparition tirés par la seed
    if plando is not None:
        try:
            resolved = plando_mod.apply_start(resolved, plando.get("spawn"))
        except plando_mod.PlandoError as exc:
            print(f"Erreur : {exc}", file=sys.stderr)
            return 2
    if resolved != settings:
        world = World(resolved)
    if plando is not None:
        errors = plando_mod.validate(world, plando.get("placements", {}))
        start_items = list(plando.get("start_items", []))
        errors.extend(plando_mod.validate_start_items(world, start_items))
        if errors:
            print("Erreur : plando invalide :\n  " + "\n  ".join(errors), file=sys.stderr)
            return 2
        world.plando = dict(plando.get("placements", {}))
    t0 = time.perf_counter()
    # Start items can remove many of the few ground items that shuffled scrub checks accept.
    max_attempts = 100 if (start_items or world.starting_with) and world.settings.get("shuffle_scrubs") else 20
    try:
        result = generate(world, seed, max_attempts=max_attempts, starting_items=start_items)
    except FillError as exc:
        print(f"Seed {seed} : {exc}", file=sys.stderr)
        return 1
    spoiler = spoiler_mod.build(world, result)
    test_bosses = dict(entry.split("=", 1) for entry in args.test_boss or [])  # outside the logic
    patch = build_patch(world, result, spoiler["hash"], bosses=test_bosses)
    if patch.get("hints"):
        spoiler["hints"] = spoiler_mod.hint_lines(patch["hints"])

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"OoTRR_{seed}_{spoiler['hash']}"
    (out_dir / f"{stem}_patch.json").write_text(json.dumps(patch, indent=2, ensure_ascii=False), encoding="utf-8")
    if not args.no_spoiler:
        (out_dir / f"{stem}_spoiler.txt").write_text(spoiler_mod.to_text(spoiler), encoding="utf-8")
    print(f"Seed {seed}  hash {spoiler['hash']}  {len(spoiler['playthrough'])} sphères  "
          f"({result.attempts} essai(s), {time.perf_counter() - t0:.2f}s) -> {out_dir / stem}_*")
    print("Hash symbols: " + " · ".join(spoiler["hash_symbols"]))
    if not spoiler["beatable"]:
        print("Warning: this seed cannot be finished according to the logic (logic = none).")

    if args.romfs:
        build_mod(patch, Path(args.romfs), args.mod_name, args.install,
                  Path(args.mod_out) if args.mod_out else None, args.test_pickup, args.test_chest, args.test_set, args.test_flag, args.test_drop, args.test_start, args.test_give, args.test_scrub,
                  cosmetics.resolve(colours, seed),  # colours set to random: drawn by the seed
                  args.music, music_choices, music_folder=args.music_folder,
                  sound_choices=sound_choices, sound_folder=args.sound_folder, test_grotto=args.test_grotto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
