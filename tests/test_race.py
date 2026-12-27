"""Race helpers (ootrr.race): settings string round trips, rejects bad strings, and the hash symbols."""

import random
import unittest

from ootrr import plando, race, settings, settings_ui
from ootrr.__main__ import seed_to_int
from ootrr.world import World


def random_settings(rng: random.Random) -> dict:
    values = {}
    for name in race.FIELDS:
        values[name] = rng.choice(race._values(name))
    for name, count in settings.COUNT_SETTINGS.items():
        values[count] = min(values[count], settings.COUNT_LIMITS.get(values[name], values[count]))
    return settings.build(values)


class SettingsStringTest(unittest.TestCase):
    def test_fields_are_the_shown_settings(self):
        # a setting added to the app must go into a new format (FORMAT + 1), never silently into format 2
        self.assertEqual(set(race.FIELDS),
                         set(settings_ui.SHOWN) | set(settings_ui.FORCED))
        self.assertEqual(len(race.FIELDS), len(set(race.FIELDS)))
        for name, (lo, hi) in race.INT_FIELDS.items():
            self.assertIn(name, race.FIELDS)
            self.assertLessEqual(lo, settings.defaults()[name])
            self.assertGreaterEqual(hi, settings.defaults()[name])

    def test_starting_items(self):
        items = "Item_Bottle,Item_Bottle,Item_Hookshot"
        text = race.encode({"start_with": items}, 727557, "0123456789")
        self.assertEqual(race.decode(text), (settings.build({"start_with": items}), "727557"))
        for name in plando.startable_items(World(settings.defaults())):  # a new item: append it to START_ITEMS
            self.assertIn(name, race.START_ITEMS)
        with self.assertRaises(race.SettingsStringError):
            race.decode(text[:-2])

    def test_format_30_is_frozen(self):
        # changing FIELDS, a setting's values or a range breaks shared strings: bump race.FORMAT instead
        self.assertEqual(race.FORMAT, 30)
        self.assertEqual(race.encode(settings.defaults()), "R30-4HABNENNY8BVP003S000QN")
        self.assertEqual(race.encode(settings.defaults(), 727557), "R30-4HABNENNY8BVP003S000J9-727557")
        self.assertEqual(race.encode({"small_keys": "random", "boss_keys": "own_dungeon"}), "R30-4HABNENSB8QZP003S000PX")
        self.assertEqual(race.encode({"gerudo_card": "vanilla"}), "R30-4HABNENP0VDNP003S000H4")
        self.assertEqual(race.encode({"gerudo_fortress": "fast"}), "R30-4HABNENNZHWRP003S0001J")
        self.assertEqual(race.encode({"key_locations": "ground"}), "R30-4HABNENNYX4A6003S000SV")
        self.assertEqual(race.encode({"skip_trials": True}), "R30-4HABNENNYJR2Y003S000BD")
        self.assertEqual(race.encode({"ganon_boss_key": "stones", "ganon_boss_key_count": 3}), "R30-4HABNENNYDC1F003S0003Q")
        self.assertEqual(race.encode({"skip_tower_collapse": True}), "R30-4HABNENNY8CVAG03S000QH")
        self.assertEqual(race.encode({"fast_songs": True}), "R30-4HABNENNY8CBG803S000NN")
        self.assertEqual(race.encode({"shuffle_shops": "4", "shop_prices": "affordable"}), "R30-4HABNENNY8C9CR03S000PS")
        self.assertEqual(race.encode({"hints": "items"}), "R30-4HABNENNY8BW1803S000R9")
        self.assertEqual(race.encode({"skulltula_reward_100": True}), "R30-4HABNENNY8BVRT03S0002S")
        self.assertEqual(race.encode({"free_scarecrow": True}), "R30-4HABNENNY8BVVM03S000K9")
        self.assertEqual(race.encode({"shuffle_dungeon_entrances": True}), "R30-4HABNENNY8BVQD03S000X0")
        self.assertEqual(race.encode({"shuffle_skulltulas": "dungeons"}), "R30-4HABNFH1XW2VP003S00054")
        self.assertEqual(race.encode({"short_memory_game": True}), "R30-4HABNENNY8BVPPG3S000JF")
        self.assertEqual(race.encode({"shuffle_pots": "all"}), "R30-4HABNENNY8BVPGW3S000W8")
        self.assertEqual(race.encode({"unchecked_tint": True}), "R30-4HABNENNY8BVP2T3S000MQ")
        self.assertEqual(race.encode({"shuffle_crates": "all"}), "R30-4HABNENNY8BVP23KS0002P")
        self.assertEqual(race.encode({"shuffle_grass": "overworld"}), "R30-4HABNENNY8BVP05QS000WM")
        self.assertEqual(race.encode({"shuffle_rocks": "dungeons"}), "R30-4HABNENNY8BVP02XS0007P")
        self.assertEqual(race.encode({"hints": "items_foolish"}), "R30-4HABNENNY8BWCG03S0006N")

        self.assertEqual(race.encode({"precompleted_dungeons": "random"}), "R30-4HABNENNY8BVP01C9000JT")
        self.assertEqual(race.decode(race.encode({"precompleted_dungeons": "3"}))[0]["precompleted_dungeons"], "3")
        self.assertIs(race.decode(race.encode({"planted_beans": True}))[0]["planted_beans"], True)
        self.assertEqual(race.encode({"shuffle_grottos": True}), "R30-4HABNENNY8BVP003S001XM")

    def test_format_29_still_read(self):
        # strings of format 29: same settings, shuffle_grottos at its default
        self.assertEqual(race.decode("R29-28N5TQATZ45XV001WG00GZ-727557"), (settings.defaults(), "727557"))
        self.assertIs(race.decode(race.encode({"shuffle_grottos": True}))[0]["shuffle_grottos"], True)

    def test_format_28_still_read(self):
        # strings of format 28: same settings, the five newer breakables at their default
        self.assertEqual(race.decode("R28-28N5TQATZ45XV001WG0TX-727557"), (settings.defaults(), "727557"))
        self.assertIs(race.decode(race.encode({"shuffle_ice": True}))[0]["shuffle_ice"], True)

    def test_format_27_still_read(self):
        # strings of format 27: same settings, shuffle_pillars at its default
        self.assertEqual(race.decode("R27-14AJXBNDFJ2YXG00Y80F9-727557"), (settings.defaults(), "727557"))
        self.assertIs(race.decode(race.encode({"shuffle_pillars": True}))[0]["shuffle_pillars"], True)

    def test_format_26_still_read(self):
        # strings of format 26: same settings, the Master Sword settings at their default
        self.assertEqual(race.decode("R26-092MQAXBBWGQQC007J0JX-727557"), (settings.defaults(), "727557"))
        self.assertIs(race.decode(race.encode({"swordless_adult": True}))[0]["swordless_adult"], True)

    def test_skulltula_max_reward(self):
        self.assertEqual(race.decode(race.encode({"skulltula_max_reward": "20"}))[0]["skulltula_max_reward"], "20")
        self.assertEqual(race.decode(race.encode({"skulltula_max_reward": "none"}))[0]["skulltula_max_reward"], "none")

    def test_format_25_still_read(self):
        # strings of format 25: same settings, breakable_appearance at its default
        self.assertEqual(race.decode("R25-4HABNENNY8BVP003S0GT-727557"), (settings.defaults(), "727557"))
        self.assertEqual(race.decode(race.encode({"breakable_appearance": "contents"}))[0]["breakable_appearance"], "contents")

    def test_format_24_still_read(self):
        # strings of format 24: same settings, shuffle_bosses at its default
        self.assertEqual(race.decode("R24-28N5TQATZ45XV001WGJY-727557"), (settings.defaults(), "727557"))
        self.assertIs(race.decode(race.encode({"shuffle_bosses": True}))[0]["shuffle_bosses"], True)

    def test_format_23_still_read(self):
        # strings of format 23: same settings, planted_beans and dampe_single_race at their defaults
        old = "R23-092MQAXBBWGQQC007J63-727557"
        self.assertEqual(race.decode(old), (settings.defaults(), "727557"))
        self.assertIs(race.decode(race.encode({"dampe_single_race": True}))[0]["dampe_single_race"], True)

    def test_format_22_still_read(self):
        # strings of format 22: same settings, ignore_b_on_choices at its default
        old = "R22-4HABNENNY8BVP003S04-727557"
        self.assertEqual(race.decode(old), (settings.defaults(), "727557" ))
        self.assertIs(race.decode(race.encode({"ignore_b_on_choices": True}))[0]["ignore_b_on_choices"], True)

    def test_format_21_still_read(self):
        # strings of format 21: same settings, ice_traps at its default
        self.assertEqual(race.decode("R21-0R71Y7RYAC1Z9000M1G-727557"), (settings.defaults(), "727557"))
        self.assertEqual(race.decode(race.encode({"ice_traps": "ice_age"}))[0]["ice_traps"], "ice_age")

    def test_format_20_still_read(self):
        # strings of format 20: same settings, easy_fishing at its default
        self.assertEqual(race.decode("R20-0C3GZ3WF560ZMG00AW4-727557"), (settings.defaults(), "727557"))
        self.assertIs(race.decode(race.encode({"easy_fishing": True}))[0]["easy_fishing"], True)

    def test_format_19_still_read(self):
        # strings of format 19: same settings, cheap_great_fairies at its default
        self.assertEqual(race.decode("R19-61RFHY7JK0FT8005JS-727557"), (settings.defaults(), "727557"))
        self.assertIs(race.decode(race.encode({"cheap_great_fairies": True}))[0]["cheap_great_fairies"], True)

    def test_format_18_still_read(self):
        # strings of format 18: same settings, skulltula_max_reward at its default
        self.assertEqual(race.decode("R18-109D8ABXRG2MC000Q9-727557"), (settings.defaults(), "727557"))

    def test_format_17_still_read(self):
        # strings of format 17: same settings, precompleted_dungeons at its default
        self.assertEqual(race.decode("R17-49S7GA3Z008E0000K-727557"), (settings.defaults(), "727557"))
        self.assertEqual(race.decode("R17-49S7GA3Z008EG00HG")[0]["hints"], "items_foolish")
        self.assertEqual(race.decode("R17-49S7GA3Z008EG00HG")[0]["precompleted_dungeons"], "0")
        # formats 2 to 17 had open_forest = ask (a new-game question, removed): read as closed
        self.assertEqual(race.decode("R17-49S7J4GQS08E000FS")[0]["open_forest"], "closed")

    def test_format_16_still_read(self):
        # strings of format 16: same settings, hints with its first two values
        self.assertEqual(race.decode("R16-2VVFNHDA005M00031-727557"), (settings.defaults(), "727557"))
        self.assertEqual(race.decode("R16-2VVFNHDA005M800NR")[0]["hints"], "items")
        self.assertEqual(race.decode("R16-2VVFNHDA005M000E5")[0]["hints"], "none")


    def test_format_15_still_read(self):
        # strings of format 15: same settings, crates, grass and rocks at their default
        self.assertEqual(race.decode("R15-1DXQTRPN002T003D-727557"), (settings.defaults(), "727557"))
        values = race.decode("R15-1DXQTRPN002T01JF")[0]
        self.assertTrue(values["unchecked_tint"])
        self.assertEqual(values["shuffle_crates"], "off")
        self.assertEqual(values["shuffle_rocks"], "off")

    def test_format_14_still_read(self):
        # strings of format 14: same settings, unchecked_tint at its default
        self.assertEqual(race.decode("R14-0PYVXCBAG01D00K0-727557"), (settings.defaults(), "727557"))
        values = race.decode("R14-0PYVXCBAG01D031X")[0]
        self.assertEqual(values["shuffle_pots"], "all")
        self.assertFalse(values["unchecked_tint"])
    def test_format_13_still_read(self):
        # strings of format 13: same settings, shuffle_pots at its default
        self.assertEqual(race.decode("R13-5QPZB2TM00B803W-727557"), (settings.defaults(), "727557"))
        self.assertTrue(race.decode("R13-5QPZB2TM00B819Q")[0]["short_memory_game"])
        self.assertEqual(race.decode("R13-5QPZB2TM00B819Q")[0]["shuffle_pots"], "off")

    def test_format_12_still_read(self):
        # strings of format 12: same settings, short_memory_game at its default
        self.assertEqual(race.decode("R12-2VVFNHDA005M0QN-727557"), (settings.defaults(), "727557"))
        self.assertTrue(race.decode("R12-2VVFNHDA005M1YK")[0]["shuffle_dungeon_entrances"])
        self.assertFalse(race.decode("R12-2VVFNHDA005M1YK")[0]["short_memory_game"])

    def test_format_11_still_read(self):
        # strings of format 11: same settings, shuffle_skulltulas with its first three values
        self.assertEqual(race.decode("R11-24WKR51ZG05M0GM-727557"), (settings.defaults(), "727557"))
        self.assertTrue(race.decode("R11-24WKR51ZG05M1S1")[0]["shuffle_dungeon_entrances"])
        self.assertEqual(race.decode_full("R11-24WKR51ZG05M0H4-727557-HE668CBE6F0").seed_hash, "E668CBE6F0")

    def test_format_10_still_read(self):
        # strings of format 10: same settings, shuffle_dungeon_entrances at its default
        self.assertEqual(race.decode("R10-12E9W2GZR02T0Y9-727557"), (settings.defaults(), "727557"))
        values = race.decode("R10-12E9W2GZR02T1X0")[0]
        self.assertTrue(values["skulltula_reward_100"])
        self.assertFalse(values["shuffle_dungeon_entrances"])

    def test_format_9_still_read(self):
        # strings of format 9: same settings, skulltula_reward_100 at its default
        self.assertEqual(race.decode("R9-0H74Y18FW01D0XZ-727557"), (settings.defaults(), "727557"))
        values = race.decode("R9-0H74Y18FW01D1AC")[0]
        self.assertTrue(values["free_scarecrow"])
        self.assertFalse(values["skulltula_reward_100"])

    def test_format_8_still_read(self):
        # strings shared with OoTRR 0.13.0: same settings, free_scarecrow and skulltula_reward_100 at their defaults
        self.assertEqual(race.decode("R8-08KJF0M7Y00PGPD-727557"), (settings.defaults(), "727557"))
        values = race.decode("R8-08KJF0M7Y00PH3G")[0]
        self.assertEqual(values["hints"], "items")
        self.assertFalse(values["skulltula_reward_100"])
        self.assertFalse(values["free_scarecrow"])

    def test_format_7_still_read(self):
        # strings shared with OoTRR 0.12.1: same settings, hints at their default
        self.assertEqual(race.decode("R7-49S7GA3Z00B8VV-727557"), (settings.defaults(), "727557"))
        values = race.decode("R7-49S7GA3Z00BQK0")[0]
        self.assertTrue(values["fast_songs"])
        self.assertEqual(values["hints"], "none")

    def test_format_6_still_read(self):
        # strings shared with the first build of OoTRR 0.12.1: same settings, the shops at their defaults
        self.assertEqual(race.decode("R6-095YBR4H000R5D-727557"), (settings.defaults(), "727557"))
        values = race.decode("R6-095YBR4H000SFF")[0]
        self.assertTrue(values["fast_songs"])
        self.assertEqual((values["shuffle_shops"], values["shop_prices"]), ("off", "vanilla"))

    def test_format_5_still_read(self):
        # strings shared with OoTRR 0.8.0 - 0.12.0: same settings, fast_songs at its default
        self.assertEqual(race.decode("R5-4JZ5W28G00CMZ-727557"), (settings.defaults(), "727557"))
        self.assertTrue(race.decode("R5-4JZ5W28G00DA4")[0]["skip_tower_collapse"])
        self.assertFalse(race.decode("R5-4JZ5W28G00DA4")[0]["fast_songs"])

    def test_format_4_still_read(self):
        # strings shared with OoTRR 0.7.0 - 0.7.2: same settings, skip_tower_collapse at its default
        self.assertEqual(race.decode("R4-29FJY1480065B-727557"), (settings.defaults(), "727557"))
        self.assertTrue(race.decode("R4-29FJY14805EZX")[0]["skip_trials"])
        self.assertFalse(race.decode("R4-29FJY14805EZX")[0]["skip_tower_collapse"])
        self.assertEqual(race.decode_full("R4-29FJY148006QP-727557-HE668CBE6F0").seed_hash, "E668CBE6F0")

    def test_format_3_still_read(self):
        # strings shared with OoTRR 0.5.0 - 0.6.3: same settings, the settings of format 4 at their defaults
        self.assertEqual(race.decode("R3-3FZC33800V0-727557"), (settings.defaults(), "727557"))
        values, _ = race.decode("R3-3FZC3382M6Q")
        self.assertEqual((values["small_keys"], values["boss_keys"], values["key_locations"]),
                         ("random", "own_dungeon", "chests"))
        self.assertFalse(values["skip_trials"])
        self.assertEqual(race.decode("R3-3FZC33801KT")[0]["gerudo_fortress"], "fast")
        self.assertEqual(race.decode_full("R3-3FZC33800BZ-727557-HE668CBE6F0").seed_hash, "E668CBE6F0")

    def test_format_2_still_read(self):
        # strings shared with OoTRR 0.3.0 - 0.4.0: same settings, gerudo_card at its default
        self.assertEqual(race.decode("R2-0VZV0RT00K5-727557"), (settings.defaults(), "727557"))
        values, _ = race.decode("R2-0VZV0RT0NRG")
        self.assertEqual((values["small_keys"], values["boss_keys"], values["gerudo_card"]),
                         ("random", "own_dungeon", "random"))
        self.assertEqual(race.decode_full("R2-0VZV0RT00T4-727557-HE668CBE6F0").seed_hash, "E668CBE6F0")

    def test_round_trip(self):
        rng = random.Random(1)
        for _ in range(300):
            values = random_settings(rng)
            seed = str(rng.randrange(10 ** 9)) if rng.random() < 0.5 else None
            s = race.encode(values, seed)
            decoded, got_seed = race.decode(s)
            self.assertEqual(decoded, values, s)
            self.assertEqual(got_seed, seed)
            # case, spaces and look-alike letters do not matter
            parts = s.split("-")
            parts[1] = parts[1].lower().replace("0", "o").replace("1", "l")
            self.assertEqual(race.decode("  " + "-".join(parts) + "\n"), (values, seed))

    def test_same_string_same_seed(self):
        # what the app does with a pasted string: --seed and --set for every non-default value
        import contextlib
        import io
        import tempfile
        from pathlib import Path

        from ootrr.__main__ import main
        s = race.encode({"bridge": "stones", "bridge_count": 2, "shuffle_songs": "shuffle",
                         "starting_age": "random"}, "race")
        names = []
        for _ in range(2):
            values, seed = race.decode(s)
            argv = ["--seed", seed]
            for k, v in values.items():
                if v != settings.defaults()[k]:
                    argv += ["--set", f"{k}={v}"]
            with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(argv + ["--out", tmp]), 0)
                names.append(sorted(p.name for p in Path(tmp).iterdir()))
        self.assertEqual(names[0], names[1])
        self.assertTrue(names[0][0].startswith(f"OoTRR_{seed_to_int('race')}_"))

    def test_host_seed_hash(self):
        # optional -H<hash> after the seed: covered by the check letters, strings without it are unchanged
        s = race.encode(settings.defaults(), 727557, "e668cbe6f0")
        self.assertEqual(s, "R30-4HABNENNY8BVP003S00006-727557-HE668CBE6F0")
        self.assertEqual(race.decode_full(s), (settings.defaults(), "727557", "E668CBE6F0"))
        self.assertEqual(race.decode(s), (settings.defaults(), "727557"))
        self.assertEqual(race.decode_full(race.encode({}, 5)).seed_hash, None)
        self.assertEqual(race.decode_full(s.lower()).seed_hash, "E668CBE6F0")
        for bad in (s[:-1] + "2",  # hash changed: check fails ("1" has the same check letters, 1 in 1024)
                    s[:-1],  # wrong length
                    "R5-4JZ5W28G00C1X-HE668CBE6F0"):  # hash without seed
            with self.assertRaises(race.SettingsStringError, msg=bad):
                race.decode_full(bad)
        with self.assertRaises(race.SettingsStringError):
            race.encode({}, None, "E668CBE6F0")
        with self.assertRaises(race.SettingsStringError):
            race.encode({}, 1, "not-a-hash")

    def test_hidden_settings_are_not_shared(self):
        values = dict(settings.defaults(), shuffle_gifts=False, spawn_point=3)
        decoded, _ = race.decode(race.encode(values))
        self.assertEqual(decoded, settings.defaults())

    def test_text_seed_becomes_its_number(self):
        _, seed = race.decode(race.encode({}, "poulet"))
        self.assertEqual(seed, str(seed_to_int("poulet")))
        self.assertEqual(race.decode(race.encode({}, "  "))[1], None)

    def test_rejects(self):
        good = race.encode({"bridge": "medallions"}, 42)
        bad = ["", "hello", "R1-0VZV0RT00AJ", "R1-13TNSA00PC", "R2-0VZV0RT00A", "R2-0VZV0RT00AJX",
               "R2-0VZV0RT00A!",
               "R2-0VZV0RT01AJ",  # one letter changed: check fails
               "R3-3FZC33800H", "R3-3FZC33800HVX", "R3-3FZC33801HV",
               "R3-0VZV0RT00AJ",  # a format 2 payload under the format 3 prefix
               good[:-1] + "3",  # seed changed: check fails
               good + "-1",
               "R2-" + "Z" * 11, "R3-" + "Z" * 11]  # out of range
        for s in bad:
            with self.assertRaises(race.SettingsStringError, msg=s):
                race.decode(s)
        with self.assertRaisesRegex(race.SettingsStringError,         "format 31"):
                    race.decode("R31-4JZ5W28G00CZT")  # a string of a newer OoTRR version
        for s in bad:
            with self.assertRaises(race.SettingsStringError, msg=s):
                race.decode(s)
        with self.assertRaisesRegex(race.SettingsStringError, "format 1"):
            race.decode("R1-13TNSA00PC")  # a string of the previous OoTRR version


