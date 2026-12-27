"""Title screen logo: "RANDOMIZER" ("ARCHIPELAGO" in an Archipelago mod) written under "OCARINA OF TIME".

The logo is not text but a texture (`Logo_USEU_00` in `UI/Layout2Archive/Title...bntx.zs`, ASTC 4x4, 1664x1280,
gold foil lettering), so there is no font to reuse. The new word is assembled from the lettering already in the
texture: R, A, N, O, M, I, E are cut out of "OCARINA OF TIME" and the D out of "THE LEGEND OF" (scaled up). The
logo has no Z outside the big ZELDA one, so that one is drawn (polygons filled with a patch of the logo's gold).
ARCHIPELAGO also takes C from "OCARINA" and H, L, G from "THE LEGEND OF"; its P is the R without its leg.
A soft shadow like the logo's own is added. Everything is read from the player's own RomFS at build time: no game
data lives in this repository.

Only the blocks under "OCARINA OF TIME" change (same format, size and mip count: same RESTBL size). English /
European languages only (`Logo_USEU_00`); the other languages keep their logo. Needs numpy and
astc-encoder-py, like the cosmetic colours; the Z of "RANDOMIZER" also needs pillow.
"""

from __future__ import annotations

from pathlib import Path

from .cosmetics import ASTC_QUALITY, Image
from .formats import bntx
from .formats.nx_res import NxRes
from .formats.zs import zstandard

FILES = ("UI/Layout2Archive/Title.Product.100.Nin_Ounce_NVN2.bntx.zs",
         "UI/Layout2Archive/Common.Product.100.Nin_Ounce_NVN2.bntx.zs")  # the game keeps an identical copy in Common
TEXTURE = "Logo_USEU_00"
WORD = "RANDOMIZER"
AP_WORD = "ARCHIPELAGO"

# Where the lettering sits in Logo_USEU_00 (pixels; checked on the game's version 131072)
CAP = 62.0                      # cap height of "OCARINA OF TIME"
ROW = (905, 976)                # its rows
LETTERS = {                     # glyph -> (x0, x1, y0, y1); A/R and N/A touch in the texture and are split at a column
    "R": (900, 967, *ROW), "A": (828, 899, *ROW), "N": (1007, 1072, *ROW), "O": (694, 763, *ROW),
    "M": (1409, 1496, *ROW), "I": (970, 1001, *ROW), "E": (1498, 1543, *ROW),
    "C": (769, 827, *ROW),
    "D": (1255, 1308, 436, 492),  # D, H, L, G: from "THE LEGEND OF", 49 px high
    "H": (844, 902, 436, 492), "L": (988, 1032, 436, 492), "G": (1087, 1140, 436, 492),
}
SMALL = "DHLG"
SMALL_HEIGHT = 49.0
SPAN = (694, 1543)              # the word takes the width of "OCARINA OF TIME"
TOP = 1000                      # first row of the word (the texture is empty from row ~990 down)
SCALE = 1.22
FOIL_AREA = (560, 1100)         # a patch of solid gold inside the big ZELDA letters (y, x)


def _blur(arr, r: float):
    import numpy as np
    arr = arr.astype(np.float32)
    k = int(r * 3) + 1
    x = np.arange(-k, k + 1, dtype=np.float32)
    ker = np.exp(-x * x / (2 * r * r))
    ker /= ker.sum()
    p = np.pad(arr, k, mode="edge")
    p = sum(ker[i] * p[:, i:i + arr.shape[1]] for i in range(2 * k + 1))
    return sum(ker[i] * p[i:i + arr.shape[0]] for i in range(2 * k + 1))


def _glyph(a, cov_all, box):
    """(foreground colour, coverage) of one letter cut out of the logo, edges freed from the shadow behind."""
    import numpy as np
    x0, x1, y0, y1 = box
    cov = cov_all[y0:y1, x0:x1].copy()
    rgb = a[y0:y1, x0:x1, :3]
    solid = (cov > 0.95).astype(np.float32)
    weight = np.maximum(_blur(solid, 2.0), 1e-3)
    fg = np.stack([_blur(rgb[..., c] * solid, 2.0) / weight for c in range(3)], -1)
    fg = np.where((solid > 0)[..., None], rgb, fg)
    ys, xs = np.nonzero(cov.max(1) > 0.3)[0], np.nonzero(cov.max(0) > 0.3)[0]
    sl = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
    return fg[sl], cov[sl]


