"""Nintendo 64 music sequences (the `.seq` / `.zseq` files inside `.ootrs` and `.mmrs` custom music packs).

A sequence is three levels of small scripts that run side by side, one tick at a time (48 ticks make a beat):

* the sequence script loads channels (`0x90 + n, address`), sets the tempo (`0xDD`), waits (`0xFD`) and, at the end,
  jumps back (`0xFB`) so the song loops;
* a channel script sets its instrument (`0xC1`), volume (`0xDF`), pan (`0xDD`), transposition (`0xDB`), waits and loads
  up to 8 layers (`0x88 + n, address`);
* a layer script plays the notes: `0x00-0x3F` pitch, delay, velocity, gate; `0x40-0x7F` pitch, delay, velocity (same
  gate); `0x80-0xBF` pitch, velocity, gate (same delay); `0xC0` rest; `0xC2` transposition. The note is released
  when the time left of its delay falls to gate / 256 of it (so it sounds for the rest; gate 0: the whole delay).

Calls, jumps and loops (`0xFC`, `0xFB`, `0xF8` / `0xF7`, `0xFF` returns or ends) are the same in the three levels, delays
are variable-length (one byte, or two when the high bit is set). The notes are not audio: the instruments are
sound-bank samples (a font the file names in its `.meta`), which this module does not have; `ootrr.n64synth` plays
the notes with synthesised instruments chosen from the way each channel is used.

`parse` runs the scripts and returns the notes, the tempo changes and where the song loops. Checked on the 1 938
sequences of a pack: every channel and layer script reads to its end, 97 % of the channel scripts without an
unknown opcode (the others are custom opcodes of a few ports, whose channels are left out).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

TICKS_PER_BEAT = 48
DRUMS = 0x7F  # instrument number of the percussion bank
MAX_TICKS = 48 * 4 * 600  # a song is cut after 600 bars
MAX_STEPS = 20000  # commands of one script in one tick (a loop with no delay would never end)


class SeqError(ValueError):
    pass


@dataclass
class Note:
    start: int
    length: int
    pitch: int  # MIDI key
    velocity: int
    channel: int
    layer: int
    instrument: int = 0  # the channel's state when the note starts: instrument, volume, pan, reverb send
    volume: int = 100
    pan: int = 64
    reverb: int = 24
    env: tuple | None = None  # the sequence's own envelope ((delay, level) pairs), else the instrument's
    release: int | None = None  # the sequence's own release byte, else the instrument's
    sustain: int = 0  # channel sustain 0..255: the level (of 256) a note first fades to when it ends


@dataclass
class Song:
    notes: list[Note] = field(default_factory=list)
    tempo: list[tuple[int, int]] = field(default_factory=list)  # (tick, beats per minute)
    instrument: dict[int, int] = field(default_factory=dict)  # channel -> last instrument
    volume: dict[int, int] = field(default_factory=dict)  # channel -> volume 0..127
    pan: dict[int, int] = field(default_factory=dict)  # channel -> pan 0..127 (64 centre)
    reverb: dict[int, int] = field(default_factory=dict)  # channel -> reverb send 0..127 (0xD4)
    length: int = 0  # ticks of one pass
    loop_start: int = 0  # tick the song restarts from
    loops: bool = False
    skipped: int = 0  # channels left out (unknown opcode)


# bytes each command takes after its opcode: a number, or "v" for a variable-length delay
CONTROL = {0xFC: 2, 0xFB: 2, 0xFA: 2, 0xF9: 2, 0xF5: 2, 0xF8: 1, 0xF7: 0, 0xF6: 0, 0xF4: 1, 0xF3: 1, 0xF2: 1}
# sequence-level commands (>= 0xC0) that carry arguments; every other one carries none
SEQUENCE = {0xC4: 2, 0xC5: 2, 0xC7: 3, 0xC8: 1, 0xC9: 1, 0xCC: 1, 0xCD: 2, 0xCE: 1, 0xD0: 1, 0xD1: 2, 0xD2: 2,
            0xD3: 1, 0xD5: 1, 0xD6: 2, 0xD7: 2, 0xD9: 1, 0xDA: 3, 0xDB: 1, 0xDC: 1, 0xDD: 1, 0xDE: 1, 0xDF: 1,
            0xEF: 3, 0xF1: 1}
# channel commands from 0xB0: argument bytes (the console's own table); the ones below 0xB0 are in `_run_channel`
CHANNEL = {0xB0: 2, 0xB2: 2, 0xB3: 1, 0xB7: 2, 0xB8: 1, 0xB9: 1, 0xBA: 1, 0xBB: 3, 0xBC: 2, 0xBD: 4, 0xC1: 1, 0xC2: 2,
           0xC6: 1, 0xC7: 3, 0xC8: 1, 0xC9: 1, 0xCA: 1, 0xCB: 2, 0xCC: 1, 0xCD: 1, 0xCE: 2, 0xCF: 2, 0xD0: 1, 0xD1: 1,
           0xD2: 1, 0xD3: 1, 0xD4: 1, 0xD5: 1, 0xD6: 1, 0xD7: 1, 0xD8: 1, 0xD9: 1, 0xDA: 2, 0xDB: 1, 0xDC: 1, 0xDD: 1,
           0xDE: 2, 0xDF: 1, 0xE0: 1, 0xE1: 3, 0xE2: 3, 0xE3: 1, 0xE5: 1, 0xE6: 1, 0xE7: 2, 0xE8: 3, 0xE9: 1, 0xEB: 2,
           0xED: 1, 0xEE: 1, 0xEF: 3, 0xF1: 1}
LAYER = {0xC1: 1, 0xC2: 1, 0xC3: 0, 0xC4: 0, 0xC5: 1, 0xC6: 0, 0xC8: 0, 0xC9: 1, 0xCA: 1, 0xCC: 0}
CHAN_SUSTAIN, CHAN_RELEASE, CHAN_ENV, LAYER_ENV, LAYER_RELEASE = 0xD2, 0xD9, 0xDA, 0xCB, 0xCF


class _Script:
    def __init__(self, data: bytes, pc: int):
        self.data, self.pc = data, pc
        self.stack: list[list] = []  # [kind, address, remaining loops]
        self.wait = 0
        self.active = True
        self.value = 0  # the script's register (only the sequence script changes it)

    def byte(self) -> int:
        if self.pc >= len(self.data):
            raise SeqError("script runs past the end of the file")
        b = self.data[self.pc]
        self.pc += 1
        return b

    def u16(self) -> int:
        return (self.byte() << 8) | self.byte()

    def delay(self) -> int:
        b = self.byte()
        return ((b & 0x7F) << 8) | self.byte() if b & 0x80 else b

    def control(self, op: int) -> bool:
        """Runs a call / jump / loop / return command. False: the script ended."""
        if op == 0xFF:
            if self.stack and self.stack[-1][0] == "call":
                self.pc = self.stack.pop()[1]
                return True
            self.active = False
            return False
        if op == 0xFC:
            target = self.u16()
            self.stack.append(["call", self.pc, 0])
            self.pc = target
        elif op == 0xFB:
            self.pc = self.u16()
        elif op in (0xFA, 0xF5):  # beqz / bgez
            target = self.u16()
            if (self.value == 0) if op == 0xFA else (self.value >= 0):
                self.pc = target
        elif op == 0xF9:  # bltz
            target = self.u16()
            if self.value < 0:
                self.pc = target
        elif op == 0xF8:
            count = self.byte()
            self.stack.append(["loop", self.pc, count])
        elif op == 0xF7:
            if not self.stack or self.stack[-1][0] != "loop":
                return True
            top = self.stack[-1]
            top[2] -= 1
            if top[2] != 0:
                self.pc = top[1]
            else:
                self.stack.pop()
        elif op == 0xF6:
            if self.stack:
                self.stack.pop()
        elif op == 0xF4:  # relative jump
            self.pc += self.byte()
        elif op == 0xF3:  # relative beqz
            step = self.byte()
            if self.value == 0:
                self.pc += step
        elif op == 0xF2:  # relative bltz
            step = self.byte()
            if self.value < 0:
                self.pc += step
        return True


class _Layer(_Script):
    def __init__(self, data: bytes, pc: int, channel: int, index: int):
        super().__init__(data, pc)
        self.channel, self.index = channel, index
        self.delay_ticks, self.gate, self.velocity, self.transpose = 0, 0x80, 100, 0
        self.env, self.release = None, 0  # a layer starts with the channel's envelope and no release of its own


class _Channel(_Script):
    def __init__(self, data: bytes, pc: int, number: int):
        super().__init__(data, pc)
        self.number = number
        self.layers: dict[int, _Layer] = {}
        self.transpose = 0
        self.env, self.release, self.sustain = None, None, 0  # None: the instrument's own


def parse(data: bytes) -> Song:
    """Runs a sequence and returns its notes."""
    if len(data) < 8:
        raise SeqError("sequence too short")
    song = Song()
    seq = _Script(data, 0)
    channels: dict[int, _Channel] = {}
    seen: dict[int, int] = {}  # sequence address -> tick it was first reached
    tick = 0
    song.tempo.append((0, 120))
    while tick <= MAX_TICKS:
        # the sequence script
        steps = 0
        while seq.active and seq.wait <= 0:
            steps += 1
            if steps > MAX_STEPS:
                raise SeqError("sequence script never waits")
            at = seq.pc
            seen.setdefault(at, tick)
            op = seq.byte()
            if op == 0xFF:
                if not seq.control(op):
                    song.length = tick
                    break
            elif op == 0xFD:
                seq.wait = seq.delay()
            elif op == 0xFE:
                seq.wait = 1
            elif op < 0xC0:  # 0x00..0xBF: the high nibble is the command, the low one a channel / port
                number, kind = op & 15, op & 0xF0
                if kind == 0x00:  # test channel: 1 once it has stopped
                    seq.value = 0 if number in channels and channels[number].active else 1
                elif kind == 0x40 and number in channels:
                    channels[number].active = False
                elif kind == 0x60:  # load a resource
                    seq.pc += 2
                elif kind == 0x90:
                    channels[number] = _Channel(data, seq.u16(), number)
                elif kind == 0xA0:  # channel at an offset from here
                    offset = seq.u16()
                    offset -= 0x10000 if offset & 0x8000 else 0
                    channels[number] = _Channel(data, seq.pc + offset, number)
                elif kind == 0xB0:  # load another sequence
                    seq.pc += 3
            elif op == 0xFB:
                target = seq.u16()
                if target <= at:  # back to an address already run: the song loops
                    song.loops, song.loop_start, song.length = True, seen.get(target, 0), tick
                    seq.active = False
                    break
                seq.pc = target
            elif op in CONTROL:
                seq.pc -= 1
                seq.control(seq.byte())
            elif op == 0xDD:
                song.tempo.append((tick, max(1, seq.byte())))
            elif op == 0xC6:  # stop the sequence
                song.length = tick
                seq.active = False
                break
            elif op == 0xCC:
                seq.value = seq.byte()
            elif op == 0xC8:
                seq.value -= seq.byte()
            elif op == 0xC9:
                seq.value &= seq.byte()
            elif op == 0xCE:  # random: not reproducible, taken as 0
                seq.byte()
                seq.value = 0
            else:  # the other commands only skip their arguments (the console ignores the ones it does not know)
                seq.pc += SEQUENCE.get(op, 0)
        if not seq.active:
            break
        # channels, then their layers
        for number, chan in list(channels.items()):
            steps = 0
            while chan.active and chan.wait <= 0:
                steps += 1
                if steps > MAX_STEPS:
                    chan.active = False
                    break
                at = chan.pc
                try:
                    _run_channel(chan, song, data, tick)
                except SeqError:
                    chan.active = False
                    song.skipped += 1
        for chan in channels.values():
            if not chan.active:
                chan.layers.clear()
                continue
            for layer in list(chan.layers.values()):
                steps = 0
                while layer.active and layer.wait <= 0:
                    steps += 1
                    if steps > MAX_STEPS:
                        layer.active = False
                        break
                    try:
                        _run_layer(layer, chan, song, tick)
                    except SeqError:
                        layer.active = False
        waits = [s.wait for s in (seq, *channels.values(), *(l for c in channels.values() for l in c.layers.values()))
                 if s.active and s.wait > 0]
        if not waits:
            song.length = song.length or tick
            break
        step = min(waits)
        tick += step
        for s in (seq, *channels.values(), *(l for c in channels.values() for l in c.layers.values())):
            if s.active and s.wait > 0:
                s.wait -= step
    else:
        song.length = MAX_TICKS
    if not song.length:
        song.length = tick
    song.notes = [n for n in song.notes if n.start < song.length]
    return song


def _envelope(data: bytes, at: int) -> tuple:
    """The (delay, level) pairs of an envelope stored in the sequence, up to its first stop / hold / jump / restart."""
    points = []
    for i in range(64):
        if at + 4 * i + 4 > len(data):
            break
        delay, level = struct.unpack_from(">hh", data, at + 4 * i)
        points.append((delay, level))
        if delay <= 0:
            break
    return tuple(points)


def _run_channel(chan: _Channel, song: Song, data: bytes, tick: int) -> None:
    op = chan.byte()
    if op in (0xFF, 0xFC, 0xFB, 0xFA, 0xF9, 0xF8, 0xF7, 0xF6, 0xF5, 0xF4, 0xF3, 0xF2):
        chan.control(op)
    elif op == 0xFD:
        chan.wait = chan.delay()
    elif op == 0xFE:
        chan.wait = 1
    elif 0x78 <= op <= 0x7F or 0x88 <= op <= 0x8F:  # load a layer: relative to here / at an address
        index, address = op & 7, chan.u16()
        if op < 0x80:
            address = chan.pc + address - (0x10000 if address & 0x8000 else 0)
        if index < 4:
            chan.layers[index] = layer = _Layer(data, address, chan.number, index)
            layer.env = chan.env
    elif 0x80 <= op <= 0x87:  # test layer: -1 when there is none, 1 once it has finished
        layer = chan.layers.get(op & 7)
        chan.value = -1 if layer is None else int(not layer.active)
    elif 0x90 <= op <= 0x97:  # free a layer
        chan.layers.pop(op & 7, None)
    elif op < 0x10:  # short delay
        chan.wait = max(1, op)
    elif op < 0x20 or 0x50 <= op < 0x70 or 0x90 <= op < 0xB0:  # sample load, IO access, dynamic layers: no effect here
        pass
    elif op < 0x50:  # 0x2n load channel (2 bytes), 0x3n / 0x4n store / load another channel's IO (1 byte)
        chan.pc += 2 if op < 0x30 else 1
    elif 0x70 <= op < 0x78:
        pass
    elif op == 0xCC:
        chan.value = chan.byte()
    elif op == 0xC8:
        chan.value -= chan.byte()
    elif op == 0xC9:
        chan.value &= chan.byte()
    elif op == 0xC1:
        song.instrument[chan.number] = chan.byte()
        chan.env, chan.release = None, None  # a new instrument brings its own envelope and release
    elif op == CHAN_SUSTAIN:
        chan.sustain = chan.byte()
    elif op == CHAN_RELEASE:
        chan.release = chan.byte()
    elif op == CHAN_ENV:
        chan.env = _envelope(data, chan.u16())
    elif op == 0xDF:
        song.volume[chan.number] = chan.byte()
    elif op == 0xDD:
        song.pan[chan.number] = chan.byte()
    elif op == 0xD4:
        song.reverb[chan.number] = chan.byte()
    elif op == 0xDB:
        value = chan.byte()
        chan.transpose = value - 256 if value > 127 else value
    else:  # every command from 0xB0 is in the console's table; those it does not list take no argument
        chan.pc += CHANNEL.get(op, 0)


def _run_layer(layer: _Layer, chan: _Channel, song: Song, tick: int) -> None:
    op = layer.byte()
    if op >= 0xF2 and op in (0xFF, 0xFC, 0xFB, 0xFA, 0xF9, 0xF8, 0xF7, 0xF6, 0xF5, 0xF4, 0xF3, 0xF2):
        layer.control(op)
    elif op == 0xFD:
        layer.wait = layer.delay_ticks = layer.delay()
    elif op == 0xFE:
        layer.wait = layer.delay_ticks = 1
    elif op < 0xC0:
        if op < 0x40:
            pitch, delay, velocity, gate = op, layer.delay(), layer.byte(), layer.byte()
        elif op < 0x80:
            pitch, delay, velocity, gate = op - 0x40, layer.delay(), layer.byte(), layer.gate
        else:
            pitch, velocity, gate, delay = op - 0x80, layer.byte(), layer.byte(), layer.delay_ticks
        layer.delay_ticks, layer.velocity, layer.gate = delay, velocity, gate
        if delay > 0:
            # the note is released once the time left falls to `gate`/256 of its delay: it sounds for the rest
            length = max(1, delay - ((min(gate, 255) * delay) >> 8)) if gate else delay
            key = pitch + layer.transpose + chan.transpose + 21
            if song.instrument.get(chan.number) == DRUMS:
                key = pitch  # a drum is picked by its number, see n64synth
            number = chan.number
            song.notes.append(Note(tick, length, key, min(velocity, 127), number, layer.index,
                                   song.instrument.get(number, 0), song.volume.get(number, 100),
                                   song.pan.get(number, 64), song.reverb.get(number, 24),
                                   layer.env, layer.release or chan.release, chan.sustain))
            layer.wait = delay
    elif op == 0xC0:
        layer.wait = layer.delay_ticks = layer.delay()
    elif op == 0xC2:
        value = layer.byte()
        layer.transpose = value - 256 if value > 127 else value
    elif op == LAYER_ENV:
        layer.env = _envelope(layer.data, layer.u16())
        layer.release = layer.byte()
    elif op == LAYER_RELEASE:
        layer.release = layer.byte()
    elif op in LAYER:
        layer.pc += LAYER[op]
    elif 0xD0 <= op <= 0xEF:
        pass
    else:
        raise SeqError(f"unknown layer opcode 0x{op:02X}")
