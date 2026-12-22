"""music: the shuffled themes (cosmetic, outside the seed and the logic)."""

import struct
import tempfile
import unittest
from pathlib import Path

from ootrr import music
from ootrr.formats.byml import Binary, read_byml, write_byml


def names_block(name: str, size: int = 168) -> bytes:
    return (b"BWAV" + struct.pack("<HHIHH", 0xFEFF, 1, 0, 0, 2) + name.encode()).ljust(size, b"\0")


def _fake_bars(names: list[str]) -> bytes:
    """A BARS file with one entry per name: its AMTA metadata (holding the name) then its 168-byte BWAV header, padded up to 192 for every other one."""
    count = len(names)
    head = 0x10 + 4 * count + 8 * count
    body, entries = bytearray(), []
    for name in names:
        meta = head + len(body)
        body += (b"AMTA" + b"\0" * 8 + b"A" + name.encode() + b"\0").ljust(64, b"\0")
        entries.append((meta, head + len(body)))
        body += names_block(name, 192 if len(entries) % 2 else 168)
    out = bytearray(b"BARS" + struct.pack("<IHHI", head + len(body), 0xFEFF, 0x0101, count))
    out += b"\0" * (4 * count)
    for meta, asset in entries:
        out += struct.pack("<II", meta, asset)
    return bytes(out + body)


def _fake_bwav(channels: int = 2, samples: int = 64) -> bytes:
    """A BWAV-shaped file: channel records at 0x10 + 0x4C * i whose offset field (+0x34) points at their data."""
    start = 0x10 + 0x4C * channels
    out = bytearray(b"BWAV" + struct.pack("<HHIHH", 0xFEFF, 1, 0, 0, channels))
    out += bytes(0x4C * channels)
    for i in range(channels):
        struct.pack_into("<I", out, 0x10 + 0x4C * i + 0x34, start + samples * i)
        struct.pack_into("<II", out, 0x10 + 0x4C * i + 0x44, 0xFE870030, 0xFE70)  # loop history of a real song
    return bytes(out + b"\x77" * samples * channels)


def _stereo_adpcm_header(channels: int = 2) -> bytes:
    from ootrr.formats import bwav
    import numpy as np
    return bwav.build(np.zeros((64, channels), dtype=np.int16))


ALL = set(music.all_streams()) | {music.SILENCE_TEMPLATE}