class HashSymbolsTest(unittest.TestCase):
    def test_symbols(self):
        self.assertEqual(len(race.SYMBOLS), 32)
        self.assertEqual(len(set(race.SYMBOLS)), 32)
        self.assertEqual(race.hash_symbols("E668CBE6F0"),
                         ["Small Key", "Gold Skulltula", "Hover Boots", "Magic Bean", "Heart Container"])
        self.assertEqual(race.hash_symbols("0000000000"), ["Deku Stick"] * 5)
        self.assertEqual(race.hash_symbols("FFFFFFFFFF"), ["Fairy"] * 5)

    def test_every_symbol_is_drawn(self):
        from ootrr.tools import seed_icons

        class Recorder:
            S = 1.0

            def __init__(self):
                self.calls = 0

            def poly(self, *a, **k):
                self.calls += 1

            oval = line = rect = poly

        for name in race.SYMBOLS:
            r = Recorder()
            seed_icons.draw(r, name, 0, 0, 40)
            self.assertGreater(r.calls, 0, name)

    def test_spoiler_names_the_symbols(self):
        from ootrr import spoiler
        from ootrr.fill import generate
        from ootrr.world import World
        world = World(settings.build())
        sp = spoiler.build(world, generate(world, 5))
        self.assertEqual(sp["hash_symbols"], race.hash_symbols(sp["hash"]))
        self.assertIn("Hash symbols : " + "  ·  ".join(sp["hash_symbols"]), spoiler.to_text(sp))


if __name__ == "__main__":
    unittest.main()
