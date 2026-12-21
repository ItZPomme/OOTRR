"""The sound banks of an Ocarina of Time or Majora's Mask (N64, NTSC-U 1.0) ROM: the instrument samples that the music sequences play.

The player supplies their own ROM (`oot.z64`; `.v64` / `.n64` byte orders are converted); nothing of it is stored here. What
is read, all verified on a retail 1.0 ROM:

* the file table (`dmadata`, at 0x7430) gives the raw `Audiobank` (soundfonts), `Audiotable` (sample data) and the
  compressed `code`, which holds the three audio tables (soundfonts at +0x1026A0, sample banks at +0x1031C0);
* a table has a 16-byte header (entry count) and 16-byte entries: offset, size, medium, cache policy, 3 u16 (for a
  soundfont: the two sample bank ids, the instrument and drum counts); a sample bank entry of size 0 is an alias of the
  bank whose index is in its offset field;
* a soundfont starts with the offsets of the drum list and sound effect list, then one offset per instrument. An
  instrument (0x20 bytes) holds the key range of its normal sample, a release rate, an envelope and up to three tuned
  samples (low, normal, high); a drum (0x10) one tuned sample, a pan and an envelope. A tuned sample is the sample's
  offset and its tuning (a float: 1.0 plays the sample at 32 kHz on middle C, key 39);
* a sample is a size and codec word, the offset of its data in the sample bank, a loop (start, end, count; infinite
  is 0xFFFFFFFF) and a VADPCM book (order, predictors, s16 vectors); the data is 9-byte frames of 16 samples;
* an envelope is a list of (delay, level) pairs: a delay > 0 ramps to the level over that many audio frames, 0
  stops, -1 holds until the note ends, -2 jumps to the pair numbered by the level, -3 restarts.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np



@dataclass(frozen=True)
class Game:
    name: str
    crc1: int  # of the retail NTSC-U 1.0 ROM
    dmadata: int  # ROM offset of the file table
    code: int  # its entry for the `code` file (compressed; holds the audio tables)
    font_table: int  # offsets in the decompressed `code`
    bank_table: int
    audiobank: int = 3
    audiotable: int = 5


GAMES = {
    "oot": Game("Ocarina of Time", 0xEC7011B7, 0x7430, 27, 0x1026A0, 0x1031C0),
    "mm": Game("Majora's Mask", 0x5354631C, 0x1A500, 31, 0x13B6C0, 0x13C380),
}


class RomError(ValueError):
    pass


def _yaz0(data: bytes, offset: int) -> bytes:
    if data[offset:offset + 4] != b"Yaz0":
        raise RomError("compressed file is not Yaz0")
    size = struct.unpack_from(">I", data, offset + 4)[0]
    out = bytearray()
    p = offset + 16
    while len(out) < size:
        code = data[p]
        p += 1
        for bit in range(8):
            if len(out) >= size:
                break
            if code & (0x80 >> bit):
                out.append(data[p])
                p += 1
            else:
                b1, b2 = data[p], data[p + 1]
                p += 2
                dist = ((b1 & 15) << 8) | b2
                n = b1 >> 4
                if n == 0:
                    n = data[p] + 0x12
                    p += 1
                else:
                    n += 2
                s = len(out) - dist - 1
                for k in range(n):
                    out.append(out[s + k])
    return bytes(out)


def _big_endian(data: bytes) -> bytes:
    head = data[:4]
    if head == b"\x80\x37\x12\x40":
        return data
    if head == b"\x37\x80\x40\x12":  # .v64: bytes swapped in pairs
        out = bytearray(data)
        out[0::2], out[1::2] = data[1::2], data[0::2]
        return bytes(out)
    if head == b"\x40\x12\x37\x80":  # .n64: words swapped
        out = bytearray(data)
        for i in range(4):
            out[i::4] = data[3 - i::4]
        return bytes(out)
    raise RomError("not a Nintendo 64 ROM")


@dataclass
class Sample:
    pcm: np.ndarray  # int16
    loop_start: int
    loop_end: int
    loop_count: int  # 0: plays once; anything else loops


@dataclass
class Tuned:
    sample: Sample
    tuning: float


@dataclass
class Envelope:
    points: list[tuple[int, int]]  # (delay, level) up to the first stop / hold / jump / restart


@dataclass
class Instrument:
    low_key: int
    high_key: int
    release: int
    envelope: Envelope
    low: Tuned | None
    normal: Tuned | None
    high: Tuned | None

    def pick(self, key: int) -> Tuned | None:
        order = (self.low, self.normal, self.high) if key < self.low_key else \
            (self.high, self.normal, self.low) if key > self.high_key else (self.normal, self.low, self.high)
        return next((t for t in order if t is not None), None)


@dataclass
class Drum:
    release: int
    pan: int
    envelope: Envelope
    tuned: Tuned | None


@dataclass
class Font:
    instruments: list[Instrument | None] = field(default_factory=list)
    drums: list[Drum | None] = field(default_factory=list)


class Rom:
    """A retail NTSC-U 1.0 ROM of Ocarina of Time or Majora's Mask: `.game` is "oot" or "mm"."""

    def __init__(self, path: Path):
        data = _big_endian(Path(path).read_bytes())
        crc = struct.unpack_from(">I", data, 0x10)[0] if len(data) > 0x14 else 0
        found = next((key for key, g in GAMES.items() if g.crc1 == crc and len(data) >= 0x2000000), None)
        if found is None:
            raise RomError("this is not the Ocarina of Time or Majora's Mask NTSC-U 1.0 ROM "
                           "(CRC1 EC7011B7 / 5354631C)")
        self.game = found
        self.info = GAMES[found]
        self.data = data
        self.bank = self._file(self.info.audiobank)
        self.table = self._file(self.info.audiotable)
        code = self._file(self.info.code)
        self.fonts = self._table(code, self.info.font_table)
        self.banks = self._table(code, self.info.bank_table)
        self._fonts: dict[int, Font | None] = {}
        self._samples: dict[tuple[int, int], Sample] = {}

    def _file(self, index: int) -> bytes:
        v0, v1, r0, r1 = struct.unpack_from(">IIII", self.data, self.info.dmadata + 16 * index)
        if r1 == 0:  # stored as is
            return self.data[r0:r0 + (v1 - v0)]
        return _yaz0(self.data, r0)

    @staticmethod
    def _table(code: bytes, at: int) -> list[tuple]:
        count = struct.unpack_from(">H", code, at)[0]
        return [struct.unpack_from(">IIBBHHH", code, at + 16 + 16 * i) for i in range(count)]

    def font(self, number: int) -> Font | None:
        """The soundfont `number` (None if the ROM has no such one)."""
        if number not in self._fonts:
            self._fonts[number] = self._load_font(number) if 0 <= number < len(self.fonts) else None
        return self._fonts[number]

    def _bank(self, ident: int) -> tuple[int, int] | None:
        if ident >= len(self.banks):
            return None
        offset, size, *_ = self.banks[ident]
        if size == 0:  # an alias of another bank
            return self._bank(offset) if offset != ident else None
        return offset, size

    def _load_font(self, number: int) -> Font:
        offset, size, _, _, banks, counts, _ = self.fonts[number]
        raw = self.bank[offset:offset + size]
        return self._build_font(raw, [b for b in (banks >> 8, banks & 255) if b != 255], counts >> 8, counts & 255)

    def custom_font(self, bank: bytes, meta: bytes, zsounds: dict[int, bytes] | None = None) -> Font:
        """A soundfont a music pack brings (`.zbank`, with its `.bankmeta`: medium, cache, the two sample banks, the
        instrument and drum counts). Its samples are the game's (sample bank offsets) or the pack's own `.zsound`
        files, which the bank points at through placeholder offsets (`zsounds`: placeholder -> data)."""
        if len(meta) < 6:  # some packs leave out the last field (the effect count)
            raise RomError("bank metadata too short")
        meta = meta.ljust(8, b"\0")
        _, _, banks, counts, _ = struct.unpack_from(">BBHHH", meta, 0)
        return self._build_font(bank, [b for b in (banks >> 8, banks & 255) if b != 255], counts >> 8, counts & 255,
                                zsounds or {})

    def _build_font(self, raw: bytes, sample_banks: list[int], n_inst: int, n_drum: int,
                    zsounds: dict[int, bytes] | None = None) -> Font:
        font = Font()
        drum_at, _sfx = struct.unpack_from(">II", raw, 0)
        pointers = struct.unpack_from(f">{n_inst}I", raw, 8) if 8 + 4 * n_inst <= len(raw) else ()
        for pointer in pointers:
            font.instruments.append(self._safe(self._instrument, raw, pointer, sample_banks, zsounds) if pointer else None)
        if drum_at and n_drum and drum_at + 4 * n_drum <= len(raw):
            for pointer in struct.unpack_from(f">{n_drum}I", raw, drum_at):
                font.drums.append(self._safe(self._drum, raw, pointer, sample_banks, zsounds) if pointer else None)
        return font

    @staticmethod
    def _safe(build, *args):
        """A damaged entry of a bank a pack brings is left out instead of failing the whole song."""
        try:
            return build(*args)
        except (struct.error, IndexError, ValueError):
            return None

    @staticmethod
    def _envelope(raw: bytes, at: int) -> Envelope:
        points = []
        for i in range(64):
            delay, level = struct.unpack_from(">hh", raw, at + 4 * i)
            points.append((delay, level))
            if delay <= 0:
                break
        return Envelope(points)

    def _instrument(self, raw: bytes, at: int, banks: list[int], zsounds=None) -> Instrument | None:
        _, low, high, release, env = struct.unpack_from(">BBBBI", raw, at)
        tuned = []
        for k in range(3):
            pointer, tuning = struct.unpack_from(">If", raw, at + 8 + 8 * k)
            tuned.append(self._tuned(raw, pointer, tuning, banks, zsounds) if pointer else None)
        return Instrument(low, high, release, self._envelope(raw, env), *tuned)

    def _drum(self, raw: bytes, at: int, banks: list[int], zsounds=None) -> Drum | None:
        release, pan, _, _, pointer, tuning, env = struct.unpack_from(">BBBBIfI", raw, at)
        return Drum(release, pan, self._envelope(raw, env), self._tuned(raw, pointer, tuning, banks, zsounds) if pointer else None)

    def _tuned(self, raw: bytes, at: int, tuning: float, banks: list[int], zsounds=None) -> Tuned | None:
        sample = self._sample(raw, at, banks, zsounds)
        return Tuned(sample, tuning) if sample is not None else None

    def _sample(self, raw: bytes, at: int, banks: list[int], zsounds=None) -> Sample | None:
        word, address, loop, book = struct.unpack_from(">IIII", raw, at)
        codec, size = (word >> 28) & 7, word & 0xFFFFFF
        if codec != 0 or size == 0:  # only VADPCM samples are used by the music
            return None
        if zsounds and address in zsounds:  # a sample the pack brings
            return self._decode(raw, zsounds[address][:size], loop, book)
        flag = (word >> 25) & 1
        order = banks[flag:] + banks[:flag] if len(banks) > 1 else banks
        for ident in order:
            where = self._bank(ident)
            if where is None or address + size > where[1]:
                continue
            key = (ident, address)
            if key not in self._samples:
                data = self.table[where[0] + address:where[0] + address + size]
                self._samples[key] = self._decode(raw, data, loop, book)
            return self._samples[key]
        # a bank a pack brings may point past the end of its sample bank: the game does not check, the address is
        # then still an offset from the bank's start in the whole sample file
        for ident in order:
            where = self._bank(ident)
            if where is not None and where[0] + address + size <= len(self.table):
                key = (ident, address)
                if key not in self._samples:
                    data = self.table[where[0] + address:where[0] + address + size]
                    self._samples[key] = self._decode(raw, data, loop, book)
                return self._samples[key]
        return None

    @staticmethod
    def _decode(raw: bytes, data: bytes, loop: int, book: int) -> Sample:
        order, predictors = struct.unpack_from(">ii", raw, book)
        # VADPCM always predicts from the last 2 samples: 2 vectors of 8 per predictor. (The `order` of a bank a pack
        # brings can read 4; the vectors that follow are still 2 per predictor.)
        vectors = np.frombuffer(raw[book + 8:book + 8 + predictors * 32], ">i2") \
            .reshape(predictors, 2, 8).astype(np.int64).tolist()
        start, end, count = struct.unpack_from(">III", raw, loop) if loop else (0, 0, 0)
        out: list[int] = []
        prev = [0] * 16
        for p in range(0, len(data) - 8, 9):
            head = data[p]
            scale, pred = head >> 4, head & 15
            nibbles = []
            for b in data[p + 1:p + 9]:
                nibbles += (b >> 4, b & 15)
            residual = [((n - 16) if n > 7 else n) << scale for n in nibbles]
            if pred >= predictors:  # damaged data: no prediction beyond the book
                pred = 0
            v0, v1 = vectors[pred][0], vectors[pred][1]
            first = None
            for half in range(2):
                ix = residual[half * 8:half * 8 + 8]
                a2, a1 = (prev[14], prev[15]) if half == 0 else (first[6], first[7])
                block = []
                for j in range(8):
                    acc = v0[j] * a2 + v1[j] * a1
                    for k in range(j):
                        acc += v1[j - 1 - k] * ix[k]
                    value = (acc >> 11) + ix[j]
                    block.append(-32768 if value < -32768 else 32767 if value > 32767 else value)
                if half == 0:
                    first = block
                out += block
            prev = out[-16:]
        return Sample(np.array(out, dtype=np.int16), start, end, count)
