"""Reading audio files for the music tools: WAV directly, anything else (MP3, OGG, FLAC...) through PyAV (ffmpeg's
libraries, installed with the app) or, failing that, an `ffmpeg` program if there is one. Everything comes out as int16 stereo at 48 kHz, the format of the game's streams."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np

RATE = 48000
EXTENSIONS = (".wav", ".wave", ".mp3", ".ogg", ".flac", ".m4a", ".opus")  # what `load` reads


class AudioError(ValueError):
    pass


def _wav(path: Path) -> tuple[int, np.ndarray]:
    try:
        import wave  # not shipped by Archipelago's frozen Python, where this module is still imported
    except ImportError:
        return _ffmpeg(path)
    try:
        with wave.open(str(path), "rb") as w:
            channels, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            raw = w.readframes(frames)
    except (wave.Error, EOFError) as exc:
        raise AudioError(f"{path.name}: {exc} (compressed or float WAV: convert it with ffmpeg)") from exc
    if width == 1:
        data = (np.frombuffer(raw, np.uint8).astype(np.int32) - 128) << 8
    elif width == 2:
        data = np.frombuffer(raw, "<i2").astype(np.int32)
    elif width == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
        data = ((b[:, 2] << 24 | b[:, 1] << 16 | b[:, 0] << 8) >> 16)
    elif width == 4:
        data = np.frombuffer(raw, "<i4").astype(np.int64) >> 16
    else:
        raise AudioError(f"{path.name}: {8 * width}-bit samples are not supported")
    return rate, data.reshape(-1, channels).astype(np.float64)


def _av(path: Path) -> tuple[int, np.ndarray] | None:
    """MP3 / OGG / FLAC / M4A / Opus through PyAV, resampled to 48 kHz stereo; None if PyAV is not installed."""
    try:
        import av
    except ImportError:
        return None
    try:
        chunks = []
        with av.open(str(path)) as container:
            if not container.streams.audio:
                raise AudioError(f"{path.name}: no audio in the file")
            resampler = av.AudioResampler(format="s16", layout="stereo", rate=RATE)
            for frame in container.decode(audio=0):
                for out in resampler.resample(frame):
                    chunks.append(out.to_ndarray().reshape(-1, 2))
            for out in resampler.resample(None) or []:
                chunks.append(out.to_ndarray().reshape(-1, 2))
    except AudioError:
        raise
    except Exception as exc:  # av.error.FFmpegError and friends
        raise AudioError(f"{path.name}: could not be read ({exc})") from exc
    if not chunks:
        raise AudioError(f"{path.name}: empty audio")
    return RATE, np.concatenate(chunks).astype(np.float64)


def _ffmpeg(path: Path) -> tuple[int, np.ndarray]:
    done = _av(path)
    if done is not None:
        return done
    exe = shutil.which("ffmpeg")
    if exe is None:
        raise AudioError(f"{path.name}: only WAV files can be read without PyAV or ffmpeg "
                         "(pip install av, or convert to WAV)")
    run = subprocess.run([exe, "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "2", "-ar", str(RATE), "-"],
                         capture_output=True)
    if run.returncode or not run.stdout:
        raise AudioError(f"{path.name}: ffmpeg could not read it: {run.stderr.decode(errors='replace').strip()}")
    return RATE, np.frombuffer(run.stdout, "<i2").reshape(-1, 2).astype(np.float64)


def resample(data: np.ndarray, rate: int) -> np.ndarray:
    """`data` (samples, channels) from `rate` to 48 kHz, by cutting or padding its spectrum."""
    if rate == RATE:
        return data
    n_out = int(round(len(data) * RATE / rate))
    out = np.empty((n_out, data.shape[1]))
    for c in range(data.shape[1]):
        spec = np.fft.rfft(data[:, c])
        size = n_out // 2 + 1
        cut = np.zeros(size, dtype=complex)
        keep = min(size, len(spec))
        cut[:keep] = spec[:keep]
        out[:, c] = np.fft.irfft(cut, n_out) * (n_out / len(data))
    return out


def load(path: Path, seconds: float | None = None) -> np.ndarray:
    """int16 stereo 48 kHz samples of an audio file (`seconds`: only the first ones)."""
    path = Path(path)
    rate, data = _wav(path) if path.suffix.lower() in (".wav", ".wave") else _ffmpeg(path)
    if seconds is not None:
        data = data[:int(seconds * rate)]
    data = resample(data, rate)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    if not len(data):
        raise AudioError(f"{path.name}: no audio")
    return np.clip(np.rint(data), -32768, 32767).astype(np.int16)
