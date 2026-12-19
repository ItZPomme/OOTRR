"""Child Link on ice floors: the missing ice clips of his animation graph are renamed in place."""
import unittest

from ootrr.child_ice import ICE_CLIPS, replace_ice_clips


class ChildIceTest(unittest.TestCase):
    def test_every_clip_is_replaced_without_moving_anything(self):
        graph = b"ASB \0" + b"".join(name.encode() + b"\0" for name in ICE_CLIPS) + b"tail\0"
        out = replace_ice_clips(graph)
        self.assertEqual(len(out), len(graph))
        self.assertNotIn(b"Ice", out)
        self.assertTrue(out.endswith(b"tail\0"))
        at = 5
        for old, new in ICE_CLIPS.items():
            self.assertLessEqual(len(new), len(old), old)
            self.assertEqual(out[at:out.index(b"\0", at)], new.encode())
            at += len(old) + 1

    def test_unknown_game_version_is_refused(self):
        with self.assertRaises(ValueError):
            replace_ice_clips(b"ASB \0Move_Run\0")


if __name__ == "__main__":
    unittest.main()
