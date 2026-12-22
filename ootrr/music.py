"""Shuffled music (`--music shuffle`): the game's themes play in the place of one another.

Each stream of the game is a looping stereo file, `Sound/Resource/Stream/<BGM name>.bwav` (DSP-ADPCM, 48 kHz; not
listed in the RESTBL). The mod ships a stream under the name of another one, so the game plays the other song where it
asks for the first one **[game, 2026-12-21: validated for the one-file themes]**. `Sound/Resource/BGM_Static.bars` also
holds, for every stream, a copy of the BWAV header (168 bytes for a stereo stream) (decoding coefficients, loop points, data offsets) and the
game decodes the stream with that one: the header block is swapped together with its file.

A theme is a **set** of streams: one file for a temple or a house, but an intro and several layers that play together
for the others (Deku Tree, Ice Cavern, Ganon's Castle, the Kokiri Forest, the towns, the Gerudo Fortress...), and the
time-of-day variants of a town are sets of their own. Sets trade places, in a random cycle. A set takes the streams of
another one, in order: its intro gets the other's intro (or silence), its layers get the other's layers one by one
(**[to validate in game]**: a layer with no counterpart plays silence, a layer left over is not played).

Not moved: jingles and cutscene music (their length times the scene), the field's generated music, the Fire Temple's
rhythm sections, Malon's singing, Jabu-Jabu's roars. Two pools never mix: places and fights.
The enemy battle theme can also be turned off (choice OFF): the place's music then plays on through fights.
Not part of the settings nor of the seed: two players of the same race can use different music. The draw only depends
on the seed, so the same seed gives the same music.
"""

from __future__ import annotations

import json
import random
import re
import shutil
import struct
from dataclasses import dataclass
from pathlib import Path

STREAM_DIR = "Sound/Resource/Stream"
BARS = "Sound/Resource/BGM_Static.bars.zs"
# a stereo stream that is in no theme: its header and a zeroed copy of its data are silence. It must loop slowly: the first
# silence, a 1.3 s jingle, crackled in game (every silent layer restarted 0.8 times a second, 12 of them in the Deku Tree)
SILENCE_TEMPLATE = "BGM_Dm_DeathMtTrail_0025"  # 16 s, like the layers it stands for
MODES = ("vanilla", "shuffle")


@dataclass(frozen=True)
class Theme:
    pool: str  # themes of one pool trade places
    intro: tuple[str, ...] = ()  # streams that play first (the intro of a time of day)
    body: tuple[str, ...] = ()  # the looping layers, the main one first
    same: tuple[str, ...] = ()  # other files with the very same content as body[0] (shops that share a song)
    entries: tuple[str, ...] = ()  # BGM entries of bgm.Product.111.byml driven by a graph of sections (see GRAPH_BGM)
    graph_keys: tuple[str, ...] = ()  # the graph's Asset nodes that play body[0] (none given: all of them)
    # sections the game plays one after the other (not layers): each one gets the song, and its node lasts the song
    lead: tuple[str, ...] = ()
    song: str = ""  # the stream that is the theme's song as a source (none given: body[0])

    @property
    def source(self) -> str | None:
        return self.song or (self.body[0] if self.body else None)

    @property
    def streams(self) -> tuple[str, ...]:
        return self.intro + self.body + self.same


def _shared(pool: str, key: str, *names: str) -> dict[str, Theme]:
    """One theme for files that hold one and the same song: the first is the theme's stream, the others copies of it."""
    return {key: Theme(pool, body=(names[0],), same=tuple(names[1:]))}


def _graph(pool: str, key: str, carrier: str, *entries: str) -> dict[str, Theme]:
    """A theme whose song is a graph of sections (Hyrule Field, Lon Lon Ranch...). As a source it is `carrier`, one looping
    stream; as a destination its entries are rewritten to play `carrier` (which then holds the other song)."""
    return {key: Theme(pool, body=(carrier,), entries=entries)}


def _one(pool: str, *names: str) -> dict[str, Theme]:
    return {n: Theme(pool, body=(n,)) for n in names}


def _numbered(prefix: str, count: int, first: int = 1) -> tuple[str, ...]:
    return tuple(f"{prefix}{i:02d}" for i in range(first, first + count))


