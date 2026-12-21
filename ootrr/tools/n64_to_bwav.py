"""Converts Nintendo 64 custom music (the `.ootrs`, `.mmrs`, `.zseq` and `.seq` files of the Ocarina of Time / Majora's
Mask randomizer music packs) to the BWAV streams the remake plays, for the app's custom music (`ootrr.music`).

    python -m ootrr.tools.n64_to_bwav PACK_FOLDER -o OUT_FOLDER [--jobs 4] [--max-seconds 300] [--force]
    python -m ootrr.tools.n64_to_bwav SONG.ootrs -o OUT_FOLDER

An N64 sequence holds notes, not audio: the instruments are sound-bank samples. With `--rom oot.z64` (your own
Ocarina of Time NTSC-U 1.0 ROM, and `--rom mm.z64` for the Majora's Mask banks of the `.mmrs` files) the notes, tempo
and loops are read as they are (`ootrr.n64seq`) and played with the game's own samples, tunings and envelopes
(`ootrr.n64rom`, `ootrr.n64synth`). Without the ROM, or for a song whose bank a pack brings itself, a small built-in
synthesiser plays the notes. Songs that loop keep their loop point. Files already converted are skipped (`--force` redoes them).
Then import the output folder in the app's Music tab (or point `--music-folder` at it).
"""

from __future__ import annotations

import argparse
import multiprocessing
import re
import sys
import wave
import zipfile
from pathlib import Path

import numpy as np

from .. import n64rom, n64seq, n64synth
from ..formats import bwav

EXTENSIONS = (".ootrs", ".mmrs", ".zseq", ".seq")


def read_sequence(path: Path) -> bytes:
    """The sequence of a music file."""
    if path.suffix.lower() in (".zseq", ".seq"):
        return path.read_bytes()
    with zipfile.ZipFile(path) as pack:
        names = [n for n in pack.namelist() if n.lower().endswith((".seq", ".zseq"))]
        if not names:
            raise ValueError("no sequence in the archive")
        return pack.read(names[0])


# MMR categories of the jingles: fanfares, game over, item and ocarina songs, sound effects (all short, never looping)
JINGLE_CATEGORIES = {8, 9, 10, 108, 109, 120, 121, 177}
SHORT_JINGLE_SECONDS = 45