def _lanczos(n_in: int, n_out: int):
    """(n_out, n_in) weights of a Lanczos-3 resampling."""
    import numpy as np
    scale = n_in / n_out
    support = max(scale, 1.0)
    x = (np.arange(n_in) + 0.5 - (np.arange(n_out)[:, None] + 0.5) * scale) / support
    w = np.where(np.abs(x) < 3, np.sinc(x) * np.sinc(x / 3), 0)
    return (w / w.sum(1, keepdims=True)).astype(np.float32)


def _resize(glyph, factor: float):
    """In numpy, not Pillow: the Archipelago client builds the mod without it."""
    import numpy as np
    fg, cov = glyph
    h, w = cov.shape
    wy = _lanczos(h, max(1, round(h * factor)))
    wx = _lanczos(w, max(1, round(w * factor)))

    def one(plane):
        return wy @ plane.astype(np.float32) @ wx.T
    return np.stack([one(fg[..., c]) for c in range(3)], -1), np.clip(one(cov), 0, 1)


def _z(height: int, foil):
    """A Z in the logo's lettering style, filled with the gold patch."""
    import numpy as np
    from PIL import Image as Pil, ImageDraw
    w, ss = int(height * 0.93), 4
    big = Pil.new("L", (w * ss, height * ss), 0)
    d = ImageDraw.Draw(big)
    W, H = w * ss, height * ss
    t, serif, sw = 0.15 * H, 0.24 * H, 0.11 * W
    d.rectangle([0, 0, W, t], fill=255)
    d.rectangle([0, H - t, W, H], fill=255)
    d.polygon([(0, 0), (sw, 0), (sw * 0.8, serif), (0, serif)], fill=255)
    d.polygon([(W - sw, 0), (W, 0), (W, serif * 0.9), (W - sw * 0.8, serif * 0.9)], fill=255)
    d.polygon([(0, H), (sw, H), (sw * 0.8, H - serif), (0, H - serif)], fill=255)
    d.polygon([(W - sw, H), (W, H), (W, H - serif), (W - sw * 0.8, H - serif)], fill=255)
    dw = 0.30 * W
    d.polygon([(W - sw * 0.6 - dw, t - 2), (W - sw * 0.6, t - 2), (sw * 0.6 + dw, H - t + 2), (sw * 0.6, H - t + 2)],
              fill=255)
    m = np.array(big.resize((w, height), Pil.LANCZOS)).astype(np.float32) / 255
    noise = _blur(np.random.default_rng(7).standard_normal((height, w)), 1.2) * 2.2  # worn edges, fixed
    m = np.clip((_blur(m, 0.8) - 0.5) * 3.0 + 0.5 + noise * 0.25, 0, 1)
    ty, tx = np.mgrid[0:height, 0:w]
    size = foil.shape[0]
    tile = foil[np.abs(((ty // size) % 2) * (size - 1) - ty % size), np.abs(((tx // size) % 2) * (size - 1) - tx % size)]
    return tile.astype(np.float32), m


def _p(r):
    """A P: the R glyph without its leg (the stem and its foot stay)."""
    import numpy as np
    fg, cov = r
    h, w = cov.shape
    cov = cov.copy()
    foot = round(h * 0.92)
    cov[round(h * 0.61):foot, round(w * 0.34):] = 0
    cov[foot:, round(w * 0.45):] = 0
    right = np.nonzero(cov.max(0) > 0.3)[0].max() + 1
    return fg[:, :right], cov[:, :right]


def compose(rgba, word: str = WORD):
    """The logo's pixels (HxWx4 uint8) with the word added."""
    import numpy as np
    a = rgba.astype(np.float32)
    height, width = a.shape[:2]
    cov_all = np.clip((a[..., 0] - 60) / 80.0, 0, 1) * (a[..., 3] > 200)
    glyphs = {k: _glyph(a, cov_all, box) for k, box in LETTERS.items()}
    y, x = FOIL_AREA
    if not (cov_all[y:y + 48, x:x + 48] > 0.97).all():
        raise ValueError("title logo: not the expected texture (another version of the game?)")
    foil = a[y:y + 48, x:x + 48, :3]
    cap = CAP * SCALE
    parts = []
    glyphs["P"] = _p(glyphs["R"])
    for ch in word:
        if ch == "Z":
            parts.append((ch, *_z(round(cap), foil)))
        else:
            base = SMALL_HEIGHT if ch in SMALL else CAP
            parts.append((ch, *_resize(glyphs[ch], cap / base)))
    total = sum(p[2].shape[1] for p in parts)
    track = (SPAN[1] - SPAN[0] - total) / (len(parts) - 1)
    layer = np.zeros((height, width, 3), np.float32)
    lcov = np.zeros((height, width), np.float32)
    at = float(SPAN[0])
    for ch, fg, cov in parts:
        h, w = cov.shape
        top = TOP + round(cap) - h + (round(0.02 * cap) if ch in "OCG" else 0)  # round letters overshoot the baseline
        sl = (slice(top, top + h), slice(round(at), round(at) + w))
        layer[sl] = np.where(cov[..., None] >= lcov[sl][..., None], fg, layer[sl])
        lcov[sl] = np.maximum(lcov[sl], cov)
        at += w + track
    blurred = _blur(lcov, 7)
    shadow = np.zeros_like(blurred)
    shadow[6:] = blurred[:-6]
    shadow = np.clip(shadow * 0.8, 0, 1)
    base_a, base_rgb = a[..., 3] / 255, a[..., :3]
    a1 = shadow + base_a * (1 - shadow)
    rgb1 = base_rgb * (base_a * (1 - shadow))[..., None] / np.maximum(a1, 1e-4)[..., None]
    a2 = lcov + a1 * (1 - lcov)
    rgb2 = (layer * lcov[..., None] + rgb1 * (a1 * (1 - lcov))[..., None]) / np.maximum(a2, 1e-4)[..., None]
    result = np.dstack([rgb2, a2 * 255]).clip(0, 255).astype(np.uint8)
    return np.where(((lcov > 0) | (shadow > 0.004))[..., None], result, rgba)  # the rest stays bit for bit


def write(romfs: Path, out_romfs: Path, codec, word: str = WORD) -> list[str]:
    """Write the Title texture file with the new logo. Returns report lines. A missing library or another version
    of the game only skips the logo: the title screen keeps the original one."""
    try:
        return _write(romfs, out_romfs, codec, word)
    except (ImportError, ValueError, FileNotFoundError) as error:
        return [f"Title logo skipped: {error}"]


def _write(romfs: Path, out_romfs: Path, codec, word: str) -> list[str]:
    report = []
    for file in FILES:
        source = out_romfs / file if (out_romfs / file).exists() else romfs / file  # keep the colours' changes
        report.append(_write_file(source, out_romfs / file, codec, word))
    return report


def _write_file(source: Path, target: Path, codec, word: str) -> str:
    import numpy as np
    from astc_encoder import ASTCImage, ASTCType
    res = NxRes(codec.decompress(source))
    found = bntx.textures(res)
    if TEXTURE not in found:
        raise ValueError(f"{TEXTURE} missing (another version of the game?)")
    image = Image(res, found[TEXTURE])
    mip = image.tex.mips[0]
    if (mip.width, mip.height, len(image.tex.mips)) != (1664, 1280, 1) or image.tex.block != (4, 4):
        raise ValueError(f"{TEXTURE}: unexpected size or format (another version of the game?)")
    where = image.offsets(mip)
    blocks = image.data[where]
    old = image.pixels(mip, blocks)
    new = compose(old, word)
    changed = (new != old).any(-1)
    context, swizzle = image._astc()
    encoded = np.frombuffer(context.compress(ASTCImage(ASTCType.U8, mip.width, mip.height, 1, new.tobytes()), swizzle),
                            np.uint8).reshape(blocks.shape)
    touched = changed.reshape(mip.blocks_y, 4, mip.blocks_x, 4).any((1, 3)).ravel()
    image.data[where] = np.where(touched[:, None], encoded, blocks)
    target.parent.mkdir(parents=True, exist_ok=True)
    # like the originals: no dictionary (the game does not read a frame that names one for these files)
    level = 6 if len(res.data) > 100_000_000 else 12
    target.write_bytes(zstandard.ZstdCompressor(level=level, threads=-1).compress(bytes(res.data)))
    return f"Title logo: \"{word.capitalize()}\" in {target.name.split('.')[0]} ({int(touched.sum())} blocks)"