def _layers() -> dict[str, Theme]:
    themes: dict[str, Theme] = {}
    k = "BGM_Kokiri_"
    day = _numbered(k + "Daytime_", 4)
    themes["kokiri_day"] = Theme("places", (k + "Daytime_Intro",), day, lead=day, song=day[1])
    themes["kokiri_morning"] = Theme("places", body=(k + "Morning",), lead=(k + "Morning",))
    themes["kokiri_evening"] = Theme("places", body=(k + "Evening",), lead=(k + "Evening",))
    night = _numbered(k + "Night_", 2)
    themes["kokiri_night"] = Theme("places", (k + "Night_Intro",), night, lead=night)
    for age in ("Adult", "Child"):
        v = f"BGM_KakarikoVillage_{age}_"
        for time, count in (("Daytime", 4), ("Evening", 2), ("Morning", 2), ("Night", 3)):
            sections = _numbered(f"{v}{time}_", count)  # the first one is often a short opening
            longest = {"Daytime": 3, "Morning": 0}.get(time, count - 1)
            themes[f"kakariko_{age.lower()}_{time.lower()}"] = Theme("places", body=sections, lead=sections,
                                                                     song=sections[longest])
    m = "BGM_Market_"
    day = _numbered(m + "DayTime_", 3)
    themes["market_day"] = Theme("places", (m + "DayTime_Intro",), day, lead=day, song=day[1])
    themes["market_afternoon"] = Theme("places", body=(m + "Afternoon",), lead=(m + "Afternoon",))
    themes["market_morning"] = Theme("places", body=(m + "EarlyMorning",), lead=(m + "EarlyMorning",))
    evening = _numbered(m + "Evening_", 5)
    themes["market_evening"] = Theme("places", (m + "Evening_Intro",), evening, lead=evening, song=evening[4])
    g = "BGM_GerudoFortress_"
    day = _numbered(g + "Daytime_", 3)
    themes["gerudo_day"] = Theme("places", (g + "Daytime_Intro",), day, lead=day)
    themes["gerudo_evening"] = Theme("places", body=(g + "Evening",), lead=(g + "Evening",))
    morning = _numbered(g + "Morning_", 2)
    themes["gerudo_morning"] = Theme("places", body=morning, lead=morning)
    night = _numbered(g + "Night_", 3)
    themes["gerudo_night"] = Theme("places", (g + "Night_Intro",), night, lead=night)
    d = "BGM_InsideTheDekuTree_"  # layers in the order of their sections: a short theme keeps whole sections
    melody = _numbered(d + "Melody_", 3)  # one branch of the graph per role, its sections one after the other
    themes["deku_tree"] = Theme("places", body=tuple(f"{d}{role}_{i:02d}" for i in range(1, 4)
                                                      for role in ("Melody", "Low", "WoodenNoise", "Air")) + (d + "Air_04",),
                                lead=melody, song=melody[1])
    c = "BGM_IceCavern_"
    themes["ice_cavern"] = Theme("places", body=(c + "Base",) + tuple(
        x for i in range(1, 5) for x in (f"{c}{i:02d}", f"{c}Noise{i:02d}")))
    q = "BGM_InsideGanonCastle_"
    themes["ganon_castle"] = Theme("places", body=("BGM_InsideGanonCastle",) + tuple(
        f"{q}{part}{i:02d}" for part, count in (("A", 4), ("B", 5), ("C", 7)) for i in range(1, count + 1)))
    u = "BGM_Dungeon_"  # the generic dungeon theme (Dodongo's Cavern, **[to check in game]** who else); the two long beds first
    themes["dungeon"] = Theme("places", body=tuple(u + x for x in (
        "Pad", "Other", "Chime_01", "Chime_02", "Chime_03", "Chime_04", "Violin_01", "Violin_02", "Violin_03",
        "Violin_04", "Violin_05", "ViolinChime", "Irony_01", "Irony_02", "Irony_03", "Irony_Cymbow", "Cymbow",
        "TambaLoop_01", "TambaLoop_02", "Zombie", "Zombie2")))
    # LostWood_0 only plays while Saria is followed by ocarina; the woods themselves play 1 and 3 to 7
    themes["lost_woods"] = Theme("places", body=tuple(f"BGM_LostWood_{i}" for i in range(8)),
                                 lead=("BGM_LostWood_0", "BGM_LostWood_1"), song="BGM_LostWood_1")
    themes["spirit_temple"] = Theme("places", ("BGM_SpiritTemple_Intro",), ("BGM_SpiritTemple_Loop",))
    o = "BGM_GanonTower_"  # the 53 s layers, the organ first
    themes["ganon_tower"] = Theme("places", body=tuple(f"{o}Organ_{i:02d}" for i in range(1, 5)) +
                                  tuple(f"{o}Other_{i:02d}" for i in range(1, 6)))
    themes["jabu_jabu"] = Theme("places", ("BGM_InsideJabuJabuBelly_Intro",), ("BGM_InsideJabuJabuBelly_Main",))
    themes["volvagia"] = Theme("fights", ("BGM_DungeonBoss_Volvagia_Intro",), ("BGM_DungeonBoss_Volvagia_Main",))
    return themes


# {theme: its streams}. The single-file themes are every one a looping file of at least 40 seconds.
THEMES: dict[str, Theme] = {
    **_one("places", "BGM_BottomOfTheWell", "BGM_Drugstore", "BGM_ForestTemple", "BGM_ShadowTemple",
           "BGM_WaterTemple", "BGM_GoronCity", "BGM_ZoraDomain", "BGM_ZoraDomain_Frozen", "BGM_House",
           "BGM_GreatFairyFountain", "BGM_HyruleGarden", "BGM_ZeldaGarden", "BGM_SacredForestMeadow", "BGM_Kaepora",
           "BGM_ShrineOfTime_Adult", "BGM_ShrineOfTime_Child"),
    **_one("fights", "BGM_EnemyBattle", "BGM_MiddleBoss", "BGM_DungeonBoss", "BGM_DungeonBoss_Dinasour",
           "BGM_DungeonBoss_Ganondorf", "BGM_DungeonBoss_Ganon", "BGM_DungeonBoss_Ganon_Latter"),
    # one-file themes added 2026-12-21 (shops, mini-games, windmill, Epona, fishing...), **to validate in game**
    **_one("places", "BGM_Shop_Desert", "BGM_Shop_GoronCity", "BGM_MiniGameShop", "BGM_MiniGameShop_Bombchu",
           "BGM_MiniGameShop_KakarikoVillage_TargetGame", "BGM_MiniGameShop_TreasureBoxGame", "BGM_MiniGame",
           "BGM_WindmillHouse_Adult", "BGM_WindmillHouse_Child", "BGM_Horse_MainLoop", "BGM_FishingBattle",
           "BGM_KokiriForest", "BGM_GreatFairyFountain_NoIntro", "BGM_ZeldaGarden_FirstVisit"),
    **_shared("places", "BGM_Shop_KakarikoVillage", "BGM_Shop_KakarikoVillage", "BGM_Shop_KakarikoVillage_Medicine",
              "BGM_Shop_KokiriForest", "BGM_Shop_ZoraDomain"),
    **_shared("places", "BGM_Shop_Market", "BGM_Shop_Market", "BGM_Shop_Market_Bombchu", "BGM_Shop_Market_Mask",
              "BGM_Shop_Market_Medicine", "BGM_Shop_Speaker"),
    **_shared("places", "BGM_Shop_ScrubBusiness", "BGM_Shop_ScrubBusiness", "BGM_Shop_SurfaceFair"),
    # a theme driven by a graph of sections: the graph is kept and every Asset node plays one stream (validated in game for
    # the field; a graph reduced to a single node stayed silent; the escape from Ganon's Tower is not shuffled)
    **_graph("places", "hyrule_field", "BGM_SEQ_FIELDRM0", "BGM_HyruleField", "BGM_HyruleField_Garden",
             "BGM_HyruleField_ZoraFountain"),
    # Lon Lon Ranch: a Fork runs the Close and Far copies together, so every node plays one stream of the entry's own
    # (**to validate in game**)
    **_graph("places", "lon_lon_child", "BGM_LonLonRanch_Close_02", "BGM_LonLonRanch_Child"),
    **_graph("places", "lon_lon_adult", "BGM_LonLonRanch_Adult_02", "BGM_LonLonRanch_Adult"),
    # the Fire Temple: Intro + Noise + Main run together in its graph (Main and Gong alternate, with voices and rhythm
    # sections at random). Its streams take the layers of the other song (or silence); Main and Gong play the first one for its
    # whole length (**to validate in game**)
    "fire_temple": Theme("places", ("BGM_FireTemple_Intro",),
                         ("BGM_FireTemple_Main", "BGM_FireTemple_Noise", "BGM_FireTemple_Voice01", "BGM_FireTemple_Voice02",
                          "BGM_FireTemple_RhythmStart", "BGM_FireTemple_RhythmEnd"), entries=("BGM_FireTemple",),
                         graph_keys=("BGM_FireTemple_Intro", "BGM_FireTemple_Main", "BGM_FireTemple_Gong")),
    **_layers(),
}


