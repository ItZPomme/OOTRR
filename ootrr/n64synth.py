"""Plays the notes of a Nintendo 64 sequence (`ootrr.n64seq`) with a small built-in synthesiser, to make audio the game's
streams can hold.

The sequence only holds notes: the instruments are samples of a sound bank that is not here. Each channel therefore gets
a synthesised voice chosen from how it is used (drums for the percussion bank, bass for low notes, pads for long notes,
a lead for high ones, keys for the rest) and every voice is plain additive synthesis with an envelope, panned and mixed
with a little reverb. The tunes, rhythms and structure are the song's own; the sound is not the console's.
"""

from __future__ import annotations

import numpy as np

from . import n64rom, n64seq

RATE = 48000
SOURCE_RATE = 32000  # the N64 audio output rate: a tuning of 1.0 plays a sample at this rate on key 39
FRAME = 1 / 30  # seconds of one audio frame of the game (fitted on a Ship of Harkinian recording; two video frames)
REVERB = 0.1  # how much of the reverb send is mixed back in
RELEASE_SCALE = 1.0  # multiplies the decay times read from the game's own rule (1.0: as the game does)
TAIL = 2.0  # seconds of reverb and release rendered after the end of the song
TARGET_RMS = 0.11
_NOISE = np.random.default_rng(7).uniform(-1, 1, RATE * 3)


def seconds(song: n64seq.Song):
    """A function ticks -> seconds following the song's tempo changes."""
    events = sorted(song.tempo, key=lambda e: e[0])  # stable: of two changes at one tick the later wins
    ticks, secs = [0], [0.0]
    bpm = events[0][1] if events and events[0][0] == 0 else 120
    for tick, new in events:
        if tick > ticks[-1]:
            secs.append(secs[-1] + (tick - ticks[-1]) * 60.0 / (bpm * n64seq.TICKS_PER_BEAT))
            ticks.append(tick)
        bpm = new
    last_bpm = bpm

    def convert(t):
        t = np.asarray(t, dtype=np.float64)
        inside = np.interp(t, ticks, secs)
        beyond = secs[-1] + (t - ticks[-1]) * 60.0 / (last_bpm * n64seq.TICKS_PER_BEAT)
        return np.where(t > ticks[-1], beyond, inside)

    return convert


def _kinds(song: n64seq.Song) -> dict[int, str]:
    """The voice of every channel."""
    kinds = {}
    by_channel: dict[int, list[n64seq.Note]] = {}
    for note in song.notes:
        by_channel.setdefault(note.channel, []).append(note)
    for channel, notes in by_channel.items():
        if sum(n.instrument == n64seq.DRUMS for n in notes) * 2 > len(notes):
            kinds[channel] = "drums"
            continue
        key = np.mean([n.pitch for n in notes])
        long = np.mean([n.length for n in notes]) / n64seq.TICKS_PER_BEAT
        if key < 50:
            kinds[channel] = "bass"
        elif long > 1.6 and key < 80:
            kinds[channel] = "pad"
        elif key >= 68:
            kinds[channel] = "lead"
        else:
            kinds[channel] = "keys"
    return kinds


def _harmonics(f: float, t: np.ndarray, weights: list[float], detune: float = 0.0) -> np.ndarray:
    out = np.zeros_like(t)
    for k, w in enumerate(weights, 1):
        if f * k >= RATE / 2 * 0.9:
            break
        out += w * np.sin(2 * np.pi * f * (1 + detune) * k * t)
    return out