class MusicTest(unittest.TestCase):
    def test_streams_belong_to_one_theme(self):
        every = music.all_streams()
        self.assertEqual(len(every), len(set(every)))
        self.assertNotIn(music.SILENCE_TEMPLATE, every)

    def test_every_theme_has_a_main_layer(self):
        self.assertTrue(all(t.body for t in music.THEMES.values()))

    def test_draw_is_a_cycle_inside_each_pool(self):
        mapping = music.draw(1234)
        self.assertEqual(set(mapping), set(music.THEMES))
        for pool in {t.pool for t in music.THEMES.values()}:
            names = {n for n, t in music.THEMES.items() if t.pool == pool} - music.HIDDEN  # a zone draws once
            self.assertEqual({mapping[n] for n in names}, names)  # a permutation of the pool
            self.assertTrue(all(mapping[n] != n for n in names))  # nothing keeps its own song

    def test_draw_follows_the_seed(self):
        self.assertEqual(music.draw("abc"), music.draw("abc"))
        self.assertTrue(any(music.draw(i) != music.draw(1) for i in range(2, 8)))

    def test_incomplete_theme_is_left_out(self):
        gone = "BGM_ForestTemple"
        mapping = music.draw(5, ALL - {gone})
        self.assertNotIn("BGM_ForestTemple", mapping)
        self.assertNotIn("BGM_ForestTemple", mapping.values())
        layer = "BGM_Kokiri_Daytime_03"  # one missing layer takes the whole theme out
        mapping = music.draw(5, ALL - {layer})
        self.assertNotIn("kokiri_day", mapping)
        self.assertNotIn("kokiri_day", mapping.values())

    def test_streams_follow_their_theme(self):
        mapping = {"kokiri_day": "spirit_temple", "spirit_temple": "deku_tree", "deku_tree": "kokiri_day"}
        streams = music.streams_of(mapping)
        day, spirit, deku = (music.THEMES[n] for n in mapping)
        self.assertEqual(streams[day.intro[0]], spirit.intro[0])  # intro to intro
        # sections played one after the other all get the song, never silence
        self.assertEqual({streams[n] for n in day.body}, {spirit.body[0]})
        self.assertEqual(streams[spirit.intro[0]], deku.intro[0] if deku.intro else deku.source)  # no intro: the song (silence would delay it)
        self.assertEqual([streams[n] for n in spirit.body], [deku.source])
        # a theme made of sections gives one song: its other layers are silent, its main sections all play it
        self.assertEqual({streams[n] for n in deku.lead}, {day.source})
        self.assertEqual({streams[n] for n in deku.body if n not in deku.lead}, {None})
        self.assertEqual(set(streams), {s for n in mapping for s in music.THEMES[n].streams})

    def test_write_copies_the_other_file_or_silence(self):
        with tempfile.TemporaryDirectory() as tmp:
            romfs, out = Path(tmp) / "romfs", Path(tmp) / "out"
            for name in ALL:
                path = romfs / music.stream_file(name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(_fake_bwav() + name.encode())
            streams = music.streams_of({"kokiri_day": "spirit_temple", "spirit_temple": "kokiri_day"})
            report = music.write_streams(romfs, out, streams)
            self.assertEqual(len(report), len(streams))
            for name, source in streams.items():
                data = (out / music.stream_file(name)).read_bytes()
                if source:
                    self.assertEqual(data, (romfs / music.stream_file(source)).read_bytes())
                else:
                    self.assertEqual(len(data), len(_fake_bwav()) + len(music.SILENCE_TEMPLATE))
                    self.assertEqual(set(data[0x10 + 0x4C * 2:]), {0})  # every sample at zero

    def test_silent_keeps_the_header(self):
        data = _fake_bwav(2)
        quiet = music.silent(data)
        start = 0x10 + 0x4C * 2
        self.assertEqual(len(quiet), len(data))
        for i in range(2):  # the header is the same but for the loop history, which the silence does not carry
            record = 0x10 + 0x4C * i
            self.assertEqual(quiet[record:record + 0x44], data[record:record + 0x44])
            self.assertEqual(quiet[record + 0x44:record + 0x4C], bytes(8))
        self.assertEqual(set(quiet[start:]), {0})

    def test_headers_follow_their_song(self):
        names = [*music.all_streams(), music.SILENCE_TEMPLATE, "BGM_Other"]
        bars = _fake_bars(names) + b"\x55" * 500  # data after the last header (the real file's last entry)
        blocks = music.header_blocks(bars)
        self.assertEqual(set(blocks), set(names))
        streams = music.streams_of(music.draw(3))
        out = music.swap_headers(bars, streams)
        self.assertEqual(len(out), len(bars))
        for name, source in streams.items():
            at, size = blocks[name]
            if source:
                self.assertEqual(out[at:at + size], names_block(source, size))
            else:  # silence: the template's header without its loop history
                self.assertEqual(out[at:at + size], music._quiet_header(names_block(music.SILENCE_TEMPLATE, size)))
        at, size = blocks["BGM_Other"]  # a stream that did not move keeps its header
        self.assertEqual(out[at:at + size], names_block("BGM_Other", size))

    def test_choices_fix_themes_and_the_rest_trades(self):
        choices = {"kokiri_day": "BGM_ForestTemple", "BGM_House": "BGM_House", "deku_tree": "vanilla",
                   "BGM_GoronCity": "kokiri_day"}
        mapping = music.draw(9, None, choices)
        self.assertEqual(mapping["kokiri_day"], "BGM_ForestTemple")
        self.assertEqual(mapping["BGM_GoronCity"], "kokiri_day")
        self.assertNotIn("BGM_House", mapping)  # its own song: nothing to move
        self.assertNotIn("deku_tree", mapping)  # original
        random_places = {n for n, t in music.THEMES.items() if t.pool == "places"} - set(choices) - music.HIDDEN
        random_places -= set(music.GROUPS["kokiri"])
        self.assertEqual({mapping[n] for n in random_places}, random_places)  # the others still trade among themselves
        self.assertTrue(all(mapping[n] != n for n in random_places))

    def test_two_themes_may_play_the_same_song(self):
        mapping = music.draw(2, None, {"BGM_House": "BGM_ForestTemple", "BGM_Kaepora": "BGM_ForestTemple"}, "vanilla")
        self.assertEqual(mapping, {"BGM_House": "BGM_ForestTemple", "BGM_Kaepora": "BGM_ForestTemple"})

    def test_default_original_moves_only_the_chosen(self):
        self.assertEqual(music.draw(1, None, None, "vanilla"), {})
        self.assertEqual(music.draw(1, None, {"market": "random", "gerudo": "random"}, "vanilla").keys(),
                         {*music.GROUPS["market"], *music.GROUPS["gerudo"]})

    def test_a_missing_song_is_not_played(self):
        available = ALL - {"BGM_ForestTemple"}
        self.assertNotIn("kokiri_day", music.draw(3, available, {"kokiri_day": "BGM_ForestTemple"}, "vanilla"))

    def test_choices_are_checked(self):
        self.assertEqual(music.parse_choices(["kokiri_day=random", "dungeon = vanilla"]),
                         {"kokiri_day": "random", "dungeon": "vanilla"})
        for bad in ("nowhere=random", "kokiri_day=elsewhere", "kokiri_day"):
            with self.assertRaises(ValueError):
                music.parse_choices([bad])

    def test_every_theme_has_a_label(self):
        self.assertEqual(set(music.LABELS), set(music.THEMES) | set(music.GROUPS))
        self.assertEqual(music.label("deku_tree"), "Inside the Deku Tree")

    def test_custom_choices(self):
        self.assertEqual(music.parse_choices(["kokiri_day=custom:Zelda/Song.bwav"]),
                         {"kokiri_day": "custom:Zelda/Song.bwav"})
        self.assertEqual(music.valid_saved({"kokiri_day": "custom:a.bwav", "market_day": "custom:"}),
                         {"kokiri": "custom:a.bwav"})
        self.assertEqual(music.custom_name("custom:Zelda/My Song.bwav"), "My Song")
        # a custom theme leaves the random draw
        mapping = music.draw(5, None, {"kokiri_day": "custom:a.bwav"})
        self.assertNotIn("kokiri_day", mapping)
        self.assertNotIn("kokiri_day", mapping.values())

    def test_custom_song_plays_on_the_first_layer_and_its_sections(self):
        streams = music.streams_of({}, {"deku_tree": "custom:a.bwav"})
        theme = music.THEMES["deku_tree"]
        self.assertEqual(streams[theme.body[0]], "custom:a.bwav")
        self.assertEqual({streams[n] for n in theme.lead}, {"custom:a.bwav"})
        self.assertTrue(all(streams[n] is None for n in theme.body[1:] if n not in theme.lead))

    def test_custom_files_are_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "good.bwav").write_bytes(_stereo_adpcm_header())
            (folder / "mono.bwav").write_bytes(_stereo_adpcm_header(1))
            (folder / "junk.bwav").write_bytes(b"nope")
            loaded, problems = music.load_custom(
                folder, {"custom:good.bwav", "custom:mono.bwav", "custom:junk.bwav", "custom:gone.bwav",
                         "custom:../outside.bwav"})
            self.assertEqual(set(loaded), {"custom:good.bwav"})
            self.assertEqual(len(problems), 4)
            self.assertEqual(music.custom_songs(folder), ["custom:good.bwav", "custom:junk.bwav", "custom:mono.bwav"])

    def test_custom_header_goes_into_bars(self):
        names = [music.THEMES["BGM_House"].body[0]]
        bars = _fake_bars(names)
        header = _stereo_adpcm_header()
        out = music.swap_headers(bars, {names[0]: "custom:a.bwav"}, {"custom:a.bwav": header})
        at, size = music.header_blocks(out)[names[0]]
        self.assertEqual(out[at:at + size], header[:size])

    def test_vanilla_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(music.write(Path(tmp), Path(tmp) / "out", None, "vanilla", 1), [])
            self.assertEqual(music.write(Path(tmp), Path(tmp) / "out", None, "vanilla", 1, {"dungeon": "vanilla"}), [])
            self.assertFalse((Path(tmp) / "out").exists())

    def test_battle_off(self):
        choices = {music.BATTLE: music.OFF}
        self.assertEqual(music.parse_choices([f"{music.BATTLE}=off"]), choices)
        self.assertEqual(music.valid_saved(choices), choices)
        self.assertNotIn(music.BATTLE, music.draw(4, None, choices).values())
        self.assertNotIn(music.BATTLE, music.draw(4, None, choices))
        with self.assertRaises(ValueError):
            music.parse_choices(["BGM_House=off"])

    def test_battle_off_patch(self):
        layers = {"L_Area": {"SuspendSettings": [{"TargetLayer": "L_NormalBattle"}, {"TargetLayer": "L_Silence"}]}}
        raw = write_byml({"Layer": layers, "Name": "BGM_Silence", "Condition": Binary(music.FIELD_BATTLE)})
        patch = music._BymlPatch(raw)
        self.assertEqual(music.disable_battle(patch), 2)
        self.assertEqual(len(patch.b), len(raw))
        out = read_byml(bytes(patch.b))
        self.assertEqual([s["TargetLayer"] for s in out["Layer"]["L_Area"]["SuspendSettings"]],
                         ["BGM_Silence", "L_Silence"])
        self.assertEqual(bytes(out["Condition"]), music.FIELD_NO_BATTLE)

    def test_unknown_mode(self):
        with self.assertRaises(ValueError):
            music.check_mode("random")