# zones with a variant for every time of day (or every age) are one zone in the app: the zone's first theme is its song as
# a source, and as a destination every theme of the zone plays the same song
GROUPS: dict[str, tuple[str, ...]] = {
    "kokiri": ("kokiri_day", "kokiri_morning", "kokiri_evening", "kokiri_night"),
    "kakariko_child": tuple(f"kakariko_child_{t}" for t in ("daytime", "morning", "evening", "night")),
    "kakariko_adult": tuple(f"kakariko_adult_{t}" for t in ("daytime", "morning", "evening", "night")),
    "market": ("market_day", "market_morning", "market_afternoon", "market_evening"),
    "gerudo": ("gerudo_day", "gerudo_morning", "gerudo_evening", "gerudo_night"),
    "lon_lon_ranch": ("lon_lon_child", "lon_lon_adult"),
}
HIDDEN = {m for members in GROUPS.values() for m in members[1:]}  # themes the app does not list: their zone's first does
ZONES: list[str] = [next((g for g, m in GROUPS.items() if m[0] == t), t) for t in THEMES if t not in HIDDEN]


# the names the app shows (Music tab), in the order of THEMES
LABELS: dict[str, str] = {
    "BGM_BottomOfTheWell": "Bottom of the Well", "BGM_Drugstore": "Potion Shop (Drugstore)",
    "BGM_ForestTemple": "Forest Temple", "BGM_ShadowTemple": "Shadow Temple", "BGM_WaterTemple": "Water Temple",
    "BGM_GoronCity": "Goron City", "BGM_ZoraDomain": "Zora's Domain", "BGM_ZoraDomain_Frozen": "Zora's Domain (frozen)",
    "BGM_House": "Houses", "BGM_GreatFairyFountain": "Great Fairy Fountain", "BGM_HyruleGarden": "Hyrule Garden",
    "BGM_ZeldaGarden": "Zelda's Garden", "BGM_SacredForestMeadow": "Sacred Forest Meadow", "BGM_Kaepora": "Kaepora Gaebora",
    "BGM_ShrineOfTime_Adult": "Temple of Time (adult)", "BGM_ShrineOfTime_Child": "Temple of Time (child)",
    "BGM_EnemyBattle": "Enemy battle", "BGM_MiddleBoss": "Mini-boss", "BGM_DungeonBoss": "Dungeon boss",
    "BGM_DungeonBoss_Dinasour": "King Dodongo", "BGM_DungeonBoss_Ganondorf": "Ganondorf",
    "kokiri_day": "Kokiri Forest (day)", "kokiri_morning": "Kokiri Forest (morning)",
    "kokiri_evening": "Kokiri Forest (evening)", "kokiri_night": "Kokiri Forest (night)",
    "kakariko_adult_daytime": "Kakariko, adult (day)", "kakariko_adult_evening": "Kakariko, adult (evening)",
    "kakariko_adult_morning": "Kakariko, adult (morning)", "kakariko_adult_night": "Kakariko, adult (night)",
    "kakariko_child_daytime": "Kakariko, child (day)", "kakariko_child_evening": "Kakariko, child (evening)",
    "kakariko_child_morning": "Kakariko, child (morning)", "kakariko_child_night": "Kakariko, child (night)",
    "market_day": "Market (day)", "market_afternoon": "Market (afternoon)", "market_morning": "Market (morning)",
    "market_evening": "Market (evening)", "gerudo_day": "Gerudo Fortress (day)",
    "gerudo_evening": "Gerudo Fortress (evening)", "gerudo_morning": "Gerudo Fortress (morning)",
    "gerudo_night": "Gerudo Fortress (night)", "deku_tree": "Inside the Deku Tree",
    "ice_cavern": "Ice Cavern", "ganon_castle": "Ganon's Castle", "dungeon": "Dodongo's Cavern, Gerudo Training Ground",
    "lost_woods": "Lost Woods", "spirit_temple": "Spirit Temple", "jabu_jabu": "Jabu-Jabu's Belly",
    "volvagia": "Volvagia", "lon_lon_child": "Lon Lon Ranch (child)", "lon_lon_adult": "Lon Lon Ranch (adult)",
    "lon_lon_ranch": "Lon Lon Ranch",
    "kokiri": "Kokiri Forest", "kakariko_child": "Kakariko (child)", "kakariko_adult": "Kakariko (adult)",
    "market": "Market", "gerudo": "Gerudo Fortress",
    "ganon_tower": "Ganon's Tower", "hyrule_field": "Hyrule Field", "fire_temple": "Fire Temple",
    "BGM_DungeonBoss_Ganon": "Ganon (first phase)", "BGM_DungeonBoss_Ganon_Latter": "Ganon (second phase)",
    "BGM_Shop_Desert": "Shop (Desert Colossus)", "BGM_Shop_GoronCity": "Shop (Goron City)",
    "BGM_Shop_KakarikoVillage": "Shops (Kakariko, Kokiri, Zora)", "BGM_Shop_Market": "Shops (Market)",
    "BGM_Shop_ScrubBusiness": "Business Scrub shop", "BGM_MiniGameShop": "Mini-game: Bombchu Bowling alley",
    "BGM_MiniGameShop_Bombchu": "Mini-game: Bombchu", "BGM_MiniGameShop_KakarikoVillage_TargetGame": "Mini-game: shooting gallery",
    "BGM_MiniGameShop_TreasureBoxGame": "Mini-game: Treasure Chest Shop", "BGM_MiniGame": "Mini-game",
    "BGM_WindmillHouse_Adult": "Windmill (adult)", "BGM_WindmillHouse_Child": "Windmill (child)",
    "BGM_Horse_MainLoop": "Epona", "BGM_FishingBattle": "Fishing pond", "BGM_KokiriForest": "Kokiri Forest (single file)",
    "BGM_GreatFairyFountain_NoIntro": "Great Fairy Fountain (no intro)", "BGM_ZeldaGarden_FirstVisit": "Zelda's Garden (first visit)",
}