def _voice(kind: str, key: float, length: float) -> np.ndarray:
    f = 440.0 * 2 ** ((key - 69) / 12)
    release = {"bass": 0.08, "pad": 0.45, "lead": 0.12, "keys": 0.3}[kind]
    n = max(16, int((length + release) * RATE))
    t = np.arange(n) / RATE
    if kind == "lead":
        vib = 1 + 0.003 * np.sin(2 * np.pi * 5.5 * t) * np.clip((t - 0.15) * 4, 0, 1)
        wave = _harmonics(f, t * vib, [1.0, 0.5, 0.3, 0.18, 0.1, 0.05])
        env = np.interp(t, [0, 0.015, 0.1, length, length + release], [0, 1, 0.8, 0.75, 0])
    elif kind == "bass":
        wave = _harmonics(f, t, [1.0, 0.55, 0.3, 0.15, 0.07])
        env = np.interp(t, [0, 0.006, 0.3, length, length + release], [0, 1, 0.65, 0.6, 0]) * np.exp(-t * 0.5)
    elif kind == "pad":
        wave = (_harmonics(f, t, [1.0, 0.4, 0.2], -0.004) + _harmonics(f, t, [1.0, 0.4, 0.2], 0.004)
                + _harmonics(f, t, [0.6, 0.3], 0)) * 0.4
        env = np.interp(t, [0, 0.18, length, length + release], [0, 1, 0.9, 0])
    else:  # keys: a plucked / struck sound that fades while held
        wave = _harmonics(f, t, [1.0, 0.45, 0.3, 0.15, 0.08])
        env = np.interp(t, [0, 0.004, length, length + release], [0, 1, 1, 0]) * (0.25 + 0.75 * np.exp(-t * 2.6))
    return (wave * env).astype(np.float32)


def _noise(n: int, offset: int) -> np.ndarray:
    start = offset % (len(_NOISE) - n - 1) if n < len(_NOISE) - 2 else 0
    return _NOISE[start:start + n]


def _drum(role: int, length: float, seed: int) -> np.ndarray:
    n = int(0.6 * RATE)
    t = np.arange(n) / RATE
    noise = _noise(n, seed * 9973)
    high = np.diff(noise, prepend=0.0)
    if role == 0:  # kick
        sweep = 45 + 85 * np.exp(-t * 28)
        return (np.sin(2 * np.pi * np.cumsum(sweep) / RATE) * np.exp(-t * 11) * 1.2).astype(np.float32)
    if role == 1:  # snare
        return (noise * np.exp(-t * 22) * 0.55 + np.sin(2 * np.pi * 190 * t) * np.exp(-t * 28) * 0.5).astype(np.float32)
    if role == 2:  # closed hat
        return (high * np.exp(-t * 65) * 0.45).astype(np.float32)
    if role == 3:  # open hat
        return (high * np.exp(-t * 14) * 0.4).astype(np.float32)
    if role == 5:  # crash
        return (high * np.exp(-t * 4.5) * 0.5).astype(np.float32)
    if role == 7:  # clap
        burst = np.exp(-t * 60) + 0.7 * np.exp(-np.clip(t - 0.012, 0, None) * 60) * (t > 0.012)
        return (noise * burst * 0.5).astype(np.float32)
    base = 170 if role == 4 else 120  # toms
    sweep = base * (1 + 0.8 * np.exp(-t * 20))
    return (np.sin(2 * np.pi * np.cumsum(sweep) / RATE) * np.exp(-t * 9) * 0.8).astype(np.float32)


def _release_seconds(rate: int) -> float:
    """Seconds a note takes to fade out after its end, from its release byte (the game's decay table, in audio frames (`FRAME`):
    128..250 -> 251 - rate, 16..127 -> 4 * (143 - rate), 1..15 -> 60 * (23 - rate), 251..255 -> 0.75 .. 0.25)."""
    rate = min(max(int(rate), 0), 255)
    if rate == 0:
        return 0.001  # no decay: the note stops at once
    frames = {255: 0.25, 254: 0.33, 253: 0.5, 252: 0.66, 251: 0.75}.get(rate)
    if frames is None:
        frames = 251 - rate if rate >= 128 else 4 * (143 - rate) if rate >= 16 else 60 * (23 - rate)
    return frames * FRAME * RELEASE_SCALE