class RandomCustomTest(unittest.TestCase):
    def test_random_themes_can_play_the_players_songs(self):
        themes = ["a", "b", "c", "d"]
        songs = [f"custom:s{i}.bwav" for i in range(40)]
        drawn = music.draw_custom("seed", themes, songs)
        self.assertEqual(drawn, music.draw_custom("seed", themes, songs))
        self.assertGreaterEqual(len(drawn), 3)  # 40 songs against 4 of the game's: nearly every theme
        self.assertEqual(len(set(drawn.values())), len(drawn))  # a song plays once
        self.assertEqual(music.draw_custom("seed", themes, []), {})
        self.assertEqual(music.draw_custom("seed", [], songs), {})


class GraphThemeTest(unittest.TestCase):
    @staticmethod
    def _file(big: bool):
        from ootrr.formats import byml
        shared = {"Type": "Second", "Value": 0.0}
        node = {"Type": "Asset", "Key": "A", "IsDurationAuto": False, "Duration": {"Type": "Beat", "Value": 13.2},
                "FadeInTime": shared, "FadeOutTime": {"Type": "Beat", "Value": -1.6}}
        auto = {"Type": "Asset", "Key": "A", "IsDurationAuto": True, "FadeInTime": shared}
        other = {"Type": "Asset", "Key": "B", "IsDurationAuto": False, "Duration": {"Type": "Second", "Value": 5.0}}
        root = {"BGM": {"Field": {"Node": [{"Type": "Start"}, node, auto]}, "Other": {"Node": [other]}},
                "Spare": ["BGM_SEQ_FIELDRM0", "Second"]}
        return byml.write_byml(root, 7, ">" if big else "<")

    def test_leaves_are_patched_in_place(self):
        from ootrr.formats import byml
        for big in (True, False):
            raw = self._file(big)
            patch = music._BymlPatch(raw)
            self.assertEqual(music.patch_graphs(patch, {"Field": "BGM_SEQ_FIELDRM0"}, {"BGM_SEQ_FIELDRM0": 113.0}), ["Field"])
            self.assertEqual(len(patch.b), len(raw))
            tree = byml.read_byml(bytes(patch.b))["BGM"]
            first, auto = tree["Field"]["Node"][1], tree["Field"]["Node"][2]
            self.assertEqual((first["Key"], auto["Key"]), ("BGM_SEQ_FIELDRM0", "BGM_SEQ_FIELDRM0"))
            self.assertEqual(first["Duration"], {"Type": "Second", "Value": 113.0})
            self.assertEqual(first["FadeOutTime"], {"Type": "Second", "Value": 0.0})  # no overlap with the next node
            self.assertNotIn("Duration", auto)  # automatic: the stream's own length
            self.assertEqual(tree["Other"], byml.read_byml(raw)["BGM"]["Other"])  # the rest is the game's own

    def test_only_the_wanted_nodes_and_unshared_containers_change(self):
        from ootrr.formats import byml
        shared = {"Type": "Second", "Value": 17.9}
        main = {"Type": "Asset", "Key": "Main", "IsDurationAuto": False, "Duration": shared}
        voice = {"Type": "Asset", "Key": "Voice", "IsDurationAuto": False, "Duration": {"Type": "Second", "Value": 20.0}}
        wait = {"Type": "Wait", "WaitTime": shared}  # the entry's own wait shares the duration
        elsewhere = {"Type": "Asset", "Key": "X", "IsDurationAuto": False, "Duration": {"Type": "Second", "Value": 3.0}}
        root = {"BGM": {"Fire": {"Node": [main, voice, wait]}, "Other": {"Node": [elsewhere]}},
                "Spare": ["BGM_SEQ_FIELDRM0", "Second", "Main"]}
        patch = music._BymlPatch(byml.write_byml(root, 7, ">"))
        music.patch_graphs(patch, {"Fire": "Main"}, {"Main": 90.0}, {"Fire": ("Main",)})
        tree = byml.read_byml(bytes(patch.b))["BGM"]["Fire"]["Node"]
        self.assertEqual((tree[0]["Duration"]["Value"], tree[2]["WaitTime"]["Value"]), (90.0, 90.0))
        self.assertEqual((tree[1]["Key"], tree[1]["Duration"]["Value"]), ("Voice", 20.0))

    def test_the_fire_temple_is_a_layered_theme_with_a_graph(self):
        theme = music.THEMES["fire_temple"]
        self.assertEqual(theme.body[0], "BGM_FireTemple_Main")
        self.assertIn("BGM_FireTemple_Gong", theme.graph_keys)
        self.assertIn("BGM_FireTemple_Intro", theme.graph_keys)  # else 13 s of silence before the song
        streams = music.streams_of({"fire_temple": "BGM_House"})
        self.assertEqual(streams["BGM_FireTemple_Main"], "BGM_House")
        self.assertIsNone(streams["BGM_FireTemple_Noise"])  # a one-file song has no second layer: silence

    def test_the_field_plays_its_carrier(self):
        theme = music.THEMES["hyrule_field"]
        self.assertTrue(theme.entries and len(theme.body) == 1)
        self.assertEqual(music.streams_of({"hyrule_field": "BGM_House"})["BGM_SEQ_FIELDRM0"], "BGM_House")