def label(theme: str) -> str:
    return LABELS.get(theme, theme)


def stream_file(name: str) -> str:
    return f"{STREAM_DIR}/{name}.bwav"


def all_streams() -> list[str]:
    return [s for theme in THEMES.values() for s in theme.streams]


def romfs_files() -> set[str]:
    """Every file the shuffle reads (kept from a Longshot install, see longshot_profile.extra_assets)."""
    return {stream_file(n) for n in [*all_streams(), SILENCE_TEMPLATE]} | {BARS, GRAPH_BGM}


def check_mode(mode: str) -> str:
    if mode not in MODES:
        raise ValueError(f"music: one of {', '.join(MODES)} expected, got {mode!r}")
    return mode


# a theme's choice: RANDOM (it trades its song with the other random themes), ORIGINAL (it keeps its own), or the
# name of the theme whose song it plays (the same theme may be chosen in several places)
RANDOM, ORIGINAL = "random", "vanilla"
# BATTLE can also be OFF: no battle music at all
OFF, BATTLE = "off", "BGM_EnemyBattle"
# or "custom:<file>": a BWAV file of the player's music folder (see custom_dir) plays instead
CUSTOM = "custom:"


def custom_dir() -> Path:
    """The folder of the player's own BWAV songs, where the app's Music tab imports them."""
    from .tools.longshot_support import app_data_dir
    return app_data_dir() / "OoTRR" / "custom_music"


def is_custom(choice: str) -> bool:
    return choice.startswith(CUSTOM) and len(choice) > len(CUSTOM)


def custom_file(folder: Path, choice: str) -> Path | None:
    """The file of a "custom:" choice inside `folder` (None if it leaves the folder)."""
    path = (folder / choice[len(CUSTOM):]).resolve()
    return path if folder.resolve() in path.parents else None


def custom_songs(folder: Path | None = None) -> list[str]:
    """The "custom:" choices of every .bwav file in the folder (subfolders included), sorted."""
    folder = folder or custom_dir()
    if not folder.is_dir():
        return []
    return sorted(f"{CUSTOM}{p.relative_to(folder).as_posix()}" for p in folder.rglob("*.bwav"))


def custom_name(choice: str) -> str:
    """What the app shows for a "custom:" choice: the file's name without the extension."""
    return Path(choice[len(CUSTOM):]).stem


def check_choices(choices: dict[str, str] | None) -> dict[str, str]:
    """The choices of a player, {theme: RANDOM, ORIGINAL or a theme}, checked."""
    choices = dict(choices or {})
    for theme, choice in choices.items():
        if theme not in THEMES and theme not in GROUPS:
            raise ValueError(f"music: unknown theme {theme!r} (--list-music shows them)")
        if choice == OFF and theme == BATTLE:
            continue
        if choice not in (RANDOM, ORIGINAL) and choice not in THEMES and choice not in GROUPS and not is_custom(choice):
            raise ValueError(f"music: {theme}={choice!r}: {RANDOM}, {ORIGINAL}, a theme (--list-music) or "
                             f"{CUSTOM}FILE expected")
    return choices


def expand(choices: dict[str, str]) -> dict[str, str]:
    """The choices over the themes: a zone's choice goes to every theme of the zone, a zone as a song is its first theme."""
    out = {}
    for theme, choice in choices.items():
        choice = GROUPS[choice][0] if choice in GROUPS else choice
        for member in GROUPS.get(theme, (theme,)):
            out[member] = choice
    return out


def valid_saved(saved: dict | None) -> dict[str, str]:
    """{theme: RANDOM or a theme} kept from saved choices: unknown themes, bad values, ORIGINAL and a theme that plays its
    own song are dropped."""
    if not isinstance(saved, dict):
        return {}
    firsts = {m[0]: g for g, m in GROUPS.items()}
    result = {}
    for theme, choice in saved.items():  # a choice saved for a zone's first theme (before the zones) is the zone's
        theme = firsts.get(theme, theme)
        if (theme in THEMES or theme in GROUPS) and theme not in HIDDEN and isinstance(choice, str) and choice != theme \
                and (choice == RANDOM or choice in THEMES or choice in GROUPS or is_custom(choice)
                     or (choice == OFF and theme == BATTLE)):
            result[theme] = choice
    return result


