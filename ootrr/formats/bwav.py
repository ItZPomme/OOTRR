"""BWAV: the stream files of `Sound/Resource/Stream` (DSP-ADPCM, one record per channel).

    0x00 "BWAV", 0xFEFF byte order mark, version 1, CRC32, 2 bytes of zero, channel count (u16)
    0x10 one 0x4C-byte record per channel:
         codec (1 = DSP-ADPCM), pan (0 left, 1 right), rate, total samples, samples,
         16 coefficients (s16), offset of the channel's frames (twice), loop flag, loop end, loop start,
         the decoder's state at the loop start: header byte, history 1, history 2 (s16 each)
    the frames of every channel, the data of a channel starting on a multiple of 64 bytes.

A loop end of 0xFFFFFFFF with a start of 0 loops the whole stream (what the game's music does). The CRC is not checked
by the game (a stream whose data was zeroed, with the old CRC, plays), so it is only filled in for tidiness.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import dspadpcm

RECORD = 0x4C
HEADER = 0x10
ALIGN = 64
WHOLE = 0xFFFFFFFF


class BwavError(ValueError):
    pass


@dataclass
class Channel:
    pan: int
    coefs: list[int]
    offset: int
    loop_state: tuple[int, int, int]


@dataclass
class Info:
    channels: list[Channel]
    rate: int
    samples: int
    loop_start: int
    loop_end: int  # WHOLE: the whole stream

    @property
    def header_size(self) -> int:
        return HEADER + RECORD * len(self.channels)

    @property
    def looped(self) -> bool:
        return self.loop_end != 0 or self.loop_start != 0


def header_size(channels: int) -> int:
    """Bytes of the file header that BGM_Static.bars keeps a copy of."""
    return HEADER + RECORD * channels


def parse(data: bytes) -> Info:
    if data[:4] != b"BWAV" or len(data) < HEADER:
        raise BwavError("not a BWAV file")
    count = struct.unpack_from("<H", data, 14)[0]
    if not 1 <= count <= 8 or len(data) < header_size(count):
        raise BwavError("damaged BWAV header")
    channels, rate, samples, ls, le = [], 0, 0, 0, 0
    for c in range(count):
        base = HEADER + RECORD * c
        codec, pan, rate, total, num = struct.unpack_from("<HHIII", data, base)
        if codec != 1:
            raise BwavError(f"codec {codec}: only DSP-ADPCM (1) is supported")
        coefs = list(struct.unpack_from("<16h", data, base + 0x10))
        offset = struct.unpack_from("<I", data, base + 0x30)[0]
        flag, le, ls = struct.unpack_from("<III", data, base + 0x38)
        state = struct.unpack_from("<Hhh", data, base + 0x44)
        samples = num
        channels.append(Channel(pan, coefs, offset, state))
    return Info(channels, rate, samples, ls, le)


def read(path: Path) -> tuple[Info, bytes]:
    data = Path(path).read_bytes()
    return parse(data), data


def decode(data: bytes) -> tuple[int, np.ndarray]:
    """(rate, int16 array of shape (samples, channels)) of a BWAV file."""
    info = parse(data)
    frames = -(-info.samples // dspadpcm.FRAME) * dspadpcm.FRAME_BYTES
    cols = [dspadpcm.decode(data[c.offset:c.offset + frames], c.coefs, info.samples) for c in info.channels]
    return info.rate, np.stack(cols, 1)


def build(pcm: np.ndarray, rate: int = 48000, loop_start: int = 0, loop_end: int | None = None) -> bytes:
    """A BWAV file from int16 `pcm` of shape (samples, channels). `loop_end` None loops the whole stream; otherwise
    the stream plays up to `loop_end` and jumps back to `loop_start` (rounded down to a whole DSP frame)."""
    if pcm.ndim != 2 or not 1 <= pcm.shape[1] <= 8:
        raise BwavError("expected samples of shape (n, channels)")
    n, count = pcm.shape
    whole = loop_end is None
    loop_start = 0 if whole else loop_start - loop_start % dspadpcm.FRAME
    if not whole and not 0 <= loop_start < loop_end <= n:
        raise BwavError("loop points outside the stream")
    encoded = [dspadpcm.encode(np.ascontiguousarray(pcm[:, c]), loop_start) for c in range(count)]
    head = header_size(count)
    start = -(-head // ALIGN) * ALIGN
    body = bytearray()
    offsets = []
    for index, (_, frames, _) in enumerate(encoded):
        offsets.append(start + len(body))
        body += frames
        if index < count - 1:
            body += b"\0" * (-len(body) % ALIGN)
    out = bytearray(start)
    crc = zlib.crc32(bytes(body)) & 0xFFFFFFFF
    out[:16] = b"BWAV" + struct.pack("<HHIHH", 0xFEFF, 1, crc, 0, count)
    for c, (coefs, _, state) in enumerate(encoded):
        pan = 0 if count == 1 else min(c, 1)
        base = HEADER + RECORD * c
        struct.pack_into("<HHIII", out, base, 1, pan, rate, n, n)
        struct.pack_into("<16h", out, base + 0x10, *coefs)
        struct.pack_into("<IIIII", out, base + 0x30, offsets[c], offsets[c], 1,
                         WHOLE if whole else loop_end, loop_start)
        head_byte, h1, h2 = (0, 0, 0) if whole else state
        struct.pack_into("<Hhh", out, base + 0x44, head_byte, h1, h2)
    return bytes(out + body)