class ZoneTest(unittest.TestCase):
    def test_times_of_day_are_one_zone(self):
        for hidden in ("kokiri_night", "market_evening", "gerudo_morning", "kakariko_child_night", "kakariko_adult_day"):
            self.assertNotIn(hidden, music.ZONES)
        for zone in ("kokiri", "kakariko_child", "kakariko_adult", "market", "gerudo"):
            self.assertIn(zone, music.ZONES)
            self.assertTrue(all(m in music.THEMES for m in music.GROUPS[zone]))

    def test_a_zone_plays_one_song_at_every_hour(self):
        mapping = music.draw("s", None, {}, music.RANDOM)
        for members in music.GROUPS.values():
            self.assertEqual({mapping.get(m) for m in members}, {mapping.get(members[0])})
        chosen = music.draw("s", None, {"kokiri": "market", "gerudo": "BGM_House"}, music.ORIGINAL)
        self.assertEqual({chosen[m] for m in music.GROUPS["kokiri"]}, {"market_day"})
        self.assertEqual({chosen[m] for m in music.GROUPS["gerudo"]}, {"BGM_House"})

    def test_saved_choices_follow_the_zones(self):
        saved = music.valid_saved({"kokiri_day": "random", "kokiri_night": "random", "market": "gerudo", "gerudo": "gerudo"})
        self.assertEqual(saved, {"kokiri": "random", "market": "gerudo"})


if __name__ == "__main__":
    unittest.main()