def app_choices(config: Path | None = None) -> dict[str, str]:
    """The choices of the desktop app's Music tab: what multiworld and Archipelago builds use."""
    if config is None:
        from .tools.longshot_support import app_data_dir
        config = app_data_dir() / "OoTRR" / "longshot_app.json"
    try:
        return valid_saved(json.loads(config.read_text(encoding="utf-8")).get("music"))
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def parse_choices(entries: list[str] | None) -> dict[str, str]:
    """`THEME=CHOICE` command line values -> {theme: choice}."""
    choices = {}
    for entry in entries or []:
        theme, _, choice = entry.partition("=")
        choices[theme.strip()] = choice.strip()
    return check_choices(choices)


def draw(seed: int | str, available: set[str] | None = None, choices: dict[str, str] | None = None,
         default: str = RANDOM) -> dict[str, str]:
    """{theme: theme whose song it plays} for this seed. The themes left at RANDOM (`default` for those with no
    choice) are turned, pool by pool, into one random cycle, so each gets another one's song; those set to a theme play
    its song; ORIGINAL ones are not in the result. `available` (stream names): a theme with a stream missing is left
    out, and no theme plays the song of a missing one."""
    choices = expand(check_choices(choices))
    here = [n for n, t in THEMES.items() if available is None or set(t.streams) <= available]
    mapping: dict[str, str] = {}
    for theme in here:
        choice = choices.get(theme, default)
        if choice in THEMES and choice != theme and choice in here and choice not in HIDDEN:
            mapping[theme] = choice
    for pool in dict.fromkeys(t.pool for t in THEMES.values()):  # a zone draws once: its first theme stands for it
        names = [n for n in here if THEMES[n].pool == pool and n not in HIDDEN and choices.get(n, default) == RANDOM]
        if len(names) < 2:
            continue
        order = random.Random(f"music:{pool}:{seed}").sample(names, len(names))
        for i, name in enumerate(order):
            mapping[name] = order[(i + 1) % len(order)]
    for members in GROUPS.values():
        for member in members[1:]:
            if members[0] in mapping and member in here:
                mapping[member] = mapping[members[0]]
    return mapping


def draw_custom(seed: int | str, themes: list[str], songs: list[str]) -> dict[str, str]:
    """{theme: "custom:" song} for the themes left at RANDOM: the player's songs count like the game's own. Each song of
    the game or of the folder is as likely as another, so a big folder takes most of the themes; a song plays once."""
    songs = list(songs)
    if not songs or not themes:
        return {}
    rng = random.Random(f"music:custom:{seed}")
    chance = len(songs) / (len(songs) + len(themes))  # this theme's song is one of len(themes) game songs
    result: dict[str, str] = {}
    for theme in rng.sample(themes, len(themes)):
        if songs and rng.random() < chance:
            result[theme] = songs.pop(rng.randrange(len(songs)))
    return result


def streams_of(mapping: dict[str, str], custom: dict[str, str] | None = None) -> dict[str, str | None]:
    """{stream: stream whose song it plays, or None for silence} for a draw: intros go to intros, layers to layers
    in order (a layer with no counterpart is silent, a theme's extra layers are not used). Sections played one after the
    other (`Theme.lead`) all get the song, and a theme made of sections gives its one song. `custom` {theme: "custom:"
    choice}: the player's song plays on the theme's first layer and its sections, every other stream is silent."""
    result: dict[str, str | None] = {}
    for theme, song in (custom or {}).items():
        dest = THEMES[theme]
        for name in dest.intro:
            result[name] = song  # a silent intro would delay the song by its own length
        for i, name in enumerate(dest.body):
            result[name] = song if i == 0 or name in dest.lead else None
        for name in dest.same:
            result[name] = song
    for theme, source in mapping.items():
        dest, src = THEMES[theme], THEMES[source]
        layers = (src.source,) if src.lead else src.body
        for i, name in enumerate(dest.intro):
            # no intro to give: the song itself (a silent intro would delay the song by the intro's length, ~20 s)
            result[name] = src.intro[i] if i < len(src.intro) else src.source
        for i, name in enumerate(dest.body):
            result[name] = src.source if name in dest.lead else layers[i] if i < len(layers) else None
        for name in dest.same:
            result[name] = src.source
    return result


def header_blocks(bars: bytes) -> dict[str, tuple[int, int]]:
    """{stream: (offset, size)} of the BWAV header each BGM entry of BGM_Static.bars holds."""
    if bars[:4] != b"BARS":
        raise ValueError("BGM_Static.bars: not a BARS file")
    count = struct.unpack_from("<I", bars, 0xC)[0]
    table = 0x10 + 4 * count
    entries = [struct.unpack_from("<II", bars, table + 8 * i) for i in range(count)]
    cuts = sorted({x for e in entries for x in e} | {len(bars)})
    blocks = {}
    for meta, asset in entries:
        end = cuts[cuts.index(meta) + 1]
        # the stream's name is the last BGM_ string of its AMTA metadata (a label can come first: BGM_RONRON, BGM_FireTemple)
        names = re.findall(rb"BGM_[A-Za-z0-9_]+", bars[meta:end])
        if names and bars[asset:asset + 4] == b"BWAV":
            channels = struct.unpack_from("<H", bars, asset + 0xE)[0]
            header = 0x10 + 0x4C * channels  # 168 bytes for a stereo stream (some blocks are padded up to 192)
            blocks[names[-1].decode()] = (asset, min(header, cuts[cuts.index(asset) + 1] - asset))
    return blocks


GRAPH_BGM = "Sound/Bgm/bgm.Product.111.byml.zs"


