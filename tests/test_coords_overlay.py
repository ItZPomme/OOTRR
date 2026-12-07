from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest import mock

from ootrr.longshot_control import ControlError
from ootrr.tools import coords_overlay
from ootrr.tools.coords_overlay import LongshotSource, last_position, parse_position


class FakeLongshot:
    """Control pipe client sending a few "game" events, then closing."""

    def __init__(self, pipe, timeout=0):
        if pipe != "good":
            raise ControlError("no pipe")
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def close(self):
        pass

    def call(self, cmd, **args):
        self.calls.append((cmd, args))
        return {"ok": True}

    def subscribe_game(self, every, extra=(), **args):
        return self.call("subscribe", events=["game", *extra], every=every, **args)

    def events(self):
        yield {"event": "game", "game": {"map": "Banc/HyruleField", "pos": [1, 2, 3]}}
        yield {"event": "game", "game": {"pos": [9, 9, 9], "loading": True}}  # ignored while loading
        yield {"event": "other"}
        time.sleep(10)  # the pipe stays open


class CoordsOverlayTests(unittest.TestCase):
    def test_parses_position_from_emulator_log_line(self):
        self.assertEqual(parse_position("debug OoTRR: position -12.5 0.0 345.6"), (-12.5, 0.0, 345.6))

    def test_ignores_lines_without_position(self):
        self.assertIsNone(parse_position("game started"))

    def test_reads_previous_position_beyond_recent_log_tail(self):
        with TemporaryDirectory() as temp_dir:
            log = Path(temp_dir) / "emulator.log"
            log.write_bytes(b"OoTRR: position -12.5 0.0 345.6\n" + b"unrelated log output\n" * 4000)

            self.assertEqual(last_position(log), (-12.5, 0.0, 345.6))

    def test_longshot_source_reads_positions_from_the_first_open_pipe(self):
        with mock.patch.object(coords_overlay, "Longshot", FakeLongshot):
            source = LongshotSource(("missing", "good"))
            try:
                for _ in range(100):
                    if source.position is not None:
                        break
                    time.sleep(0.02)
                self.assertTrue(source.poll())
                self.assertEqual(source.position, (1.0, 2.0, 3.0))
                self.assertEqual(source.place, "Banc/HyruleField")
            finally:
                source.close()


if __name__ == "__main__":
    unittest.main()
