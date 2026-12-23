"""Cosmetic sound effects: a sound of the game can play another one, or a file of the player's.

The sounds are in `Sound/Resource/*.bars.zs`, one BARS archive per actor or menu (`SE_Animal_Cucco_Cry02` is in
`Animal_Cucco.bars.zs`). Each entry holds a BWAV block (DSP-ADPCM, 48 kHz):

- a **short** sound is whole in the block (header, then the samples of every channel);
- a **long** one keeps only its first 14336 samples there (the "prefetch": the BWAV header with `0xC` = 1 and the second
  sample count of each channel = 14336, then the first 8192 bytes of each channel, one after the other; the data offsets
  of the header stay those of the whole file) and the rest is streamed from `Sound/Resource/Stream/<name>.bwav`.

Playing sound B in the place of sound A writes B's audio under A's name: the block keeps its size (the archive is not
resized: the RESTBL stays right) and, for a long B, the stream file is written too. A sound too long for a short A's
block is cut (with a short fade). A disabled sound gets silence in its place (no stream file needed). Sounds are always read from the original RomFS, so two sounds can trade places.
Which sounds there are, and which entries each one is made of, is in `data/sounds.json` (the list of the OoT Randomizer's
sound options: items, voices, misc). Not part of the settings nor of the seed (like the music); `random` depends on the
seed only. **[to validate in game]**
"""

from __future__ import annotations

import json
import random
import struct
from pathlib import Path

import numpy as np

from . import audio
from .formats import bars, bwav

DATA = Path(__file__).with_name("data") / "sounds.json"
BARS_DIR = "Sound/Resource"
STREAM_DIR = "Sound/Resource/Stream"
PREFETCH = 14336  # samples of a long sound that its BARS block keeps
PREFETCH_BYTES = 8192  # per channel
FRAME_SAMPLES, FRAME_BYTES = 14, 8  # DSP-ADPCM: 8 bytes hold 14 samples

RANDOM, VANILLA, DISABLED, CUSTOM = "random", "vanilla", "disabled", "custom:"
SILENCE_SAMPLES = FRAME_SAMPLES * 16  # a disabled sound: short enough for every block
_catalog: dict | None = None


def catalog() -> dict:
    global _catalog
    if _catalog is None:
        _catalog = json.loads(DATA.read_text(encoding="utf-8"))
    return _catalog


def sounds() -> dict[str, dict]:
    return catalog()["sounds"]


def categories() -> dict[str, str]:
    return catalog()["categories"]


def label(key: str) -> str:
    return sounds()[key]["label"]


def romfs_files() -> set[str]:
    """The files the sounds read from the RomFS (kept from a Longshot install): the archives and the streams of the long
    sounds (the ones a RomFS does not have are skipped)."""
    return ({f"{BARS_DIR}/{b}.bars.zs" for s in sounds().values() for b, _ in s["entries"]}
            | {f"{STREAM_DIR}/{e}.bwav" for s in sounds().values() for _, e in s["entries"]})


def custom_dir() -> Path:
    """The folder of the player's own sounds (WAV, MP3, OGG, FLAC, BWAV...), where the app imports them."""
    from .tools.longshot_support import app_data_dir
    return app_data_dir() / "OoTRR" / "custom_sounds"


def is_custom(choice: str) -> bool:
    return choice.startswith(CUSTOM) and len(choice) > len(CUSTOM)


def custom_files(folder: Path | None = None) -> list[str]:
    folder = folder or custom_dir()
    kinds = (".bwav", *audio.EXTENSIONS)
    return sorted(CUSTOM + p.relative_to(folder).as_posix() for p in folder.rglob("*")
                  if p.suffix.lower() in kinds) if folder.is_dir() else []


def check_choices(choices: dict[str, str] | None) -> dict[str, str]:
    """{sound: VANILLA, RANDOM, DISABLED, another sound or `custom:FILE`}, checked."""
    choices = dict(choices or {})
    for key, choice in choices.items():
        if key not in sounds():
            raise ValueError(f"sound: unknown sound {key!r} (--list-sounds shows them)")
        if choice not in (VANILLA, RANDOM, DISABLED) and choice not in sounds() and not is_custom(choice):
            raise ValueError(f"sound: {key}={choice!r}: {VANILLA}, {RANDOM}, {DISABLED}, a sound (--list-sounds) or {CUSTOM}FILE expected")
    return choices


def valid_saved(saved: dict | None) -> dict[str, str]:
    if not isinstance(saved, dict):
        return {}
    return {k: c for k, c in saved.items()
            if k in sounds() and isinstance(c, str) and c != k and (c in (RANDOM, DISABLED) or c in sounds() or is_custom(c))}