class _BymlPatch:
    """In-place edits of the leaves of a BYML file (version 2 to 7): the layout, the tables and every other byte stay the
    game's own. (A file rewritten with write_byml has the same content and the same node types, but the game then lost the
    Fire Temple's music: only these leaves are touched.)"""

    def __init__(self, raw: bytes):
        self.b = bytearray(raw)
        self.big = raw[:2] == b"BY"
        self.e = ">" if self.big else "<"
        self.keys = self._table(struct.unpack_from(self.e + "I", raw, 4)[0])
        self.strings = self._table(struct.unpack_from(self.e + "I", raw, 8)[0])
        self.root = struct.unpack_from(self.e + "I", raw, 12)[0]

    def _u24(self, at: int) -> int:
        return int.from_bytes(self.b[at:at + 3], "big" if self.big else "little")

    def _table(self, at: int) -> dict[str, int]:
        count = self._u24(at + 1)
        offsets = struct.unpack_from(f"{self.e}{count + 1}I", self.b, at + 4)
        out = {}
        for i in range(count):
            out[bytes(self.b[at + offsets[i]:at + offsets[i + 1]]).rstrip(b"\0").decode()] = i
        return out

    def entries(self, node: int) -> dict[int, int]:
        """{key index: offset of the (type, value) slot} of the dict at `node`."""
        count = self._u24(node + 1)
        return {self._u24(node + 4 + 8 * i): node + 4 + 8 * i + 3 for i in range(count)}

    def child(self, node: int, key: str) -> int | None:
        """The offset of the container (dict or array) named `key` in the dict at `node`."""
        slot = self.entries(node).get(self.keys.get(key, -1))
        return None if slot is None else struct.unpack_from(self.e + "I", self.b, slot + 1)[0]

    def slot(self, node: int, key: str) -> int | None:
        return self.entries(node).get(self.keys.get(key, -1))

    def array(self, node: int) -> list[int]:
        count = self._u24(node + 1)
        base = node + 4 + (count + 3) // 4 * 4
        return list(struct.unpack_from(f"{self.e}{count}I", self.b, base))

    def set_string(self, slot: int, text: str):
        self.b[slot] = 0xA0
        struct.pack_into(self.e + "I", self.b, slot + 1, self.strings[text])

    def set_float(self, slot: int, value: float):
        self.b[slot] = 0xD2
        struct.pack_into(self.e + "f", self.b, slot + 1, value)

    def string(self, slot: int) -> str | None:
        if self.b[slot] != 0xA0:
            return None
        index = struct.unpack_from(self.e + "I", self.b, slot + 1)[0]
        return next((t for t, i in self.strings.items() if i == index), None)

    def set_bool(self, slot: int, value: bool):
        self.b[slot] = 0xD0
        struct.pack_into(self.e + "I", self.b, slot + 1, int(value))

    def flag(self, slot: int | None) -> bool:
        return slot is not None and self.b[slot + 1 + (3 if self.big else 0)] != 0


def _references(patch: _BymlPatch) -> dict[int, int]:
    """{container offset: how many slots of the file point to it}. The game's files share identical containers."""
    count: dict[int, int] = {}
    seen: set[int] = set()
    stack = [patch.root]
    count[patch.root] = 1
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        if patch.b[node] == 0xC1:
            slots = list(patch.entries(node).values())
        else:
            amount = patch._u24(node + 1)
            kinds = patch.b[node + 4:node + 4 + amount]
            base = node + 4 + (amount + 3) // 4 * 4
            slots = [(base + 4 * i) - 3 for i in range(amount) if kinds[i] in (0xC0, 0xC1)]  # slot layout: type, value
            for i in range(amount):
                if kinds[i] in (0xC0, 0xC1):
                    target = struct.unpack_from(patch.e + "I", patch.b, base + 4 * i)[0]
                    count[target] = count.get(target, 0) + 1
                    stack.append(target)
            continue
        for slot in slots:
            if patch.b[slot] in (0xC0, 0xC1):
                target = struct.unpack_from(patch.e + "I", patch.b, slot + 1)[0]
                count[target] = count.get(target, 0) + 1
                stack.append(target)
    return count


def patch_graphs(patch: _BymlPatch, plays: dict[str, str], seconds: dict[str, float],
                 only: dict[str, tuple[str, ...]] | None = None) -> list[str]:
    """Every Asset node of the graph of each entry of `plays` ({entry: stream}) plays its stream for `seconds[stream]`, with no
    fade (the graph, its conditions and its chaining are the game's own). `only` {entry: keys}: just the Asset nodes
    playing one of these. A container shared with something else in the file is left alone. Returns the entries done."""
    bgm = patch.child(patch.root, "BGM")
    jobs: list[tuple[int, str, float, list[tuple[str, int]]]] = []
    local: dict[int, int] = {}
    for entry, stream in plays.items():
        node = patch.child(bgm, entry) if bgm else None
        nodes = patch.child(node, "Node") if node else None
        if nodes is None or stream not in patch.strings or "Second" not in patch.strings:
            continue
        for item in patch.array(nodes):
            for at in [item] + [struct.unpack_from(patch.e + "I", patch.b, slot + 1)[0]  # every container of every node
                                for slot in patch.entries(item).values() if patch.b[slot] in (0xC0, 0xC1)]:
                local[at] = local.get(at, 0) + 1
            kind = patch.slot(item, "Type")
            if kind is None or patch.string(kind) != "Asset":
                continue
            parts = [(name, patch.child(item, name)) for name in ("FadeInTime", "FadeOutTime", "Duration")]
            parts = [(name, at) for name, at in parts if at is not None]
            if (only or {}).get(entry) and patch.string(patch.slot(item, "Key")) not in only[entry]:
                continue
            jobs.append((item, stream, seconds.get(stream, 30.0), parts))
    total = _references(patch)
    done = set()
    for item, stream, length, parts in jobs:
        if local[item] != total.get(item, 0):
            continue  # a node that other entries share: not ours to change
        patch.set_string(patch.slot(item, "Key"), stream)
        for name, at in parts:
            if local[at] != total.get(at, 0):
                continue
            value = patch.slot(at, "Value")
            if name == "Duration":
                if patch.flag(patch.slot(item, "IsDurationAuto")):
                    continue
                patch.set_string(patch.slot(at, "Type"), "Second")
                patch.set_float(value, float(length))
            elif patch.b[value] == 0xD2 and struct.unpack_from(patch.e + "f", patch.b, value + 1)[0] != 0.0:
                # a negative fade-out starts the next section early: it would play the end of a song over its start
                patch.set_string(patch.slot(at, "Type"), "Second")
                patch.set_float(value, 0.0)
        done.add(stream)
    return sorted(plays) if done else []