def _envelope(env: n64rom.Envelope, t: np.ndarray, length: float, release: float, sustain: int = 0) -> np.ndarray:
    times, levels = [0.0], [0.0]
    now, index, jumps = 0.0, 0, 0
    points = env.points
    while index < len(points) and now <= length + 1.0:
        delay, level = points[index]
        if delay > 0:
            now += delay * FRAME / 4  # an envelope delay unit is a quarter of an audio frame
            times.append(now)
            levels.append((level / 32767.0) ** 2)  # the game squares the envelope levels
            index += 1
        elif delay == 0:  # the note ends
            times.append(now + 1e-3)
            levels.append(0.0)
            break
        elif delay == -1:  # hold until the note is released
            break
        else:  # -2 jump to a pair, -3 restart
            jumps += 1
            if jumps > 64:
                break
            index = level if delay == -2 and 0 <= level < len(points) else 0
    out = np.interp(t, times, levels)
    held = float(np.interp(length, times, levels))
    after = t > length
    # the game lowers the level by a fixed step per update: a straight line from where the note ended, so it takes
    # `release` seconds only from full level
    since = t - length
    if sustain <= 0:
        fade = np.clip(held - since / max(release, 1e-3), 0.0, None)
    else:
        # with a channel sustain the note first fades to that share of its level, holds for 128 updates (about 0.7 s),
        # then drops out within one audio frame
        floor = held * min(sustain, 255) / 256.0
        reach = (held - floor) * release  # seconds to get down to the floor
        fade = np.where(since < reach, held - since / max(release, 1e-3),
                        np.where(since < reach + FRAME * 128 / 9, floor, np.clip(floor * (1 - (since - reach - FRAME * 128 / 9) / 0.05), 0.0, None)))
    return np.where(after, fade, out)


def _sample_voice(tuned: n64rom.Tuned, key: float | None, length: float, env: n64rom.Envelope,
                  release_rate: int, sustain: int = 0) -> np.ndarray:
    """A bank sample played at `key` (an N64 key index; None: a drum, played at its tuning) with its envelope."""
    release = _release_seconds(release_rate)
    ratio = tuned.tuning * (2 ** ((key - 39) / 12) if key is not None else 1.0) * SOURCE_RATE / RATE
    n = max(16, int((length + release + (FRAME * 128 / 9 + 0.1 if sustain else 0.0)) * RATE))
    pos = np.arange(n) * ratio
    sample = tuned.sample
    pcm = sample.pcm
    last = len(pcm) - 1
    if sample.loop_count and sample.loop_end > sample.loop_start + 1:
        size = sample.loop_end - sample.loop_start
        pos = np.where(pos >= sample.loop_end, sample.loop_start + (pos - sample.loop_start) % size, pos)
    else:
        n = int(min(n, np.searchsorted(pos, last)))
        pos = pos[:n]
        if n < 16:
            return np.zeros(16, dtype=np.float32)
    i1 = np.minimum(pos.astype(np.int64), last)
    f = pos - i1
    im, i2, i3 = np.maximum(i1 - 1, 0), np.minimum(i1 + 1, last), np.minimum(i1 + 2, last)
    p0, p1, p2, p3 = (pcm[i].astype(np.float64) for i in (im, i1, i2, i3))
    # cubic (Catmull-Rom) interpolation: smoother than linear when a low-rate sample is played faster
    wave = 0.5 * (2 * p1 + (p2 - p0) * f + (2 * p0 - 5 * p1 + 4 * p2 - p3) * f * f
                  + (3 * (p1 - p2) + p3 - p0) * f ** 3) / 32768.0
    t = np.arange(len(wave)) / RATE
    return (wave * _envelope(env, t, length, release, sustain)).astype(np.float32)


def _bank_voice(font: n64rom.Font, instrument: int, pitch: int, length: float, note: n64seq.Note | None = None):
    """(voice, pan or None) of a note played by the ROM's instrument, or None if the font has no such sound."""
    if instrument == n64seq.DRUMS:
        drum = font.drums[pitch] if 0 <= pitch < len(font.drums) else None
        if drum is None or drum.tuned is None:
            return None
        return _sample_voice(drum.tuned, None, length, drum.envelope, drum.release,
                             note.sustain if note is not None else 0), drum.pan / 127.0
    if not 0 <= instrument < len(font.instruments) or font.instruments[instrument] is None:
        return None
    inst = font.instruments[instrument]
    key = pitch - 21
    tuned = inst.pick(key)
    if tuned is None:
        return None
    env = n64rom.Envelope(list(note.env)) if note is not None and note.env else inst.envelope
    release = note.release if note is not None and note.release else inst.release
    return _sample_voice(tuned, key, length, env, release, note.sustain if note is not None else 0), None


