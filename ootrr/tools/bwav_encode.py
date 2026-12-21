"""Converts audio files (WAV; MP3 / OGG / FLAC with ffmpeg installed) to the game's BWAV streams, for the app's custom
music (`ootrr.music`).

    python -m ootrr.tools.bwav_encode SONG.wav [-o SONG.bwav] [--loop-start S --loop-end S]
    python -m ootrr.tools.bwav_encode FOLDER -o OUT_FOLDER        (every audio file of the folder)
    python -m ootrr.tools.bwav_encode --check SONG.bwav           (what a BWAV file holds)

Without loop points the whole song loops. Loop points are in seconds. The result is stereo, 48 kHz, DSP-ADPCM.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .. import audio
from ..formats import bwav

AUDIO = (".wav", ".wave", ".mp3", ".ogg", ".flac", ".m4a", ".opus")


def convert(src: Path, dst: Path, loop_start: float | None = None, loop_end: float | None = None) -> str:
    pcm = audio.load(src)
    n = len(pcm)
    if loop_start is None and loop_end is None:
        data = bwav.build(pcm)
    else:
        start = int((loop_start or 0) * audio.RATE)
        end = min(n, int(loop_end * audio.RATE)) if loop_end else n
        data = bwav.build(pcm, audio.RATE, start, end)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    return f"{src.name}: {n / audio.RATE:.0f} s -> {dst.name} ({len(data) // 1024} KB)"


def describe(path: Path) -> str:
    info, data = bwav.read(path)
    loop = "whole stream" if info.loop_end == bwav.WHOLE else f"{info.loop_start} -> {info.loop_end}"
    return (f"{path.name}: {len(info.channels)} channel(s), {info.rate} Hz, {info.samples / info.rate:.1f} s, "
            f"loop {loop}, {len(data) // 1024} KB")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=Path, help="an audio file or a folder of them (a BWAV with --check)")
    ap.add_argument("-o", "--out", type=Path, help="output file (or folder for a folder)")
    ap.add_argument("--loop-start", type=float, help="seconds where the loop restarts")
    ap.add_argument("--loop-end", type=float, help="seconds where the loop jumps back")
    ap.add_argument("--check", action="store_true", help="describe a BWAV file instead of converting")
    args = ap.parse_args(argv)
    if args.check:
        print(describe(args.source))
        return 0
    files = sorted(p for p in args.source.rglob("*") if p.suffix.lower() in AUDIO) if args.source.is_dir() \
        else [args.source]
    if not files:
        print("no audio file found", file=sys.stderr)
        return 1
    bad = 0
    for src in files:
        if args.source.is_dir():
            dst = (args.out or args.source) / src.relative_to(args.source).with_suffix(".bwav")
        else:
            dst = args.out or src.with_suffix(".bwav")
        try:
            print(convert(src, dst, args.loop_start, args.loop_end))
        except (audio.AudioError, bwav.BwavError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