def is_jingle(path: Path, sequence: bytes | None = None) -> bool:
    """True for a file that is not a song: a fanfare, the jingle of an ocarina song, a sound effect. They are told by the
    pack's own label (the type line of an .ootrs `.meta`, the categories of an .mmrs or a .zseq name), else by their
    shape: a sequence that never loops and lasts under 45 seconds."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".ootrs":
            with zipfile.ZipFile(path) as pack:
                meta = next((n for n in pack.namelist() if n.lower().endswith(".meta")), None)
                lines = pack.read(meta).decode("utf-8", "replace").splitlines() if meta else []
            kind = lines[2].strip().lower() if len(lines) > 2 else ""
            if kind in ("fanfare", "ocarinasong"):
                return True
            if kind == "bgm":
                return False
        elif suffix in (".mmrs", ".zseq"):
            if suffix == ".mmrs":
                with zipfile.ZipFile(path) as pack:
                    text = pack.read("categories.txt").decode("utf-8", "replace")
                cats = [int(x) for x in re.split("[,-]", text) if x.strip().isdigit()]
            else:
                found = re.match(r".*_[0-9A-Fa-f]+_([0-9\-]+)$", path.stem)
                cats = [int(x) for x in found.group(1).split("-")] if found else []
            if cats:
                return set(cats) <= JINGLE_CATEGORIES
    except (OSError, KeyError, zipfile.BadZipFile):
        pass
    try:  # no label: by its shape
        song = n64seq.parse(sequence if sequence is not None else read_sequence(path))
        return not song.loops and float(n64synth.seconds(song)(song.length)) < SHORT_JINGLE_SECONDS
    except Exception:
        return False


_ROMS: dict[Path, n64rom.Rom] = {}


def _rom(path: Path) -> n64rom.Rom:
    if path not in _ROMS:
        _ROMS[path] = n64rom.Rom(path)
    return _ROMS[path]


def font_number(path: Path) -> tuple[str, int] | None:
    """(game, soundfont) a music file asks for, game being "oot" or "mm": the bank line of an .ootrs `.meta`, the
    `_BANK_` of a .zseq name (Ocarina of Time banks), the `BANK.zseq` inside an .mmrs (Majora's Mask banks, in hex).
    None when the file brings its own bank (.zbank) or names none."""
    suffix = path.suffix.lower()
    try:
        if suffix in (".ootrs", ".mmrs"):
            with zipfile.ZipFile(path) as pack:
                names = pack.namelist()
                if any(n.lower().endswith(".zbank") for n in names):
                    return None
                if suffix == ".mmrs":
                    seq = next((n for n in names if n.lower().endswith(".zseq")), None)
                    return ("mm", int(Path(seq).stem, 16)) if seq else None
                meta = next((n for n in names if n.lower().endswith(".meta")), None)
                return ("oot", int(pack.read(meta).decode("utf-8", "replace").splitlines()[1].strip(), 16)) \
                    if meta else None
        if suffix in (".zseq", ".seq"):
            return "oot", int(path.stem.split("_")[-2], 16)
    except (ValueError, IndexError, OSError, zipfile.BadZipFile):
        pass
    return None


def _rom_of(roms: list[Path], game: str) -> n64rom.Rom | None:
    return next((r for r in map(_rom, roms) if r.game == game), None)


def _own_bank(path: Path) -> tuple[str, bytes, bytes, dict[int, bytes]] | None:
    """(game, `.zbank`, `.bankmeta`, `.zsound` files by placeholder offset) of a pack that brings its own soundfont."""
    suffix = path.suffix.lower()
    if suffix not in (".ootrs", ".mmrs"):
        return None
    try:
        with zipfile.ZipFile(path) as pack:
            names = pack.namelist()
            bank = next((n for n in names if n.lower().endswith(".zbank")), None)
            meta = next((n for n in names if n.lower().endswith(".bankmeta")), None)
            if bank is None or meta is None:
                return None
            sounds: dict[int, bytes] = {}
            listed: dict[str, int] = {}
            for name in names:  # .ootrs: `ZSOUND:file:offset` lines of the .meta
                if name.lower().endswith(".meta"):
                    for line in pack.read(name).decode("utf-8", "replace").splitlines():
                        parts = line.strip().split(":")
                        if len(parts) == 3 and parts[0].upper() == "ZSOUND":
                            listed[parts[1]] = int(parts[2], 16)
            for name in names:
                if not name.lower().endswith(".zsound"):
                    continue
                base = Path(name).name
                if base in listed:
                    offset = listed[base]
                else:  # .mmrs: the offset ends the file name, `Name_75727401.zsound`
                    offset = int(Path(base).stem.rsplit("_", 1)[-1], 16)
                sounds[offset] = pack.read(name)
            return ("oot" if suffix == ".ootrs" else "mm"), pack.read(bank), pack.read(meta), sounds
    except (ValueError, OSError, zipfile.BadZipFile, KeyError):
        return None


def _font(roms: list[Path], source: Path) -> n64rom.Font | None:
    """The soundfont a song asks for: the game's own (from its ROM) or the one the pack brings (its samples come from
    the ROM or the pack's `.zsound` files); None if it cannot be had (then the built-in synthesiser plays)."""
    wanted = font_number(source)
    if wanted is not None:
        rom = _rom_of(roms, wanted[0])
        return rom.font(wanted[1]) if rom is not None else None
    own = _own_bank(source)
    if own is None:
        return None
    rom = _rom_of(roms, own[0])
    if rom is None:
        return None
    try:
        return rom.custom_font(own[1], own[2], own[3])
    except n64rom.RomError:  # damaged bank: the built-in synthesiser plays the song
        return None


def games_needed(files: list[Path]) -> set[str]:
    """Which game's ROM ("oot", "mm") the soundfonts of these songs come from."""
    games = set()
    for path in files:
        wanted = font_number(path)
        if wanted is not None:
            games.add(wanted[0])
        else:
            own = _own_bank(path)
            if own is not None:
                games.add(own[0])
    return games


def to_pcm(sequence: bytes, max_seconds: float = 300.0,
           font: n64rom.Font | None = None) -> tuple[np.ndarray, int, int | None]:
    """(int16 stereo samples, loop start sample, loop end sample or None) of a sequence."""
    song = n64seq.parse(sequence)
    if not song.notes:
        raise ValueError("no notes")
    audio, loop_start, loop_end = n64synth.render(song, max_seconds, font)
    return np.clip(np.rint(audio * 32767), -32768, 32767).astype(np.int16), loop_start, loop_end


def write_wav(path: Path, pcm: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(n64synth.RATE)
        w.writeframes(pcm.astype("<i2").tobytes())


def to_bwav(sequence: bytes, max_seconds: float = 300.0, font: n64rom.Font | None = None) -> bytes:
    pcm, loop_start, loop_end = to_pcm(sequence, max_seconds, font)
    if loop_end is not None and loop_start > 0:
        return bwav.build(pcm, n64synth.RATE, loop_start, len(pcm))
    return bwav.build(pcm, n64synth.RATE)


def _convert(job: tuple[Path, Path, float, bool, list[Path], float]) -> tuple[Path, str | None]:
    source, target, max_seconds, preview, roms, release = job
    n64synth.RELEASE_SCALE = release
    try:
        sequence = read_sequence(source)
        font = _font(roms, source)
        target.parent.mkdir(parents=True, exist_ok=True)
        if preview:
            pcm, _, _ = to_pcm(sequence, max_seconds, font)
            write_wav(target.with_suffix(".wav"), pcm)
        target.write_bytes(to_bwav(sequence, max_seconds, font))
        return source, None
    except Exception as exc:  # reported, the other songs go on
        return source, f"{type(exc).__name__}: {exc}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=Path, help="a music file or a folder of them")
    ap.add_argument("-o", "--out", type=Path, required=True, help="folder the BWAV files are written to")
    ap.add_argument("--jobs", type=int, default=max(1, (multiprocessing.cpu_count() or 2) - 1))
    ap.add_argument("--max-seconds", type=float, default=300.0, help="longest song kept (default 300)")
    ap.add_argument("--rom", type=Path, action="append", default=[],
                    help="your Ocarina of Time (oot.z64) and/or Majora's Mask (mm.z64) ROM, NTSC-U 1.0; repeat the "
                         "option for both. The songs are played with the game's own instruments. Without the ROM, or "
                         "for a song whose bank is not in it, a built-in synthesiser plays the notes")
    ap.add_argument("--release-scale", type=float, default=n64synth.RELEASE_SCALE,
                    help="multiplies how long notes take to fade out after they end (default %(default)s: the game's "
                         "own durations)")
    ap.add_argument("--wav", action="store_true", help="also write a WAV of each song, to listen to it anywhere")
    ap.add_argument("--with-jingles", action="store_true",
                    help="also convert fanfares, ocarina-song jingles and sound effects (skipped by default: not songs)")
    ap.add_argument("--own-banks-only", action="store_true",
                    help="only the songs that bring their own soundfont (.zbank)")
    ap.add_argument("--force", action="store_true", help="convert again what is already in the output folder")
    args = ap.parse_args(argv)
    if args.source.is_dir():
        files = sorted(p for p in args.source.rglob("*") if p.suffix.lower() in EXTENSIONS)
        if args.own_banks_only:
            files = [p for p in files if font_number(p) is None and _own_bank(p) is not None]
        if not args.with_jingles:
            songs = [p for p in files if not is_jingle(p)]
            if len(songs) != len(files):
                print(f"{len(files) - len(songs)} fanfare(s) / sound effect(s) left out (not songs; --with-jingles keeps them)")
            files = songs
        jobs = [(p, args.out / p.relative_to(args.source).with_suffix(".bwav"), args.max_seconds, args.wav, args.rom, args.release_scale) for p in files]
    else:
        jobs = [(args.source, args.out / args.source.with_suffix(".bwav").name, args.max_seconds, args.wav, args.rom, args.release_scale)]
    for path in args.rom:
        try:
            _rom(path)  # fail now, not in every worker
        except (OSError, n64rom.RomError) as exc:
            ap.error(f"--rom {path}: {exc}")
    todo = [j for j in jobs if args.force or not j[1].is_file()]
    print(f"{len(jobs)} song(s), {len(jobs) - len(todo)} already converted, {len(todo)} to do")
    failed = []
    if args.jobs > 1 and len(todo) > 1:
        with multiprocessing.Pool(args.jobs) as pool:
            results = pool.imap_unordered(_convert, todo)
            for i, (source, error) in enumerate(results, 1):
                if error:
                    failed.append((source, error))
                if i % 25 == 0 or i == len(todo):
                    print(f"{i} / {len(todo)}", flush=True)
    else:
        for i, job in enumerate(todo, 1):
            source, error = _convert(job)
            if error:
                failed.append((source, error))
            print(f"{i} / {len(todo)}  {source.name}", flush=True)
    for source, error in failed:
        print(f"not converted: {source.name}: {error}", file=sys.stderr)
    print(f"done: {len(todo) - len(failed)} converted, {len(failed)} failed")
    return 1 if failed and len(failed) == len(todo) else 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