def parse_choices(entries: list[str] | None) -> dict[str, str]:
    """`SOUND=CHOICE` command line values -> {sound: choice}."""
    choices = {}
    for entry in entries or []:
        key, _, choice = entry.partition("=")
        choices[key.strip()] = choice.strip()
    return check_choices(choices)


def app_choices(config: Path | None = None) -> dict[str, str]:
    """The choices of the desktop app's Sounds tab: what multiworld and Archipelago builds use."""
    if config is None:
        from .tools.longshot_support import app_data_dir
        config = app_data_dir() / "OoTRR" / "longshot_app.json"
    try:
        return valid_saved(json.loads(config.read_text(encoding="utf-8")).get("sounds"))
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def draw(seed: int | str, choices: dict[str, str]) -> dict[str, str]:
    """{sound: the sound (or `custom:FILE`, or DISABLED) that plays in its place}: RANDOM takes another sound of the same category."""
    choices = check_choices(choices)
    plan = {}
    for key, choice in choices.items():
        if choice == VANILLA or choice == key:
            continue
        if choice == RANDOM:
            pool = sorted(k for k, s in sounds().items() if s["category"] == sounds()[key]["category"] and k != key)
            choice = random.Random(f"sound:{key}:{seed}").choice(pool)
        plan[key] = choice
    return plan


# ---- BWAV blocks ----------------------------------------------------------------------------------------------------

def _layout(bw: bytes) -> tuple[int, int, int, list[int]]:
    """(channels, total samples, data start, data offset of each channel) of a BWAV (whole file or prefetch block)."""
    count = struct.unpack_from("<H", bw, 0xE)[0]
    total = struct.unpack_from("<I", bw, bwav.HEADER + 8)[0]
    offsets = [struct.unpack_from("<I", bw, bwav.HEADER + bwav.RECORD * c + 0x30)[0] for c in range(count)]
    return count, total, min(offsets), offsets