def _comb(x: np.ndarray, delay: int, gain: float) -> np.ndarray:
    y = x.copy()
    for k in range(delay, len(x), delay):
        y[k:k + delay] += gain * y[k - delay:k][:len(y[k:k + delay])]
    return y


def render(song: n64seq.Song, max_seconds: float = 420.0,
           font: n64rom.Font | None = None) -> tuple[np.ndarray, int, int | None]:
    """(float stereo samples in -1..1, shape (n, 2); loop start sample; loop end sample or None if the song does not
    loop). The tail of the last notes is folded back onto the loop start so the loop has no gap."""
    to_sec = seconds(song)
    end = float(to_sec(song.length))
    length = min(end, max_seconds)
    n_loop = int(length * RATE)
    n = n_loop + int(TAIL * RATE)
    mix = np.zeros((n, 2), dtype=np.float32)
    send = np.zeros((n, 2), dtype=np.float32)  # what the channels feed the reverb
    kinds = _kinds(song)
    drum_roles: dict[int, dict[int, int]] = {}
    for note in song.notes:
        if note.instrument == n64seq.DRUMS:
            pitches = drum_roles.setdefault(note.channel, {})
            pitches.setdefault(note.pitch, 0)
    for channel, pitches in drum_roles.items():
        for rank, pitch in enumerate(sorted(pitches)):
            pitches[pitch] = rank % 8
    starts = to_sec([n_.start for n_ in song.notes]) if song.notes else np.zeros(0)
    stops = to_sec([n_.start + n_.length for n_ in song.notes]) if song.notes else np.zeros(0)
    for i, note in enumerate(song.notes):
        if starts[i] >= length:
            continue
        kind = kinds[note.channel]
        duration = max(0.03, float(stops[i] - starts[i]))
        pan = note.pan / 127.0
        made = _bank_voice(font, note.instrument, note.pitch, duration, note) if font else None
        if made is not None:
            voice, drum_pan = made
            pan = drum_pan if drum_pan is not None else pan
        elif note.instrument == n64seq.DRUMS:
            voice = _drum(drum_roles[note.channel][note.pitch], duration, i)
        else:
            voice = _voice("keys" if kind == "drums" else kind, note.pitch, duration)
        volume = note.volume / 127.0
        amp = 0.16 * volume * (note.velocity / 127.0) ** 2  # the game squares the velocity
        left, right = np.cos(pan * np.pi / 2), np.sin(pan * np.pi / 2)
        at = int(starts[i] * RATE)
        seg = voice[:max(0, n - at)]
        mix[at:at + len(seg), 0] += seg * (amp * left)
        mix[at:at + len(seg), 1] += seg * (amp * right)
        level = note.reverb / 127.0 * 1.6
        send[at:at + len(seg), 0] += seg * (amp * left * level)
        send[at:at + len(seg), 1] += seg * (amp * right * level)
    # the echo of the room: the channels' reverb sends through a few delay lines
    wet = np.zeros_like(mix)
    for delay, gain in ((1427, 0.84), (1781, 0.83), (2377, 0.82), (3167, 0.81), (4297, 0.8)):
        wet[:, 0] += _comb(send[:, 0], delay, gain)
        wet[:, 1] += _comb(send[:, 1], delay + 61, gain)
    mix += REVERB * wet
    loop_start = int(float(to_sec(song.loop_start)) * RATE) if song.loops else 0
    loop_start = min(loop_start, max(0, n_loop - 1))
    if song.loops:
        tail = mix[n_loop:n_loop + int(TAIL * RATE)]
        k = min(len(tail), n_loop - loop_start)
        mix[loop_start:loop_start + k] += tail[:k]
        out = mix[:n_loop]
        end_sample = n_loop
    else:
        fade = int(0.5 * RATE)
        out = mix[:n_loop + int(1.0 * RATE)].copy()
        out[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None]
        end_sample = None
    peak = float(np.abs(out).max()) or 1.0
    rms = float(np.sqrt((out.astype(np.float64) ** 2).mean())) or 1.0
    gain = min(TARGET_RMS / rms, 0.97 / peak * 1.6)
    out = np.tanh(out * gain * 1.0)
    return out.astype(np.float32), loop_start, end_sample
