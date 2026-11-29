"""fast_songs: song locations give their item directly in place of the song scene (PC-built mod)."""

import unittest

from ootrr import settings
from ootrr.fill import generate
from ootrr.modbuild import ModBuilder
from ootrr.patch import build_patch
from ootrr.world import World


class FastSongsTest(unittest.TestCase):
    def patch(self, values):
        world = World(settings.build(values))
        result = generate(world, 1)
        return world, build_patch(world, result, "TEST"), result.placements

    def test_patch(self):
        _, off, placed_off = self.patch({"shuffle_songs": "random"})
        world, on, placed_on = self.patch({"shuffle_songs": "random", "fast_songs": True})
        self.assertEqual(off["fast_songs"], {})
        self.assertEqual(placed_off, placed_on)  # outside the logic
        songs = world.song_locations()
        self.assertEqual(on["fast_songs"], {l.vanilla: placed_on.get(l.name, l.vanilla) for l in songs})

    def test_table(self):
        vanilla = {l.vanilla for l in World(settings.build({})).song_locations()}
        self.assertLessEqual(set(ModBuilder.FAST_SONGS), vanilla)
        builder = ModBuilder.__new__(ModBuilder)
        builder.fast_songs = {song: song for song in vanilla}
        flows = builder._fast_song_flows()
        self.assertEqual(sorted(s for v in flows.values() for s, _ in v), sorted(ModBuilder.FAST_SONGS))

    def test_requiem_request(self):
        from ootrr.world import REQUIEM_FAST_EVENT, REQUIEM_REQUESTS
        on = World(settings.build({"fast_songs": True})).actor_changes()
        off = World(settings.build({})).actor_changes()
        for h in REQUIEM_REQUESTS:
            self.assertEqual(on[h], {"RequestEventName": REQUIEM_FAST_EVENT})
            self.assertNotIn(h, off)


if __name__ == "__main__":
    unittest.main()