def _frames(samples: int) -> int:
    return -(-samples // FRAME_SAMPLES) * FRAME_BYTES


def _whole(bw: bytes) -> bytes:
    """A whole BWAV file cut to its real size (a block of a short sound is padded)."""
    count, total, _, offsets = _layout(bw)
    return bw[:max(offsets) + _frames(total)]


def _prefetch(bw: bytes) -> bytes:
    """The BARS block of a long sound: its header (flag and second sample counts changed) and the first bytes of every
    channel."""
    count, total, start, offsets = _layout(bw)
    head = bytearray(bw[:start])
    struct.pack_into("<H", head, 0xC, 1)
    for c in range(count):
        struct.pack_into("<I", head, bwav.HEADER + bwav.RECORD * c + 0xC, PREFETCH)
    return bytes(head) + b"".join(bw[o:o + PREFETCH_BYTES] for o in offsets)


def _fit_pcm(pcm: np.ndarray, channels: int) -> np.ndarray:
    if pcm.shape[1] == channels:
        return pcm
    if channels == 1:
        return pcm.astype(np.float64).mean(axis=1, keepdims=True).astype(np.int16)
    return np.repeat(pcm[:, :1], channels, axis=1)


def _build(pcm: np.ndarray, channels: int, rate: int = 48000) -> bytes:
    return bwav.build(_fit_pcm(pcm, channels), rate)


def _cut(pcm: np.ndarray, samples: int) -> np.ndarray:
    """The first `samples` of the audio, faded out over the last 20 ms."""
    out = pcm[:samples].astype(np.float64)
    fade = min(len(out), 960)
    out[len(out) - fade:] *= np.linspace(1.0, 0.0, fade)[:, None]
    return out.astype(np.int16)


def make_block(source: bytes, channels: int, size: int, streamed: bool) -> tuple[bytes, bytes | None]:
    """(the BARS block of `size` bytes, the stream file or None) that make a sound of `channels` channels play the
    whole BWAV `source`. `streamed`: the original has a stream file, so a long source may use it."""
    count, total, start, _ = _layout(source)
    if count != channels:
        rate, pcm = bwav.decode(source)
        source = _build(pcm, channels, rate)
        count, total, start, _ = _layout(source)
    if streamed and total > PREFETCH and start + channels * PREFETCH_BYTES <= size:
        block = _prefetch(source)
        return block + bytes(size - len(block)), source
    whole = _whole(source)
    if len(whole) > size:  # too long for the block: cut it, a sample at a time until the file fits
        rate, pcm = bwav.decode(source)
        samples = (size - start - bwav.ALIGN * channels) // channels // FRAME_BYTES * FRAME_SAMPLES
        while True:
            whole = _whole(_build(_cut(pcm, samples), channels, rate))
            if len(whole) <= size or samples <= FRAME_SAMPLES:
                break
            samples -= FRAME_SAMPLES * 8
    return whole + bytes(size - len(whole)), None


# ---- reading the game ----------------------------------------------------------------------------------------------

class _Game:
    """The RomFS's sound archives (decompressed once) and the audio of their entries."""

    def __init__(self, romfs: Path, codec):
        self.romfs, self.codec = Path(romfs), codec
        self._bars: dict[str, tuple[bytes, dict[str, bars.Entry]]] = {}

    def archive(self, name: str) -> tuple[bytes, dict[str, bars.Entry]]:
        if name not in self._bars:
            data = self.codec.decompress(self.romfs / BARS_DIR / f"{name}.bars.zs")
            entries: dict[str, bars.Entry] = {}
            for e in bars.parse(data):
                entries.setdefault(e.name, e)
            self._bars[name] = (data, entries)
        return self._bars[name]

    def block(self, archive: str, entry: str) -> bytes:
        data, entries = self.archive(archive)
        e = entries[entry]
        return data[e.asset:e.asset + e.asset_size]

    def has_stream(self, entry: str) -> bool:
        return (self.romfs / STREAM_DIR / f"{entry}.bwav").is_file()

    def audio(self, archive: str, entry: str) -> bytes:
        """The whole BWAV of a sound: the stream file of a long one, else its block."""
        block = self.block(archive, entry)
        if struct.unpack_from("<H", block, 0xC)[0] == 1 and self.has_stream(entry):
            return (self.romfs / STREAM_DIR / f"{entry}.bwav").read_bytes()
        return _whole(block)

    def channels(self, archive: str, entry: str) -> int:
        return struct.unpack_from("<H", self.block(archive, entry), 0xE)[0]


def _zstd(data: bytes) -> bytes:
    import zstandard
    return zstandard.ZstdCompressor(level=16).compress(data)


def _custom_bwav(folder: Path, choice: str) -> bytes:
    path = folder / choice[len(CUSTOM):]
    if path.suffix.lower() == ".bwav":
        return _whole(path.read_bytes())
    return bwav.build(audio.load(path))


def write(romfs: Path, out_romfs: Path, codec, seed: int | str, choices: dict[str, str] | None,
          custom_folder: Path | None = None) -> list[str]:
    """Write the archives and streams of the sounds that change into the mod. Returns report lines."""
    plan = draw(seed, choices or {})
    if not plan:
        return []
    game = _Game(romfs, codec)
    folder = custom_folder or custom_dir()
    report: list[str] = []
    changed: dict[str, bytearray] = {}
    streams: dict[str, bytes] = {}
    cache: dict[tuple, tuple[bytes, bytes | None]] = {}
    for key, choice in plan.items():
        entries = sounds()[key]["entries"]
        try:
            if choice == DISABLED:
                sources = [(DISABLED, DISABLED, bwav.build(np.zeros((SILENCE_SAMPLES, 1), np.int16)))]
            elif is_custom(choice):
                sources = [("custom", choice, _custom_bwav(folder, choice))]
            else:
                sources = [(a, e, None) for a, e in sounds()[choice]["entries"]]
        except (OSError, ValueError, audio.AudioError, bwav.BwavError) as exc:
            report.append(f"sound {key}: {choice} not played ({exc})")
            continue
        done = 0
        for i, (archive, entry) in enumerate(entries):
            if not (romfs / BARS_DIR / f"{archive}.bars.zs").is_file():
                continue
            data, known = game.archive(archive)
            if entry not in known:
                continue
            e = known[entry]
            channels, streamed = game.channels(archive, entry), game.has_stream(entry)
            src_archive, src_entry, raw = sources[i % len(sources)]
            ident = (src_archive, src_entry, channels, e.asset_size, streamed)
            if ident not in cache:
                if raw is None:
                    raw = game.audio(src_archive, src_entry)
                cache[ident] = make_block(raw, channels, e.asset_size, streamed)
            block, stream = cache[ident]
            out = changed.setdefault(archive, bytearray(data))
            out[e.asset:e.asset + e.asset_size] = block
            if stream is not None:
                streams[entry] = stream
            done += 1
        report.append(f"sound {key}: {done} of {len(entries)} entries play {'nothing (disabled)' if choice == DISABLED else choice}")
    for archive, data in changed.items():
        dest = out_romfs / BARS_DIR / f"{archive}.bars.zs"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(_zstd(bytes(data)))  # like the originals: no dictionary
    for entry, data in streams.items():
        dest = out_romfs / STREAM_DIR / f"{entry}.bwav"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    return report