# the Hyrule Field graph's test "the field's state is Battle" (its battle sections), and the same test of a state that
# never comes
FIELD_BATTLE = bytes.fromhex("43311b000800010106010200090101000a000400426174746c6500")
FIELD_NO_BATTLE = FIELD_BATTLE[:-7] + b"Nobatl\0"


def disable_battle(patch: _BymlPatch) -> int:
    """No battle music: the battle layers no longer suspend the place's music (their stream is silent, see write) and the
    field's graph never takes its battle sections. Returns how many places were changed."""
    done = 0
    layers = patch.child(patch.root, "Layer")
    for slot in patch.entries(layers).values() if layers is not None else ():
        suspend = patch.child(struct.unpack_from(patch.e + "I", patch.b, slot + 1)[0], "SuspendSettings")
        for item in patch.array(suspend) if suspend is not None else ():
            target = patch.slot(item, "TargetLayer")
            if target is not None and patch.string(target) in ("L_NormalBattle", "L_Sub_NormalBattle"):
                patch.set_string(target, "BGM_Silence")  # not a layer's name: nothing is suspended
                done += 1
    done += patch.b.count(FIELD_BATTLE)
    patch.b = patch.b.replace(FIELD_BATTLE, FIELD_NO_BATTLE)
    return done


def stretch_sections(patch: _BymlPatch, streams: set[str]) -> int:
    """Every Asset node of any graph that plays one of `streams` for a fixed time lasts its stream instead
    (IsDurationAuto, as the game's own looping sections do): a section holding a whole song plays it to its end. The
    durations themselves are shared between nodes of different songs, so they are not edited. Returns the nodes done."""
    bgm = patch.child(patch.root, "BGM")
    if bgm is None:
        return 0
    items: set[int] = set()
    for slot in patch.entries(bgm).values():
        nodes = patch.child(struct.unpack_from(patch.e + "I", patch.b, slot + 1)[0], "Node")
        for item in patch.array(nodes) if nodes is not None else ():
            kind = patch.slot(item, "Type")
            if kind is None or patch.string(kind) != "Asset" or patch.string(patch.slot(item, "Key")) not in streams:
                continue
            auto = patch.slot(item, "IsDurationAuto")
            if auto is not None and not patch.flag(auto):
                items.add(item)
    total = _references(patch)
    fades: dict[int, int] = {}  # {FadeOutTime container: how many of these nodes use it}
    for item in items:
        patch.set_bool(patch.slot(item, "IsDurationAuto"), True)
        at = patch.child(item, "FadeOutTime")
        if at is not None:
            fades[at] = fades.get(at, 0) + 1
    for at, users in fades.items():  # no early start of the next section over the end of the song
        value = patch.slot(at, "Value")
        if users == total.get(at, 0) and patch.b[value] == 0xD2 and "Second" in patch.strings \
                and struct.unpack_from(patch.e + "f", patch.b, value + 1)[0] != 0.0:
            patch.set_float(value, 0.0)
    return len(items)


def write_graphs(romfs: Path, out_romfs: Path, codec, plays: dict[str, str],
                 seconds: dict[str, float] | None = None, only: dict[str, tuple[str, ...]] | None = None, no_battle: bool = False,
                 sections: set[str] | None = None) -> list[str]:
    """{BGM entry: stream it plays} written into the BGM byml (the other entries are kept), and the battle music turned
    off with `no_battle`. Returns report lines."""
    source = romfs / GRAPH_BGM
    if not plays and not no_battle and not sections:
        return []
    if not source.is_file():
        return [f"music: {GRAPH_BGM} is missing, the graph themes are left alone"]
    patch = _BymlPatch(codec.decompress(source))
    done = patch_graphs(patch, plays, seconds or {}, only)
    stretched = stretch_sections(patch, sections or set())
    off = disable_battle(patch) if no_battle else 0
    dest = out_romfs / GRAPH_BGM
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(codec.compress(dest.name, bytes(patch.b)))
    report = [f"{GRAPH_BGM}: {entry} plays one stream" for entry in done]
    report += [f"{GRAPH_BGM}: {stretched} sections last their song"] if stretched else []
    return report + ([f"{GRAPH_BGM}: battle music off ({off} changes)"] if off else [])


def swap_headers(bars: bytes, streams: dict[str, str | None], custom: dict[str, bytes] | None = None) -> bytes:
    """BGM_Static.bars where each stream of `streams` holds the header of the stream whose song it plays (silence:
    the header of SILENCE_TEMPLATE; a "custom:" song: `custom[song]`, the start of its BWAV file)."""
    blocks = header_blocks(bars)
    out = bytearray(bars)
    for name, source in streams.items():
        at, size = blocks[name]
        if source is not None and is_custom(source):
            block = (custom or {})[source][:size]
            if len(block) != size:
                raise ValueError(f"{name} and {source}: headers of {size} and {len(block)} bytes")
            out[at:at + size] = block
            continue
        src, src_size = blocks[source or SILENCE_TEMPLATE]
        if size != src_size:
            raise ValueError(f"{name} and {source}: headers of {size} and {src_size} bytes")
        block = bars[src:src + size]
        out[at:at + size] = _quiet_header(block) if source is None else block
    return bytes(out)


