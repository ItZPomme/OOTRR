"""Nintendo DSP-ADPCM (the codec of the BWAV streams): 14 samples in 8 bytes.

A frame is one header byte (high nibble: index of the coefficient pair, low nibble: scale exponent) and 7 bytes of
signed 4-bit residuals. The decoder predicts `(c1 * h1 + c2 * h2)` from the two previous output samples and adds the
residual:

    out = ((nibble << scale) << 11) + 1024 + c1 * h1 + c2 * h2) >> 11      (clamped to 16 bits)

`encode` finds 8 coefficient pairs for the whole stream (a 2-tap predictor per frame, then k-means over those), picks
the best pair of every frame and quantises the residuals while following the decoder's own history, so the error does
not drift. `decode` is the reverse (used by the tests and by the preview of a converted file).
"""

from __future__ import annotations

import numpy as np

FRAME = 14  # samples per frame
FRAME_BYTES = 8
PAIRS = 8  # coefficient pairs of a stream


def _clamp(v: int) -> int:
    return 32767 if v > 32767 else -32768 if v < -32768 else v


def coefficients(pcm: np.ndarray) -> list[int]:
    """The 16 coefficients (8 pairs of s16, scaled by 2048) that predict `pcm` (mono, int16) best."""
    x = pcm.astype(np.float64)
    frames = len(x) // FRAME
    if frames < 2:
        return [0] * (2 * PAIRS)
    # samples n of every frame with their two predecessors (the first two samples of the stream have none: zero)
    pad = np.concatenate(([0.0, 0.0], x[:frames * FRAME]))
    cur = pad[2:].reshape(frames, FRAME)
    p1 = pad[1:-1].reshape(frames, FRAME)
    p2 = pad[:-2].reshape(frames, FRAME)
    r11, r22, r12 = (p1 * p1).sum(1), (p2 * p2).sum(1), (p1 * p2).sum(1)
    b1, b2 = (cur * p1).sum(1), (cur * p2).sum(1)
    reg = 1e-3 * (r11 + r22) + 1.0
    det = (r11 + reg) * (r22 + reg) - r12 * r12
    a1 = (b1 * (r22 + reg) - b2 * r12) / det
    a2 = (b2 * (r11 + reg) - b1 * r12) / det
    # keep the predictors the format can hold and the decoder stable
    a1, a2 = np.clip(a1, -1.99, 1.99), np.clip(a2, -0.99, 0.99)
    pts = np.stack([a1, a2], 1)
    weight = np.sqrt(r11 + r22 + 1.0)
    # k-means on the (a1, a2) pairs, weighted by the frame's energy; the first centre is always "no prediction"
    order = np.argsort(a1)
    centres = pts[order[np.linspace(0, frames - 1, PAIRS).astype(int)]].copy()
    centres[0] = (0.0, 0.0)
    for _ in range(12):
        near = ((pts[:, None, :] - centres[None, :, :]) ** 2).sum(2).argmin(1)
        for k in range(1, PAIRS):
            mine = near == k
            if mine.any():
                centres[k] = (pts[mine] * weight[mine, None]).sum(0) / weight[mine].sum()
    out: list[int] = []
    for c1, c2 in centres:
        out += [int(np.clip(round(c1 * 2048), -32768, 32767)), int(np.clip(round(c2 * 2048), -32768, 32767))]
    return out


def best_pairs(pcm: np.ndarray, coefs: list[int]) -> list[int]:
    """For every frame the index of the pair that predicts it best (from the original samples)."""
    x = pcm.astype(np.float64)
    frames = -(-len(x) // FRAME)
    padded = np.zeros(frames * FRAME + 2)
    padded[2:2 + len(x)] = x
    cur = padded[2:].reshape(frames, FRAME)
    p1 = padded[1:-1].reshape(frames, FRAME)
    p2 = padded[:-2].reshape(frames, FRAME)
    cost = np.empty((frames, PAIRS))
    for k in range(PAIRS):
        e = cur - (coefs[2 * k] * p1 + coefs[2 * k + 1] * p2) / 2048.0
        cost[:, k] = np.abs(e).max(1)
    return cost.argmin(1).tolist()


def encode(pcm: np.ndarray, loop_start: int = 0) -> tuple[list[int], bytes, tuple[int, int, int]]:
    """Encodes mono int16 `pcm`. Returns (the 16 coefficients, the frames, (header byte, h1, h2) the decoder has at
    `loop_start` - a multiple of 14 - to restart from there)."""
    n = len(pcm)
    coefs = coefficients(pcm)
    pairs = best_pairs(pcm, coefs)
    samples = pcm.astype(np.int64).tolist()
    samples += [0] * (-n % FRAME)
    out = bytearray()
    h1 = h2 = 0
    loop_state = (0, 0, 0)
    for f, k in enumerate(pairs):
        if f * FRAME == loop_start and loop_start:
            loop_state = (0, h1, h2)  # the header byte is filled in below
        c1, c2 = coefs[2 * k], coefs[2 * k + 1]
        x = samples[f * FRAME:(f + 1) * FRAME]
        # first guess of the scale from the residual of the original samples
        top = 0
        a, b = h1, h2
        for v in x:
            r = abs(v * 2048 - (c1 * a + c2 * b) + 0) >> 11
            top = r if r > top else top
            a, b = v, a
        scale = 0
        while scale < 12 and top > 7 * (1 << scale):
            scale += 1
        while True:
            step = (1 << scale) << 11
            half = step >> 1
            a, b = h1, h2
            nibbles = []
            fits = True
            for v in x:
                pred = c1 * a + c2 * b
                q = (v * 2048 - pred + half) // step  # rounded to the nearest
                if q > 7 or q < -8:
                    fits = False
                    q = 7 if q > 7 else -8
                nibbles.append(q & 15)
                out_v = _clamp((q * step + 1024 + pred) >> 11)
                a, b = out_v, a
            if fits or scale >= 12:
                break
            scale += 1
        out.append((k << 4) | scale)
        for i in range(0, FRAME, 2):
            out.append((nibbles[i] << 4) | nibbles[i + 1])
        if loop_start and f * FRAME == loop_start:
            loop_state = ((k << 4) | scale, loop_state[1], loop_state[2])
        h1, h2 = a, b
    return coefs, bytes(out), loop_state


def decode(data: bytes, coefs: list[int], count: int) -> np.ndarray:
    """The first `count` samples of DSP-ADPCM `data` (int16)."""
    out = []
    h1 = h2 = 0
    for pos in range(0, len(data) - FRAME_BYTES + 1, FRAME_BYTES):
        head = data[pos]
        c1, c2 = coefs[2 * (head >> 4)], coefs[2 * (head >> 4) + 1]
        step = (1 << (head & 15)) << 11
        for i in range(FRAME):
            byte = data[pos + 1 + i // 2]
            q = (byte >> 4) if i % 2 == 0 else byte & 15
            if q > 7:
                q -= 16
            v = _clamp((q * step + 1024 + c1 * h1 + c2 * h2) >> 11)
            out.append(v)
            h1, h2 = v, h1
        if len(out) >= count:
            break
    return np.array(out[:count], dtype=np.int16)