def _quiet_header(header: bytes) -> bytes:
    """A BWAV header whose loop restarts from a silent state (the predictor scale and the two samples of history the
    decoder takes back at the loop start, 0x44 to 0x4B of each channel's record)."""
    out = bytearray(header)
    for i in range(struct.unpack_from("<H", out, 0xE)[0]):
        out[0x10 + 0x4C * i + 0x44:0x10 + 0x4C * i + 0x4C] = bytes(8)
    return bytes(out)


def silent(stream: bytes) -> bytes:
    """The same BWAV with every sample at zero (the data of every channel starts at its header's offset)."""
    channels = struct.unpack_from("<H", stream, 0xE)[0]
    start = min(struct.unpack_from("<I", stream, 0x10 + 0x4C * i + 0x34)[0] for i in range(channels))
    return _quiet_header(stream[:start]) + bytes(len(stream) - start)


def write_streams(romfs: Path, out_romfs: Path, streams: dict[str, str | None],
                  custom: dict[str, bytes] | None = None) -> list[str]:
    report = []
    for name, source in sorted(streams.items()):
        dest = out_romfs / stream_file(name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if source is None:
            dest.write_bytes(silent((romfs / stream_file(SILENCE_TEMPLATE)).read_bytes()))
        elif is_custom(source):
            dest.write_bytes(custom[source])
        else:
            shutil.copyfile(romfs / stream_file(source), dest)
        report.append(f"{stream_file(name)}: plays {source or 'silence'}")
    return report


def load_custom(folder: Path, songs: set[str]) -> tuple[dict[str, bytes], list[str]]:
    """The BWAV files of the "custom:" choices in `songs` ({choice: file bytes}) and a line for each one that cannot
    be used (missing, not a BWAV file, not stereo DSP-ADPCM like the game's streams)."""
    from .formats import bwav
    loaded, problems = {}, []
    for song in sorted(songs):
        path = custom_file(folder, song)
        try:
            if path is None or not path.is_file():
                raise ValueError("file not found")
            data = path.read_bytes()
            if len(bwav.parse(data).channels) != 2:
                raise ValueError("a stereo BWAV is needed")
            loaded[song] = data
        except (OSError, ValueError) as exc:
            problems.append(f"music: {song[len(CUSTOM):]} not used: {exc}")
    return loaded, problems


def write(romfs: Path, out_romfs: Path, codec, mode: str, seed: int | str,
          choices: dict[str, str] | None = None, custom_folder: Path | None = None) -> list[str]:
    """Write the shuffled streams and the BARS headers into the mod. Returns report lines. A theme with a file or a
    header missing from the RomFS is left alone."""
    choices = expand(check_choices(choices))
    if check_mode(mode) == "vanilla" and all(c == ORIGINAL for c in choices.values()):
        return []
    if not (romfs / BARS).is_file() or not (romfs / stream_file(SILENCE_TEMPLATE)).is_file():
        return [f"music skipped: {BARS} or {SILENCE_TEMPLATE} is missing"]
    bars = codec.decompress(romfs / BARS)
    headers = header_blocks(bars)
    present = {n for n in [*all_streams(), SILENCE_TEMPLATE] if (romfs / stream_file(n)).is_file() and n in headers}
    mapping = draw(seed, present, choices, RANDOM if mode == "shuffle" else ORIGINAL)
    wanted = {t: c for t, c in choices.items() if is_custom(c) and set(THEMES[t].streams) <= present}
    default = RANDOM if mode == "shuffle" else ORIGINAL
    drawn = draw_custom(seed, [t for t in THEMES if set(THEMES[t].streams) <= present and t not in wanted
                               and t not in HIDDEN and choices.get(t, default) == RANDOM], custom_songs(custom_folder))
    for members in GROUPS.values():  # a zone's song plays at every time of day
        if members[0] in drawn:
            drawn.update({m: drawn[members[0]] for m in members[1:] if set(THEMES[m].streams) <= present})
    custom, report = load_custom(custom_folder or custom_dir(), set(wanted.values()) | set(drawn.values()))
    wanted.update({t: c for t, c in drawn.items() if c in custom})  # a drawn song that cannot be used leaves the theme as is
    for theme in wanted:
        mapping.pop(theme, None)
    streams = streams_of(mapping, {t: c for t, c in wanted.items() if c in custom})
    no_battle = choices.get(BATTLE) == OFF and BATTLE in present
    if no_battle:
        streams[BATTLE] = None
    if not streams:
        return report + ["music: nothing to move"]
    report += write_streams(romfs, out_romfs, streams, custom)
    seconds = {}
    for carrier, song in streams.items():
        data = custom.get(song) if song and is_custom(song) else \
            (romfs / stream_file(song or SILENCE_TEMPLATE)).read_bytes()
        if data:
            from .formats import bwav
            parsed = bwav.parse(data)
            seconds[carrier] = parsed.samples / parsed.rate
    report += write_graphs(romfs, out_romfs, codec, {e: THEMES[t].body[0] for t in {*mapping, *wanted}
                                                      for e in THEMES[t].entries if THEMES[t].body[0] in streams},
                           seconds, {e: THEMES[t].graph_keys for t in {*mapping, *wanted} for e in THEMES[t].entries},
                           no_battle, {n for t in {*mapping, *wanted} for n in THEMES[t].intro + THEMES[t].lead
                                       if streams.get(n)})
    dest = out_romfs / BARS
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(codec.compress(dest.name, swap_headers(bars, streams, custom)))
    report.append(f"{BARS}: {len(streams)} headers follow their song ({len(mapping) + len(custom)} themes)")
    left = [n for n, t in THEMES.items() if not set(t.streams) <= present]
    if left:
        report.append(f"music: {len(left)} themes left alone, file or header missing ({', '.join(left)})")
    return report
