"""Seed installer for Longshot (the PC recompilation of the game) and the Eden emulator, styled after the remake's
own Options menu.

    python -m ootrr.tools.longshot_app

Pick a target, a seed and settings (one tab per category, plus "Starting Items"), press "Install Seed": the generator builds the OoTRR mod on the PC and writes it
- for Longshot, from the game Longshot plays, to `<profile>/mods/OoTRR/romfs`, switched on in the profile's
  `profile.json` (Longshot 4; Longshot 3: `<version>/mods`), loaded at the next start;
- for Eden (or a fork), from the extracted update RomFS, to `<emulator data>/load/<TitleID>/OoTRR` (`--install`).
Close the game first. Settings come from `ootrr.settings_ui` (same texts as the native in-game menu); the
settings only the native module can apply are not offered, and `settings_ui.FORCED` ones are always applied.
The eye button hides the seed like a password, in its field and in the log.

For races, "Copy Settings" / "Copy with Seed" put a short settings string (`ootrr.race`) on the clipboard and
"Paste Settings" applies one (the buttons are under "Install Seed"); after an install, the 5 hash symbols
of the seed are drawn in the forge box (the spoiler log names them), so racers can check they play the same seed.
Once the host has installed the seed, "Copy with Seed" also adds the seed hash to the string; a racer who pastes it
is told after the install whether they got the host's seed (a different hash = another OoTRR version).

At start, the app asks GitHub for the latest release (`ootrr.updates`, background thread); if it is newer, a
button shows at the top right. In the Windows exe and the Linux AppImage, clicking it downloads the new version,
checks it, replaces the running file and restarts; run from source, or if that fails, the release page is opened.
"What's new" (top left) lists the notes of the last 5 releases (`tools.whatsnew_window`).

Everything is drawn on a single tkinter canvas (no extra dependency): bronze leather rows, amber selectors on dark
tracks, a white focus halo and ornamental dividers, like the in-game menu; only the text fields, the log and the
two item lists are real widgets, in the same colours.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk

from .. import __version__, apworld_update, chests, cosmetics, music, race, sounds, updates
from .. import pot_tint
from .. import settings as settings_mod
from .. import settings_ui
from . import seed_icons, start_items
from .longshot_support import (app_data_dir, find_longshot, game_running, longshot_folder, longshot_romfs,
                               longshot_version, open_path, saved_longshot, valid_romfs)
from ..modbuild import TITLE_ID, emulator_root

APP_DIR = app_data_dir() / "OoTRR"
CONFIG = APP_DIR / "longshot_app.json"


def SONG_TYPES(bwav_encode, n64_to_bwav) -> tuple:
    """File types the Music tab imports: BWAV, audio files, N64 music packs."""
    return (".bwav", *bwav_encode.AUDIO, *n64_to_bwav.EXTENSIONS)
SEEDS_DIR = APP_DIR / "seeds"
MOD_NAME = "OoTRR"
TARGETS = {"longshot": "Longshot", "eden": "Eden"}

# ---- palette: the remake's menu (bronze leather, amber selectors, cream text) ---------------------------------
BG_TOP, BG_BOTTOM = (36, 38, 29), (17, 16, 12)
BANNER, BANNER_LO, BANNER_EDGE = "#6a4a25", "#4a3318", "#241709"
PANEL, PANEL_EDGE, PANEL_SIDE = "#3b2a1a", "#5b4226", "#2e2114"
CELL, CELL_HI, CELL_EDGE = "#6b5230", "#7c6038", "#8f7545"
TRACK, TRACK_EDGE = "#1d1b15", "#6b5230"
AMBER, AMBER_HI, AMBER_LO = "#e3a02c", "#f2bb55", "#b57a17"
CREAM, DIM, FAINT = "#f6ecd8", "#8c7f66", "#4c4638"
BOX, BOX_EDGE = "#4a3320", "#6c4f2d"
ORANGE, RED = "#f0793a", "#e0644f"
ORNAMENT = "#6e5532"

W, H = 1180, 712

PAGES = settings_ui.PAGES
ITEMS_TAB = len(PAGES)  # the "Starting Items" tab, after the setting categories
COLOURS_TAB = ITEMS_TAB + 1  # then the cosmetic colours (ootrr.cosmetics)
CHESTS_TAB = COLOURS_TAB + 1  # then the chests: setting chest_appearance and their colours (ootrr.chests)
MUSIC_TAB = CHESTS_TAB + 1  # then the music of each zone (ootrr.music)
SOUNDS_TAB = MUSIC_TAB + 1  # then the sound effects (ootrr.sounds)
TRICKS_TAB = SOUNDS_TAB + 1  # then the tricks allowed in the logic (setting tricks)
TABS = [name for name, _ in PAGES] + ["Starting Items", "Colours", "Chests", "Music", "Sounds", "Tricks"]
ROW_Y, ROW_STEP = 244, 48  # first setting row, distance between rows
BRIDGE_MAX = settings_ui.BRIDGE_MAX

PRESETS = {
    "Standard": {},
    "Quick": {"open_forest": "open", "open_door_of_time": True, "skip_child_zelda": True,
              "start_with_consumables": True},
    "Chaos": {"shuffle_scrubs": True, "shuffle_skulltulas": "all",
              "shuffle_songs": "random", "shuffle_ocarinas": True,
              "shuffle_rewards": "shuffled", "maps_compasses": "shuffle", "starting_age": "random"},
}
PRESET_HINTS = {
    "Standard": "The default rules: gifts and Pieces of Heart are always in the item pool.",
    "Quick": "Forest and Door of Time open, Zelda's items and consumables at the start.",
    "Chaos": "Almost everything shuffled: songs, scrubs, skulltulas, rewards, ocarinas, maps and compasses.",
}
DEFAULT_HINT = "Left-click a row to change it, right-click to go back. Hover a row to read what it does."
ITEMS_HINT = ("Items Link has from a new game, several copies allowed; they leave the item pool. Double-click an item "
              "to add or remove it.")
COLOURS_HINT = ("Colours of Link's gear, effects and HUD, for your game only: they change neither the seed nor the race hash. Click to "
                "pick a colour; right-click: Random (drawn when the seed is built), then the original colour.")
TRICKS_HINT = ("Tricks the logic may require: add only those you can do. Double-click a trick to add or remove it; "
               "select one to read what it does.")
CHESTS_HINT = ("With Chest Looks on, a chest shows what it holds. Click a colour to change it (your game only, like "
               "the Colours tab); right-click: Random, then the default. Boss key chests are the game's own.")
BREAKABLES_HINT = ("Click a colour to change it (your game only); right-click: Random, then the default. Junk: the "
                   "other shuffled objects (yellow with Yellow Unchecked Pots); the others: Breakable Looks.")
BREAKABLE_PREVIEW = (60, 488, 630, 640)  # the picture of the pots
# shown under the shuffle settings of the Breakables page until their logic is finished
BREAKABLES_WARNING = ("Warning: the logic of Pots, Crates, Grass and Small Rocks is not finished. For now, a seed with "
                      "any of them on may be impossible to beat.")
CHEST_PREVIEW = (60, 490, 630, 630)  # the picture of the five chests
MUSIC_HINT = ("The song of each zone, for your game only: it changes neither the seed nor the race hash. Click a zone to pick "
              "its song (Random, Original or another zone's); right-click: Random, then Original. Zones left at Random "
              "trade their songs, drawn when the seed is built.")
MUSIC_ROWS, MUSIC_COLUMNS = 13, 2  # zones shown per page: 26
SOUNDS_HINT = ("The sound effects of the OoT Randomizer's list (items, voices, misc), for your game only: they change neither "
               "the seed nor the race hash. Click a sound to pick what plays in its place (Random, Default, Disabled for silence, "
               "another sound or one of your own files); right-click: Random, then Default.")
COLOURS_DIR = APP_DIR / "colours"  # colour sets saved by the player (Save / Load)


def pretty(name, value) -> str:
    return settings_ui.value_label(name, value)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def hexc(c) -> str:
    return "#%02x%02x%02x" % c


def read_colours(path: Path) -> dict[str, str]:
    """Colours saved by the app's Save… button (or a plain {part: colour} object)."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict) and isinstance(data.get("colours"), dict):
        data = data["colours"]
    if not isinstance(data, dict):
        raise ValueError("not a colour set")
    colours = cosmetics.valid_saved(data)
    if data and not colours:
        raise ValueError("no known part")
    return colours


class QueueWriter:
    def __init__(self, q: queue.Queue):
        self.q = q

    def write(self, text):
        if text:
            self.q.put(("log", text))
        return len(text or "")

    def flush(self):
        pass


class App:
    def __init__(self):
        with contextlib.suppress(Exception):
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        self.root = tk.Tk()
        self.root.title("OoTRR · Longshot")
        with contextlib.suppress(Exception):  # window / taskbar icon (the logo is bundled in the exe)
            base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
            self._icon = tk.PhotoImage(file=str(base / "ootrr" / "assets" / "longshot.png"))
            self.root.iconphoto(True, self._icon)
        self.S = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        self.root.configure(bg=hexc(BG_TOP))
        self.S0 = self.S  # the scale of the screen; the window can be resized, S follows (see _on_resize)
        self.root.geometry(f"{int(W * self.S)}x{int(H * self.S)}")
        self.root.minsize(int(W * self.S * 0.6), int(H * self.S * 0.6))
        self.c = tk.Canvas(self.root, width=int(W * self.S), height=int(H * self.S), highlightthickness=0,
                           bg=hexc(BG_TOP))
        self.c.place(relx=0.5, rely=0.5, anchor="center")  # keeps the design's proportions, centred
        self._wins: list[tuple] = []  # (canvas item, x, y, width, height) of the widgets: moved when S changes
        self._resize_job = None
        self.root.bind("<Configure>", self._on_resize)

        self.cfg = self._load_cfg()
        self.values = settings_ui.defaults()
        shown = set(settings_ui.SHOWN)  # hidden settings always use the generator's defaults
        for k, v in (self.cfg.get("settings") or {}).items():
            if k in shown or k in settings_ui.LISTS:
                with contextlib.suppress(Exception):
                    self.values[k] = settings_mod._coerce(k, v)
        self.preset = self.cfg.get("preset", "Standard")
        # part of ootrr.cosmetics -> "#RRGGBB" or "random" (drawn when the seed is built)
        self.colours: dict[str, str] = cosmetics.valid_saved(self.cfg.get("colours") or {})
        # zone of ootrr.music -> "random" or the zone whose song it plays (a zone left out keeps its own)
        self.music: dict[str, str] = music.valid_saved(self.cfg.get("music"))
        self.music_page = 0
        self.sounds: dict[str, str] = sounds.valid_saved(self.cfg.get("sounds"))  # sound -> random / sound / custom:FILE
        self.longshot = saved_longshot(self.cfg.get("longshot"))
        # a RomFS saved inside a Longshot version the launcher has since deleted is dropped (default: the game's own)
        self.romfs_override = Path(self.cfg["romfs"]) if self.cfg.get("romfs") and valid_romfs(Path(self.cfg["romfs"])) else None
        self.target = self.cfg.get("target") if self.cfg.get("target") in TARGETS else "longshot"
        self.emu_dir = Path(self.cfg["emu_dir"]) if self.cfg.get("emu_dir") else emulator_root()
        self.eden_romfs = Path(self.cfg["eden_romfs"]) if self.cfg.get("eden_romfs") else None

        # the Archipelago YAML export (tools.yaml_window): slot name, DeathLink, folder of the last file
        self.ap_name = str(self.cfg.get("ap_name", ""))
        self.ap_death_link = bool(self.cfg.get("ap_death_link"))
        self.ap_dir = Path(self.cfg["ap_dir"]) if self.cfg.get("ap_dir") else None
        # Archipelago's install folder (holds custom_worlds), for "APWorld"
        self.ap_install = Path(self.cfg["ap_install"]) if self.cfg.get("ap_install") else None

        self.page = 0
        self.hide_seed = bool(self.cfg.get("hide_seed"))
        self.secret_seeds: set[str] = set()  # seeds masked in the log while hidden
        self.log_parts: list[str] = []
        self.item_names: dict[str, str] | None = None  # filled when the Starting Items tab is first opened
        self.items_shown: list[str] = []  # items of the rows of the available list
        # Chests tab picture: colours asked for / drawn, the renderer (romfs, chests.Preview), the Tk image
        self._chest_wanted = self._chest_shown = None
        self.breakable_page = 0  # Breakables: 0 and 1 its settings, then the colours of each object (pot_tint.OBJECTS)
        self._pots_working, self._pots_shown, self._pots_image, self._pots_preview = False, None, None, None
        self._pots_message = ""
        self._chest_working = False
        self._chest_preview = None
        self._chest_image = None
        self._chest_message = "Drawing the chests…"
        self.regions: list[dict] = []
        self.hover: str | None = None
        self.hint = DEFAULT_HINT
        self.busy = False
        self.done_at = 0.0
        self.status = ("Ready", CREAM)
        self.result: dict = {}
        self.new_release: dict | None = None  # newer release on GitHub, see updates.check
        self.updating = False  # the new version is being downloaded (`busy` is set too)
        # (string of the pasted settings and seed, host's seed hash): checked after an install of that very seed
        self.expected: tuple[str, str] | None = None
        self.q: queue.Queue = queue.Queue()
        self.t = 0.0
        self.running = game_running(self.target)
        self._poll_running = 0

        self._font_sizes: list = []  # (font, size in points at scale 1), resized with the window
        self.f_title = self._font("Georgia", 17, "bold")
        self.f_row = self._font("Segoe UI", 12)
        self.f_small = self._font("Segoe UI", 10)
        self.f_tiny = self._font("Segoe UI", 9)  # long hints
        self.f_big = self._font("Georgia", 21, "bold")
        self.f_cap = self._font("Georgia", 15, "bold")
        self.f_mid = self._font("Georgia", 16, "bold")  # the two buttons side by side
        self.f_midcap = self._font("Georgia", 12, "bold")
        self.f_tab = self._font("Georgia", 11, "bold")
        self.f_entry = self._font("Segoe UI", 13)
        self.f_list = self._font("Segoe UI", 11)
        self.f_log = self._font("Consolas", 10)

        self._draw_background()
        self._make_widgets()
        self._make_item_widgets()
        self.draw()

        self.c.bind("<Button-1>", lambda e: self._click(e, "l"))
        self.c.bind("<Button-3>", lambda e: self._click(e, "r"))
        self.c.bind("<Motion>", self._motion)
        self.c.bind("<Leave>", lambda e: self._set_hover(None, self._default_hint()))
        self.root.bind("<Return>", lambda e: self.install())
        self.root.bind("<Escape>", lambda e: self._close())
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.root.after(33, self._tick)
        threading.Thread(target=lambda: self.q.put(("update", updates.check())), daemon=True).start()
        threading.Thread(target=updates.cleanup, daemon=True).start()  # files left by an earlier update

    # ---- config ---------------------------------------------------------------------------------------------
    def _load_cfg(self) -> dict:
        try:
            return json.loads(CONFIG.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_cfg(self):
        try:
            APP_DIR.mkdir(parents=True, exist_ok=True)
            CONFIG.write_text(json.dumps({
                "longshot": str(self.longshot) if self.longshot else None,
                "romfs": str(self.romfs_override) if self.romfs_override else None,
                "target": self.target, "emu_dir": str(self.emu_dir) if self.emu_dir else None,
                "eden_romfs": str(self.eden_romfs) if self.eden_romfs else None,
                "preset": self.preset, "seed": self.seed_var.get(), "hide_seed": self.hide_seed,
                "colours": self.colours, "music": self.music, "sounds": self.sounds,
                "ap_name": self.ap_name, "ap_death_link": self.ap_death_link,
                "ap_dir": str(self.ap_dir) if self.ap_dir else None,
                "ap_install": str(self.ap_install) if self.ap_install else None,
                "settings": {k: v for k, v in self.values.items() if k != "spawn_point"}}, indent=2),
                encoding="utf-8")
        except OSError:
            pass

    def _close(self):
        win = getattr(self, "_mw_window", None)
        if win is not None and win.root.winfo_exists():
            win.close()  # stops hosting (closes the router port) and the bridge; asks first while hosting
            if win.root.winfo_exists():
                return  # the player kept the server running
        self._save_cfg()
        self.root.destroy()

    # ---- resizing -------------------------------------------------------------------------------------------
    def _font(self, family: str, size: int, weight: str = "normal"):
        f = tkfont.Font(family=family, size=size, weight=weight)
        self._font_sizes.append((f, size))
        return f

    def _apply_scale(self):
        """Fonts and canvas follow `self.S` (a font size in negative pixels: 1 point = 96/72 pixels at scale 1)."""
        ratio = self.S / self.S0
        for f, size in self._font_sizes:
            f.configure(size=-max(6, round(size * 96 / 72 * self.S)))
        self.c.configure(width=int(W * self.S), height=int(H * self.S))
        self.c.delete("bg")
        self._draw_background()
        self.c.tag_lower("bg")
        for item, x, y, w, h in self._wins:
            self.c.coords(item, x * self.S, y * self.S)
            self.c.itemconfigure(item, width=int(w * self.S), height=int(h * self.S))
        with contextlib.suppress(Exception):
            ttk.Style(self.root).configure("Rune.Vertical.TScrollbar", width=int(10 * self.S))
        self._chest_shown = None  # the picture of the chests is drawn again at the new size
        self._pots_shown = None
        return ratio

    def _on_resize(self, event):
        if event.widget is not self.root:
            return
        S = max(0.5, min(event.width / W, event.height / H))
        if abs(S - self.S) < 0.01 or event.width < 50:
            return
        if self._resize_job:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(60, lambda: self._rescale(S))

    def _rescale(self, S: float):
        self._resize_job = None
        self.S = S
        self._apply_scale()
        self.draw()

    def _window(self, x, y, w, h, window, anchor="nw", **kw):
        """A widget on the canvas at design units; it follows the scale."""
        item = self.c.create_window(*self.p(x, y), window=window, anchor=anchor, width=int(w * self.S),
                                    height=int(h * self.S), **kw)
        self._wins.append((item, x, y, w, h))
        return item

    # ---- drawing primitives (design units -> pixels) --------------------------------------------------------
    def p(self, *v):
        return [x * self.S for x in v]

    def rect(self, x0, y0, x1, y1, fill="", outline="", w=1, tags="dyn"):
        return self.c.create_rectangle(*self.p(x0, y0, x1, y1), fill=fill, outline=outline,
                                       width=max(1, int(w * self.S)) if outline else 0, tags=tags)

    def text(self, x, y, s, font, fill, anchor="w", width=None, tags="dyn"):
        kw = {"width": int(width * self.S)} if width else {}
        return self.c.create_text(*self.p(x, y), text=s, font=font, fill=fill, anchor=anchor, tags=tags, **kw)

    def line(self, *pts, fill=ORNAMENT, w=1, tags="dyn", **kw):
        return self.c.create_line(*self.p(*pts), fill=fill, width=max(1, int(w * self.S)), tags=tags, **kw)

    def poly(self, *pts, fill="", outline="", tags="dyn"):
        return self.c.create_polygon(*self.p(*pts), fill=fill, outline=outline, tags=tags)

    def oval(self, x0, y0, x1, y1, tags="dyn", **kw):
        return self.c.create_oval(*self.p(x0, y0, x1, y1), tags=tags, **kw)

    def add_region(self, box, rid, left=None, right=None, hint=None):
        self.regions.append({"box": box, "id": rid, "l": left, "r": right, "hint": hint})

    def _lines(self, font, text: str, width: float) -> int:
        """How many lines `text` takes in `font` within `width` design units."""
        count = 0
        for paragraph in text.split("\n"):
            line = ""
            count += 1
            for word in paragraph.split(" "):
                trial = (line + " " + word).strip()
                if line and self.width_of(font, trial) > width:
                    count += 1
                    line = word
                else:
                    line = trial
        return count

    def width_of(self, font, s) -> float:
        return font.measure(s) / self.S

    def smallcaps(self, x, y, s, fill=CREAM):
        """'Install Seed' in small capitals: big first letter of every word, small caps after."""
        cx, new_word = x, True
        for ch in s:
            if ch == " ":
                cx += 7
                new_word = True
                continue
            font = self.f_mid if new_word else self.f_midcap
            self.text(cx, y, ch.upper(), font, fill, anchor="sw")
            cx += self.width_of(font, ch.upper()) + 1
            new_word = False

    def focus_ring(self, x0, y0, x1, y1):
        """White glow with a black inner line, the menu's cursor."""
        self.rect(x0 - 3, y0 - 3, x1 + 3, y1 + 3, outline="#fdfdf6", w=2)
        self.rect(x0 - 1, y0 - 1, x1 + 1, y1 + 1, outline="#000000", w=2)

    def swirl(self, cx, cy, half=250):
        self.line(cx - half, cy, cx - 44, cy, fill="#54401f")
        self.line(cx + 44, cy, cx + half, cy, fill="#54401f")
        self.line(cx - 40, cy + 2, cx - 28, cy - 6, cx - 16, cy + 3, cx - 6, cy - 3, cx, cy, cx + 6, cy - 3,
                  cx + 16, cy + 3, cx + 28, cy - 6, cx + 40, cy + 2, fill=ORNAMENT, w=2, smooth=True)
        for dx in (-half, half):
            self.oval(cx + dx - 2, cy - 2, cx + dx + 2, cy + 2, fill="#54401f", outline="")

    def crest(self, x, y):
        self.rect(x, y, x + 36, y + 36, outline=CREAM, w=2)
        for ox, oy in ((18, 7), (11, 19), (25, 19)):
            self.poly(x + ox, y + oy, x + ox - 6, y + oy + 11, x + ox + 6, y + oy + 11, fill=CREAM)

    # ---- static background ----------------------------------------------------------------------------------
    def _draw_background(self):
        steps = 80
        for i in range(steps):
            col = hexc(mix(BG_TOP, BG_BOTTOM, i / (steps - 1)))
            self.c.create_rectangle(0, i * H * self.S / steps, W * self.S, (i + 1) * H * self.S / steps + 1,
                                    fill=col, outline="", tags="bg")
        # a dim, out-of-focus valley behind the menu (soft overlapping shapes, no detail)
        for x0, y0, x1, y1, col in ((650, 330, 1300, 800, "#252a1d"), (900, 150, 1500, 520, "#2b2e22"),
                                     (-200, 420, 700, 900, "#1e2217"), (560, 560, 1200, 900, "#2d3022"),
                                     (760, 40, 1250, 260, "#30332a")):
            self.oval(x0, y0, x1, y1, fill=col, outline="", tags="bg")
        self.oval(0, 0, 0, 0, tags="bg", outline="")

    # ---- widgets (entry, log) -------------------------------------------------------------------------------
    def _make_widgets(self):
        self.seed_var = tk.StringVar(value=str(self.cfg.get("seed", "")))
        self.entry = tk.Entry(self.root, textvariable=self.seed_var, bg=TRACK, fg=CREAM, insertbackground=AMBER,
                              show="\u2022" if self.hide_seed else "",
                              relief="flat", font=self.f_entry, highlightthickness=0, bd=0,
                              selectbackground=AMBER_LO, selectforeground="#ffffff")
        self._window(312, 146 - 14, 206, 28, self.entry)
        self.entry.bind("<FocusIn>", lambda e: self.draw())
        self.entry.bind("<FocusOut>", lambda e: self.draw())

        self.log = tk.Text(self.root, bg="#1a130b", fg="#d8c9aa", relief="flat", bd=0, highlightthickness=0,
                           font=self.f_log, wrap="word", state="disabled", padx=10, pady=8,
                           selectbackground=AMBER_LO, cursor="arrow")
        self._window(700, 450, 430, 130, self.log)
        self.log_line("The seed is waiting. Choose your options and press Install Seed.\n")

    def log_line(self, s: str):
        self.log_parts.append(s)
        self.log.configure(state="normal")
        self.log.insert("end", self._mask(s))
        self.log.see("end")
        self.log.configure(state="disabled")

    def _show_log(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.insert("end", "".join(self._mask(s) for s in self.log_parts))
        self.log.see("end")
        self.log.configure(state="disabled")

    def _mask(self, s: str) -> str:
        """`s` without the seeds, while the seed is hidden."""
        if not self.hide_seed:
            return s
        for seed in sorted(self.secret_seeds, key=len, reverse=True):
            s = re.sub(rf"(?<![0-9A-Za-z]){re.escape(seed)}(?![0-9A-Za-z])", "\u2022" * 6, s, flags=re.IGNORECASE)
        return s

    def _keep_secret(self, seed: str):
        """Masks this seed in the log while hidden, as typed and as the number the generator prints."""
        from ..__main__ import seed_to_int
        if seed:
            self.secret_seeds.update((seed, str(seed_to_int(seed))))

    def toggle_seed(self):
        self.hide_seed = not self.hide_seed
        self.entry.configure(show="\u2022" if self.hide_seed else "")
        self._keep_secret(self.seed_var.get().strip())
        self._show_log()
        self._save_cfg()

    # ---- starting items tab ---------------------------------------------------------------------------------
    def _make_item_widgets(self):
        style = ttk.Style(self.root)
        with contextlib.suppress(tk.TclError):  # the Windows theme ignores colours: borrow clam's scrollbar
            for part in ("trough", "thumb"):
                style.element_create(f"Rune.Scrollbar.{part}", "from", "clam")
        style.layout("Rune.Vertical.TScrollbar", [("Rune.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Rune.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.configure("Rune.Vertical.TScrollbar", troughcolor=TRACK, background=CELL, bordercolor=TRACK,
                        lightcolor=CELL_EDGE, darkcolor=CELL_EDGE, width=int(10 * self.S))
        style.map("Rune.Vertical.TScrollbar", background=[("active", AMBER_LO)])

        self.search_var = tk.StringVar()
        self.search = tk.Entry(self.root, textvariable=self.search_var, bg=TRACK, fg=CREAM, insertbackground=AMBER,
                               relief="flat", font=self.f_entry, highlightthickness=0, bd=0,
                               selectbackground=AMBER_LO, selectforeground="#ffffff")
        self._window(212, 264 - 14, 396, 28, self.search, tags="items_w", state="hidden")
        lists = []
        for x in (71, 351):
            frame = tk.Frame(self.root, bg=TRACK)
            box = tk.Listbox(frame, selectmode="extended", exportselection=False, bg=TRACK, fg=CREAM,
                             selectbackground=AMBER, selectforeground="#ffffff", relief="flat", bd=0,
                             highlightthickness=0, activestyle="none", font=self.f_list)
            scroll = ttk.Scrollbar(frame, orient="vertical", command=box.yview, style="Rune.Vertical.TScrollbar")
            box.pack(side="left", fill="both", expand=True, padx=(int(8 * self.S), 0), pady=int(4 * self.S))
            box.configure(yscrollcommand=lambda a, b, s=scroll, li=box: self._scrolled(s, li, a, b))
            self._window(x, 325, 268, 310, frame, tags="items_w", state="hidden")
            lists.append(box)
        self.available, self.selected = lists

        def escape(_):
            if not self.search_var.get():
                return None  # the window's Escape: close
            self.search_var.set("")
            return "break"

        self.search_var.trace_add("write", lambda *_: self._fill_available())
        self.search.bind("<Return>", lambda e: (self.add_items(first=True), "break")[1])
        self.search.bind("<Escape>", escape)
        for box, act in ((self.available, self.add_items), (self.selected, self.remove_items)):
            box.bind("<Double-Button-1>", lambda e, b=box, a=act: self._double_click(e, b, a))
            box.bind("<Return>", lambda e, a=act: (a(), "break")[1])
            box.bind("<<ListboxSelect>>", lambda e, b=box: self._describe_trick(b))
        self.selected.bind("<Delete>", lambda e: self.remove_items())

    @staticmethod
    def _scrolled(scroll, box, first, last):
        scroll.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            scroll.pack_forget()
        else:
            scroll.pack(side="right", fill="y", before=box)

    def _double_click(self, e, box, act):
        index = box.nearest(e.y)
        if index >= 0:
            box.selection_clear(0, "end")
            box.selection_set(index)
            act()

    def _chosen(self) -> list[str]:
        return [i for i in self.values["start_with"].split(",") if i]

    def _list_names(self) -> dict[str, str]:
        """{value: label} of everything the lists of the current tab offer."""
        if self.page == TRICKS_TAB:
            return {name: trick["title"] for name, trick in settings_mod.tricks().items()}
        return self.item_names or {}

    def _listed(self) -> list[str]:
        """The values of the chosen list of the current tab."""
        return self._chosen_tricks() if self.page == TRICKS_TAB else self._chosen()

    def _fill_available(self):
        needle = self.search_var.get().lower().strip()
        names = self._list_names()
        taken = set(self._chosen_tricks()) if self.page == TRICKS_TAB else set()  # a trick is taken only once
        self.items_shown = [i for i, name in names.items()
                            if i not in taken and (needle in name.lower() or needle in i.lower())]
        rows = tuple(names[i] for i in self.items_shown)
        if tuple(self.available.get(0, "end")) != rows:
            self.available.delete(0, "end")
            for row in rows:
                self.available.insert("end", row)

    def _fill_selected(self):
        """The chosen list follows the settings (presets and pasted strings change them too)."""
        names = self._list_names()
        rows = tuple(names.get(i, i) for i in self._listed())
        if tuple(self.selected.get(0, "end")) != rows:
            self.selected.delete(0, "end")
            for row in rows:
                self.selected.insert("end", row)

    def _set_chosen(self, chosen: list[str]):
        if self.busy or chosen == self._listed():
            return
        key = "tricks" if self.page == TRICKS_TAB else "start_with"
        self.values[key] = settings_mod._coerce(key, chosen)
        self.preset = "Custom"
        self.draw()

    def add_items(self, first=False):
        """Adds the selected rows; `first` (Enter in the search field): else the first one listed."""
        picked = self.available.curselection() or ((0,) if first and self.items_shown else ())
        self._set_chosen(self._listed() + [self.items_shown[i] for i in picked])

    def remove_items(self):
        gone = set(self.selected.curselection())
        self._set_chosen([item for i, item in enumerate(self._listed()) if i not in gone])

    def show_tab(self, index: int):
        if index == ITEMS_TAB and self.item_names is None:
            self.item_names = start_items.labels()
        self.page = index
        if index in (ITEMS_TAB, TRICKS_TAB):
            self.search_var.set("")
            self.selected.delete(0, "end")
            self._fill_available()
        self.hint = self._default_hint()

    def _default_hint(self) -> str:
        return {ITEMS_TAB: ITEMS_HINT, COLOURS_TAB: COLOURS_HINT, CHESTS_TAB: CHESTS_HINT, MUSIC_TAB: MUSIC_HINT,
                SOUNDS_TAB: SOUNDS_HINT, TRICKS_TAB: TRICKS_HINT}.get(self.page, DEFAULT_HINT)

    # ---- tricks tab (the lists of the starting items tab, with the tricks of data/tricks.json) -----------------
    def _chosen_tricks(self) -> list[str]:
        return [t for t in self.values["tricks"].split(",") if t]

    def _describe_trick(self, box):
        """Shows the description of the trick just selected in one of the lists."""
        rows = box.curselection()
        if self.page != TRICKS_TAB or not rows:
            return
        shown = self.items_shown if box is self.available else self._chosen_tricks()
        self.hint = settings_mod.tricks()[shown[rows[-1]]]["description"]
        self.draw()

    # ---- colours tab ----------------------------------------------------------------------------------------
    def _colours_page(self):
        """One row per part, two columns: its name, then its colour (or "Original")."""
        parts = [(part, info) for part, info in cosmetics.PARTS.items() if not (info.chest or info.breakable)]
        rows = (len(parts) + 1) // 2
        step = min(36, (640 - 27 - (ROW_Y - 4)) // max(rows - 1, 1))  # every row above the buttons
        h = min(31, step - 4)  # row height
        for i, (part, info) in enumerate(parts):
            x, y = 60 + (i // rows) * 290, ROW_Y - 4 + (i % rows) * step
            rid = f"colour:{part}"
            value = self.colours.get(part)
            self.rect(x, y, x + 188, y + h, fill=CELL, outline=CELL_EDGE)
            self.text(x + 10, y + h / 2 + 0.5, info.short, self.f_small, CREAM)
            self.rect(x + 188, y, x + 280, y + h, fill=TRACK, outline=TRACK_EDGE)
            if value == cosmetics.RANDOM:
                self.text(x + 234, y + h / 2 + 0.5, "Random", self.f_small, AMBER_HI, anchor="center")
            elif value:
                self.rect(x + 194, y + 4, x + 274, y + h - 4, fill=value, outline=CELL_EDGE)
            else:
                self.text(x + 234, y + h / 2 + 0.5, "Original", self.f_small, DIM, anchor="center")
            if self.hover == rid:
                self.focus_ring(x, y, x + 280, y + h)
            self.add_region((x, y, x + 280, y + h), rid, lambda p=part: self.pick_colour(p),
                            lambda p=part: self.clear_colour(p), f"{info.label}. {COLOURS_HINT}")
        for box, label, rid, fn, hint in (
                ((70, 650, 172, 684), "All Random", "random_colours", self.random_colours,
                 "Every part Random: its colour is drawn when the seed is built (the same seed draws the same "
                 "colours)."),
                ((182, 650, 284, 684), "Original", "no_colours", self.reset_colours,
                 "Put every part back to the game's colours."),
                ((294, 650, 396, 684), "Save…", "save_colours", self.save_colours,
                 "Save these colours to a file, to use them again later or share them."),
                ((406, 650, 508, 684), "Load…", "load_colours", self.load_colours,
                 "Load colours saved with Save… (parts the file does not name get their original colour)."),
                ((518, 650, 620, 684), "3D Preview", "preview", self.open_preview,
                 "Show Link with these colours, in 3D (drag to turn him). His clothes only: not the swords, "
                 "shield, bombs, effects nor the HUD.")):
            self._small_button(box, label, rid, fn, not self.busy or rid == "preview", hint)

    # ---- music tab ------------------------------------------------------------------------------------------
    def _fit(self, font, text: str, width: float) -> str:
        """`text` cut with an ellipsis to fit `width` design units."""
        if self.width_of(font, text) <= width:
            return text
        while text and self.width_of(font, text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def _music_page(self):
        """The zones of ootrr.music, two columns a page: the zone's name, then its song (Random, Original or a zone)."""
        zones = list(music.ZONES)
        per_page = MUSIC_ROWS * MUSIC_COLUMNS
        pages = (len(zones) + per_page - 1) // per_page
        self.music_page = min(self.music_page, pages - 1)
        for i, zone in enumerate(zones[self.music_page * per_page:(self.music_page + 1) * per_page]):
            column, row = divmod(i, MUSIC_ROWS)
            x, y = 60 + column * 290, ROW_Y - 4 + row * 31
            rid = f"music:{zone}"
            choice = self.music.get(zone)
            self.rect(x, y, x + 150, y + 27, fill=CELL, outline=CELL_EDGE)
            self.text(x + 8, y + 14, self._fit(self.f_small, music.label(zone), 136), self.f_small, CREAM)
            self.rect(x + 150, y, x + 280, y + 27, fill=TRACK, outline=TRACK_EDGE)
            if choice == music.RANDOM:
                self.text(x + 215, y + 14, "Random", self.f_small, AMBER_HI, anchor="center")
            elif choice:
                self.text(x + 215, y + 14, self._fit(self.f_small, self._song_name(choice), 118), self.f_small,
                          CREAM, anchor="center")
            else:
                self.text(x + 215, y + 14, "Original", self.f_small, DIM, anchor="center")
            if self.hover == rid:
                self.focus_ring(x, y, x + 280, y + 27)
            shown = self._song_name(choice) if choice else "its own song"
            self.add_region((x, y, x + 280, y + 27), rid, lambda z=zone: self.pick_music(z),
                            lambda z=zone: self.clear_music(z), f"{music.label(zone)}: {shown}. {MUSIC_HINT}")
        for box, label, rid, fn, enabled, hint in (
                ((70, 650, 150, 684), "All Random", "random_music", self.random_music, not self.busy,
                 "Every zone Random: the songs trade places, drawn when the seed is built (the same seed draws the "
                 "same music)."),
                ((156, 650, 230, 684), "Original", "no_music", self.reset_music, not self.busy,
                 "Every zone keeps its own song."),
                ((236, 650, 292, 684), "\u25c0", "music_prev", lambda: self.turn_music(-1),
                 self.music_page > 0, "The previous zones."),
                ((298, 650, 354, 684), "\u25b6", "music_next", lambda: self.turn_music(1),
                 self.music_page < pages - 1, "The next zones."),
                ((430, 650, 496, 684), "Files\u2026", "import_music", lambda: self.import_music(False), not self.busy,
                 "Import your own songs: pick files (BWAV, WAV, MP3, OGG, FLAC, M4A, or N64 music packs .ootrs / "
                 ".mmrs / .zseq, which are played with your own Ocarina of Time / Majora's Mask ROM). They join the "
                 "list you pick a zone's song from."),
                ((502, 650, 568, 684), "Folder\u2026", "import_folder", lambda: self.import_music(True), not self.busy,
                 "Import every song of a folder (and its sub-folders), same formats as Files."),
                ((574, 650, 668, 684), "Songs folder", "songs_folder", self.open_songs_folder, True,
                 "Open the folder the imported songs are kept in.")):
            self._small_button(box, label, rid, fn, enabled, hint)
        self.text(385, 667, f"{self.music_page + 1} / {pages}", self.f_small, DIM, anchor="center")

    @staticmethod
    def _song_name(choice: str) -> str:
        """What a zone's choice is called in the Music tab."""
        if music.is_custom(choice):
            return "\u266a " + music.custom_name(choice)
        return music.label(choice) if choice in music.THEMES or choice in music.GROUPS else choice.capitalize()

    def open_songs_folder(self):
        folder = music.custom_dir()
        folder.mkdir(parents=True, exist_ok=True)
        open_path(folder)

    def import_music(self, folder: bool = False):
        """Songs from files or a folder: BWAV copied, audio files (WAV, MP3...) encoded, N64 music packs played with
        the player's own game ROM."""
        from tkinter import filedialog
        from . import bwav_encode, n64_to_bwav
        if self.busy:
            return
        if folder:
            picked = filedialog.askdirectory(parent=self.root, title="Import songs: a folder of songs")
            if not picked:
                return
            source = Path(picked)
            files = sorted(p for p in source.rglob("*") if p.suffix.lower() in SONG_TYPES(bwav_encode, n64_to_bwav))
        else:
            kinds = " ".join("*" + e for e in SONG_TYPES(bwav_encode, n64_to_bwav))
            picked = filedialog.askopenfilenames(parent=self.root, title="Import songs",
                                                 filetypes=[("Songs", kinds), ("All files", "*.*")])
            if not picked:
                return
            files = [Path(p) for p in picked]
            source = files[0].parent
        files = [p for p in files if p.suffix.lower() in SONG_TYPES(bwav_encode, n64_to_bwav)]
        if not files:
            self.log_line("No song of a known type there.\n")
            return
        roms = self._n64_roms(n64_to_bwav.games_needed([p for p in files if p.suffix.lower() in n64_to_bwav.EXTENSIONS]))
        self.busy = True
        self.status = ("Importing songs\u2026", AMBER_HI)
        threading.Thread(target=self._import_music, args=(source, files, roms), daemon=True).start()

    def _n64_roms(self, games: set) -> list[Path]:
        """The ROMs the N64 packs need: the saved ones, else asked once (Cancel: the built-in synthesiser plays)."""
        from tkinter import filedialog, messagebox
        from .. import n64rom
        roms = []
        for game, label, key in (("oot", "Ocarina of Time (NTSC-U 1.0, .z64)", "rom_oot"),
                                 ("mm", "Majora's Mask (NTSC-U 1.0, .z64)", "rom_mm")):
            if game not in games:
                continue
            saved = Path(self.cfg[key]) if self.cfg.get(key) else None
            if saved is None or not saved.is_file():
                if not messagebox.askyesno(
                        "Music packs", f"These songs are note sequences: they sound like the game with your own "
                        f"{label} ROM (it stays on your computer, nothing is copied).\n\nPick the ROM now? "
                        "No: a simple built-in synthesiser plays them.", parent=self.root):
                    continue
                picked = filedialog.askopenfilename(parent=self.root, title=f"{label} ROM",
                                                    filetypes=[("N64 ROM", "*.z64 *.n64 *.v64"), ("All files", "*.*")])
                if not picked:
                    continue
                try:
                    if n64rom.Rom(Path(picked)).game != game:
                        raise n64rom.RomError("that is another game's ROM")
                except Exception as exc:
                    messagebox.showerror("Music packs", f"{exc}", parent=self.root)
                    continue
                self.cfg[key] = picked
                self._save_cfg()
                saved = Path(picked)
            roms.append(saved)
        return roms

    def _import_music(self, source: Path, files: list[Path], roms: list[Path]):
        from ..formats import bwav
        from . import bwav_encode, n64_to_bwav
        target, done, bad, jingles = music.custom_dir(), 0, 0, 0
        for index, path in enumerate(files, 1):
            name = (path.relative_to(source) if path.is_relative_to(source) else Path(path.name)).with_suffix(".bwav")
            try:
                if path.suffix.lower() == ".bwav":
                    if len(bwav.parse(path.read_bytes()).channels) != 2:
                        raise ValueError("a stereo BWAV is needed")
                    (target / name).parent.mkdir(parents=True, exist_ok=True)
                    (target / name).write_bytes(path.read_bytes())
                elif path.suffix.lower() in n64_to_bwav.EXTENSIONS:
                    if n64_to_bwav.is_jingle(path):  # fanfares, ocarina-song jingles, sound effects: not songs
                        jingles += 1
                        continue
                    _, error = n64_to_bwav._convert((path, target / name, 300.0, False, roms, n64_to_bwav.n64synth.RELEASE_SCALE))
                    if error:
                        raise ValueError(error)
                else:
                    bwav_encode.convert(path, target / name)
                done += 1
            except Exception as exc:  # shown in the log, the import goes on
                bad += 1
                self.q.put(("log", f"{path.name}: not imported ({exc})\n"))
            if index % 5 == 0 or index == len(files):
                self.q.put(("log", f"Songs: {index} / {len(files)}\n"))
                self.q.put(("status", f"Importing songs\u2026 {index} / {len(files)}"))
        self.q.put(("log", f"Imported {done} song(s) from {source}" + (f", {bad} skipped" if bad else "") +
                    (f", {jingles} fanfare(s) / sound effect(s) left out (not songs)" if jingles else "") + ".\n"))
        self.q.put(("imported", done))

    # ---- sounds tab -----------------------------------------------------------------------------------------
    def _sound_name(self, choice: str) -> str:
        if sounds.is_custom(choice):
            return "\u266a " + choice[len(sounds.CUSTOM):].rsplit(".", 1)[0]
        return sounds.label(choice) if choice in sounds.sounds() else choice.capitalize()

    def _sounds_page(self):
        """The sounds of ootrr.sounds, two columns: the sound's name, then what plays in its place."""
        keys = list(sounds.sounds())
        rows = (len(keys) + 1) // 2
        for i, key in enumerate(keys):
            column, row = divmod(i, rows)
            x, y = 60 + column * 290, ROW_Y - 4 + row * 31
            rid = f"sound:{key}"
            choice = self.sounds.get(key)
            self.rect(x, y, x + 150, y + 27, fill=CELL, outline=CELL_EDGE)
            self.text(x + 8, y + 14, self._fit(self.f_small, sounds.label(key), 136), self.f_small, CREAM)
            self.rect(x + 150, y, x + 280, y + 27, fill=TRACK, outline=TRACK_EDGE)
            if choice == sounds.RANDOM:
                self.text(x + 215, y + 14, "Random", self.f_small, AMBER_HI, anchor="center")
            elif choice:
                self.text(x + 215, y + 14, self._fit(self.f_small, self._sound_name(choice), 118), self.f_small,
                          CREAM, anchor="center")
            else:
                self.text(x + 215, y + 14, "Default", self.f_small, DIM, anchor="center")
            if self.hover == rid:
                self.focus_ring(x, y, x + 280, y + 27)
            shown = self._sound_name(choice) if choice else "its own sound"
            self.add_region((x, y, x + 280, y + 27), rid, lambda k=key: self.pick_sound(k),
                            lambda k=key: self.clear_sound(k),
                            f"{sounds.label(key)} ({sounds.categories()[sounds.sounds()[key]['category']]}): {shown}. "
                            f"{SOUNDS_HINT}")
        for box, label, rid, fn, enabled, hint in (
                ((70, 650, 150, 684), "All Random", "random_sounds", self.random_sounds, not self.busy,
                 "Every sound Random: it plays another sound of its own category, drawn when the seed is built."),
                ((156, 650, 230, 684), "Default", "no_sounds", self.reset_sounds, not self.busy,
                 "Every sound is the game's own."),
                ((430, 650, 520, 684), "Files\u2026", "import_sounds", self.import_sounds, not self.busy,
                 "Add your own sounds (WAV, MP3, OGG, FLAC, M4A or BWAV files). They join the list you pick from."),
                ((526, 650, 640, 684), "Sounds folder", "sounds_folder", self.open_sounds_folder, True,
                 "Open the folder your own sounds are kept in.")):
            self._small_button(box, label, rid, fn, enabled, hint)

    def open_sounds_folder(self):
        folder = sounds.custom_dir()
        folder.mkdir(parents=True, exist_ok=True)
        open_path(folder)

    def import_sounds(self):
        """Copies the picked sound files into the sounds folder (they are encoded when a seed is built)."""
        from tkinter import filedialog
        if self.busy:
            return
        kinds = " ".join("*" + e for e in (".bwav", *sounds.audio.EXTENSIONS))
        picked = filedialog.askopenfilenames(parent=self.root, title="Add sounds",
                                             filetypes=[("Sounds", kinds), ("All files", "*.*")])
        if not picked:
            return
        folder = sounds.custom_dir()
        folder.mkdir(parents=True, exist_ok=True)
        done = 0
        for path in map(Path, picked):
            try:
                shutil.copyfile(path, folder / path.name)
                done += 1
            except OSError as exc:
                self.log_line(f"{path.name}: not added ({exc})\n")
        self.log_line(f"Added {done} sound(s) to {folder}.\n")
        self.draw()

    def pick_sound(self, key: str):
        """Left click: a window lists Default, Random, Disabled, every sound and the player's own files."""
        if self.busy:
            return
        files = sounds.custom_files()
        keys = [k for k in sounds.sounds() if k != key]
        names = ["Default", "Random", "Disabled"] + [sounds.label(k) for k in keys] + [f"\u266a  {self._sound_name(f)}" for f in files]
        values = [None, sounds.RANDOM, sounds.DISABLED] + keys + files
        current = self.sounds.get(key)
        win = tk.Toplevel(self.root)
        win.title(f"Sound: {sounds.label(key)}")
        win.configure(bg=hexc(BG_TOP))
        win.transient(self.root)
        win.resizable(False, False)
        box = tk.Listbox(win, bg=TRACK, fg=CREAM, selectbackground=AMBER, selectforeground="#ffffff", relief="flat",
                         bd=0, highlightthickness=0, activestyle="none", font=("Segoe UI", 11), height=18, width=34,
                         exportselection=False)
        scroll = ttk.Scrollbar(win, orient="vertical", command=box.yview, style="Rune.Vertical.TScrollbar")
        box.configure(yscrollcommand=scroll.set)
        box.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scroll.pack(side="right", fill="y", pady=8, padx=(0, 4))
        for name in names:
            box.insert("end", name)
        at = values.index(current) if current in values else 0
        box.selection_set(at)
        box.see(at)
        box.focus_set()

        def choose(_event=None):
            picked = box.curselection()
            if picked:
                value = values[picked[0]]
                if value is None:
                    self.sounds.pop(key, None)
                else:
                    self.sounds[key] = value
                self._save_cfg()
            win.destroy()
            self.draw()
        box.bind("<Double-Button-1>", choose)
        box.bind("<Return>", choose)
        win.bind("<Escape>", lambda e: win.destroy())
        self.root.update_idletasks()
        win.geometry(f"+{self.root.winfo_rootx() + int(120 * self.S)}+{self.root.winfo_rooty() + int(130 * self.S)}")
        win.grab_set()

    def clear_sound(self, key: str):
        """Right click: Default becomes Random, anything else becomes Default."""
        if self.busy:
            return
        if key in self.sounds:
            del self.sounds[key]
        else:
            self.sounds[key] = sounds.RANDOM
        self._save_cfg()

    def random_sounds(self):
        self.sounds = {key: sounds.RANDOM for key in sounds.sounds()}
        self._save_cfg()

    def reset_sounds(self):
        self.sounds = {}
        self._save_cfg()

    def turn_music(self, d: int):
        self.music_page = max(0, self.music_page + d)

    def pick_music(self, zone: str):
        """Left click: a window lists Original, Random and every zone; the zone's song is the one picked."""
        if self.busy:
            return
        songs = music.custom_songs()
        names = ["Original", "Random"] + [music.label(t) for t in music.ZONES] + \
                [f"\u266a  {music.custom_name(s)}" for s in songs]
        values = [None, music.RANDOM] + list(music.ZONES) + songs
        if zone == music.BATTLE:  # no battle music at all
            names.insert(2, "Off (keep the area's music)")
            values.insert(2, music.OFF)
        current = self.music.get(zone)
        win = tk.Toplevel(self.root)
        win.title(f"Song of {music.label(zone)}")
        win.configure(bg=hexc(BG_TOP))
        win.transient(self.root)
        win.resizable(False, False)
        box = tk.Listbox(win, bg=TRACK, fg=CREAM, selectbackground=AMBER, selectforeground="#ffffff", relief="flat",
                         bd=0, highlightthickness=0, activestyle="none", font=("Segoe UI", 11), height=18, width=34,
                         exportselection=False)
        scroll = ttk.Scrollbar(win, orient="vertical", command=box.yview, style="Rune.Vertical.TScrollbar")
        box.configure(yscrollcommand=scroll.set)
        box.pack(side="left", fill="both", expand=True, padx=(8, 0), pady=8)
        scroll.pack(side="right", fill="y", pady=8, padx=(0, 4))
        for name in names:
            box.insert("end", name)
        at = values.index(current) if current in values else 0
        box.selection_set(at)
        box.see(at)
        box.focus_set()

        def choose(_event=None):
            picked = box.curselection()
            if picked:
                value = values[picked[0]]
                if value is None or value == zone:  # Original (or its own song)
                    self.music.pop(zone, None)
                else:
                    self.music[zone] = value
                self._save_cfg()
            win.destroy()
            self.draw()
        box.bind("<Double-Button-1>", choose)
        box.bind("<Return>", choose)
        win.bind("<Escape>", lambda e: win.destroy())
        self.root.update_idletasks()
        win.geometry(f"+{self.root.winfo_rootx() + int(120 * self.S)}+{self.root.winfo_rooty() + int(130 * self.S)}")
        win.grab_set()

    def clear_music(self, zone: str):
        """Right click: Original becomes Random, anything else becomes Original."""
        if self.busy:
            return
        if zone in self.music:
            del self.music[zone]
        else:
            self.music[zone] = music.RANDOM
        self._save_cfg()

    def random_music(self):
        off = {zone: c for zone, c in self.music.items() if c == music.OFF}  # not a song: All Random keeps it
        self.music = {zone: music.RANDOM for zone in music.ZONES} | off
        self._save_cfg()

    def reset_music(self):
        self.music = {}
        self._save_cfg()

    # ---- chests tab -----------------------------------------------------------------------------------------
    def _chests_page(self):
        """The setting, the two colours of each chest and a picture of the five chests."""
        on = self.values["chest_appearance"] == "contents"
        x0, _, x1, _ = self._cell_row(244, settings_ui.title("chest_appearance"), "chest_looks", h=36)
        mid = (x0 + x1) / 2
        for value, sx0, sx1, label in (("contents", x0 + 4, mid, "On"), ("vanilla", mid, x1 - 4, "Off")):
            active = self.values["chest_appearance"] == value
            rid = f"chest_looks:{value}"
            if active:
                self.rect(sx0 + 1, 248, sx1 - 1, 276, fill=AMBER, outline=AMBER_LO)
            self.text((sx0 + sx1) / 2, 262, label, self.f_row, "#ffffff" if active else FAINT, anchor="center")
            if self.hover == rid:
                self.focus_ring(sx0 + 1, 248, sx1 - 1, 276)
            self.add_region((sx0, 244, sx1, 280), rid, lambda v=value: self.set_chest_looks(v), None,
                            settings_ui.caption("chest_appearance"))
        self.text(385, 296, "Wood", self.f_small, DIM, anchor="center")
        self.text(520, 296, "Straps", self.f_small, DIM, anchor="center")
        for i, (look, name) in enumerate(chests.COLOURED.items()):
            y = 308 + i * 35
            self.rect(70, y, 320, y + 30, fill=CELL, outline=CELL_EDGE)
            self.text(82, y + 15, f"{name} chest", self.f_small, CREAM)
            for surface, sx in (("wood", 325), ("straps", 460)):
                self._chest_swatch(sx, y, look, surface)
        self.rect(CHEST_PREVIEW[0], CHEST_PREVIEW[1], CHEST_PREVIEW[2], CHEST_PREVIEW[3], fill=TRACK,
                  outline=TRACK_EDGE)
        self._chest_picture()
        self._small_button((70, 650, 250, 684), "Default colours", "chest_colours", self.reset_chest_colours,
                           not self.busy, "Give every chest its default colours back.")

    def _chest_swatch(self, x, y, look, surface):
        part = chests.colour_part(look, surface)
        rid = f"colour:{part}"
        value = self.colours.get(part)
        shown = value
        if not value:  # the default: the look's colour, or the game's
            default = chests.SKINS[look].wood if surface == "wood" else chests.SKINS[look].metal
            shown = "#%02x%02x%02x" % default if default else None
        self.rect(x, y, x + 120, y + 30, fill=TRACK, outline=TRACK_EDGE)
        if value == cosmetics.RANDOM:
            self.text(x + 60, y + 15, "Random", self.f_small, AMBER_HI, anchor="center")
        elif shown:
            self.rect(x + 6, y + 4, x + 114, y + 26, fill=shown, outline=CELL_EDGE)
        else:
            self.text(x + 60, y + 15, "Original", self.f_small, DIM, anchor="center")
        if self.hover == rid:
            self.focus_ring(x, y, x + 120, y + 30)
        self.add_region((x, y, x + 120, y + 30), rid, lambda: self.pick_colour(part),
                        lambda: self.clear_colour(part), f"{cosmetics.PARTS[part].label}. {CHESTS_HINT}")

    # ---- Breakables pages: the settings, then the colours of each object ----------------------------------------
    def turn_breakables(self, d: int):
        self.breakable_page = max(0, min(len(pot_tint.OBJECTS) + 1, self.breakable_page + d))

    def _breakable_pager(self):
        for box, label, rid, d, enabled, hint in (
                ((330, 650, 386, 684), "\u25c0", "breakable_prev", -1, self.breakable_page > 0, "The previous page."),
                ((452, 650, 508, 684), "\u25b6", "breakable_next", 1, self.breakable_page < len(pot_tint.OBJECTS) + 1,
                 "The next page: more breakables, then the colours of each object.")):
            self._small_button(box, label, rid, lambda d=d: self.turn_breakables(d), enabled, hint)
        self.text(419, 667, f"{self.breakable_page + 1} / {len(pot_tint.OBJECTS) + 2}", self.f_small, DIM,
                  anchor="center")

    def _breakable_colours(self):
        obj = list(pot_tint.OBJECTS)[self.breakable_page - 2]
        yellow = bool(self.values["unchecked_tint"])
        self._cell_row(244, "Colours", "breakable_object", h=36)
        self.text(460, 262, pot_tint.OBJECTS[obj][0], self.f_row, CREAM, anchor="center")
        for i, (look, name) in enumerate(pot_tint.COLOURED.items()):
            y = 292 + i * 32
            part = pot_tint.colour_part(obj, look)
            rid = f"colour:{part}"
            value = self.colours.get(part)
            self.rect(70, y, 320, y + 28, fill=CELL, outline=CELL_EDGE)
            self.text(82, y + 14, name, self.f_small, CREAM)
            self.rect(325, y, 580, y + 28, fill=TRACK, outline=TRACK_EDGE)
            default = pot_tint.default_colour(look)
            if default is None and yellow:
                default = tuple(c >> 8 for c in pot_tint.YELLOW)
            shown = value or ("#%02x%02x%02x" % default if default else None)
            if value == cosmetics.RANDOM:
                self.text(452, y + 14, "Random", self.f_small, AMBER_HI, anchor="center")
            elif shown:
                self.rect(331, y + 4, 574, y + 24, fill=shown, outline=CELL_EDGE)
            else:
                self.text(452, y + 14, "Original", self.f_small, DIM, anchor="center")
            if self.hover == rid:
                self.focus_ring(325, y, 580, y + 28)
            self.add_region((70, y, 580, y + 28), rid, lambda p=part: self.pick_colour(p),
                            lambda p=part: self.clear_colour(p), f"{cosmetics.PARTS[part].label}. {BREAKABLES_HINT}")
        self.rect(*BREAKABLE_PREVIEW, fill=TRACK, outline=TRACK_EDGE)
        self._breakable_picture(obj)
        self._small_button((70, 650, 250, 684), "Default colours", "breakable_colours",
                           lambda: self.reset_breakable_colours(obj), not self.busy,
                           f"Give the {pot_tint.OBJECTS[obj][0].lower()} their default colours back.")

    def _breakable_picture(self, obj: str):
        """The picture of the object in the chosen colours, rendered in a thread when they change."""
        x0, y0, x1, y1 = BREAKABLE_PREVIEW
        key = (obj, bool(self.values["unchecked_tint"]), tuple(sorted(
            (part, v) for part, v in self.colours.items()
            if part.startswith(f"breakable_{obj}_") and v != cosmetics.RANDOM)))
        if not self._pots_working and key != self._pots_shown:
            self._pots_working = True
            size = (int((x1 - x0) * self.S), int((y1 - y0) * self.S))
            threading.Thread(target=self._render_pots, args=(self._romfs(), key, size), daemon=True).start()
        if self._pots_image is not None and self._pots_shown and self._pots_shown[0] == obj:
            self.c.create_image(*self.p(x0, y0), image=self._pots_image, anchor="nw", tags="dyn")
        else:
            message = self._pots_message if self._pots_shown and self._pots_shown[0] == obj else "Drawing\u2026"
            self.text((x0 + x1) / 2, (y0 + y1) / 2, message, self.f_small, DIM, anchor="center", width=x1 - x0 - 20)

    def _render_pots(self, romfs, key, size):
        try:
            if romfs is None:
                raise FileNotFoundError("Pick Longshot (or a RomFS) to see the preview.")
            from ..formats.zs import ZsCodec
            from ..longshot_profile import resolve_romfs
            from ..preview3d import ppm
            if self._pots_preview is None or self._pots_preview[0] != romfs:
                folder = resolve_romfs(romfs, log=lambda _line: None)
                self._pots_preview = (romfs, pot_tint.Preview(folder, ZsCodec(folder)))
            obj, yellow, chosen = key
            colours = cosmetics.parse([f"{part}={value}" for part, value in chosen])
            image = self._pots_preview[1].render(obj, colours, yellow, *size)
            background = tuple(int(TRACK[i:i + 2], 16) for i in (1, 3, 5))
            self.q.put(("pots", (key, ppm(image, background), None)))
        except Exception as error:  # shown in place of the picture: the app keeps working
            self.q.put(("pots", (key, None, f"No preview: {error}")))

    def reset_breakable_colours(self, obj: str):
        self.colours = {part: v for part, v in self.colours.items() if not part.startswith(f"breakable_{obj}_")}
        self._save_cfg()

    def set_chest_looks(self, value: str):
        if self.busy:
            return
        self.values["chest_appearance"] = value
        self.preset = "Custom"
        self._save_cfg()

    def reset_chest_colours(self):
        self.colours = {part: v for part, v in self.colours.items() if not cosmetics.PARTS[part].chest}
        self._save_cfg()

    def _chest_picture(self):
        """The picture of the chests with the chosen colours, rendered in a thread when they change."""
        x0, y0, x1, y1 = CHEST_PREVIEW
        key = tuple(sorted((part, v) for part, v in self.colours.items()
                           if cosmetics.PARTS[part].chest and v != cosmetics.RANDOM))
        romfs = self._romfs()
        if key != self._chest_wanted:
            self._chest_wanted = key
        if not self._chest_working and self._chest_wanted != self._chest_shown:
            self._chest_working = True
            size = (int((x1 - x0) * self.S), int((y1 - y0) * self.S))
            threading.Thread(target=self._render_chests, args=(romfs, self._chest_wanted, size), daemon=True).start()
        if self._chest_image is not None:
            self.c.create_image(*self.p(x0, y0), image=self._chest_image, anchor="nw", tags="dyn")
        else:
            self.text((x0 + x1) / 2, (y0 + y1) / 2, self._chest_message, self.f_small, DIM, anchor="center",
                      width=x1 - x0 - 20)

    def _render_chests(self, romfs, key, size):
        try:
            if romfs is None:
                raise FileNotFoundError("Pick Longshot (or a RomFS) to see the chests.")
            from ..formats.zs import ZsCodec
            from ..longshot_profile import resolve_romfs
            from ..preview3d import ppm
            if self._chest_preview is None or self._chest_preview[0] != romfs:
                folder = resolve_romfs(romfs, log=lambda _line: None)
                self._chest_preview = (romfs, chests.Preview(folder, ZsCodec(folder)))
            colours = cosmetics.parse([f"{part}={value}" for part, value in key])
            image = self._chest_preview[1].render(colours, *size)
            background = tuple(int(TRACK[i:i + 2], 16) for i in (1, 3, 5))
            self.q.put(("chests", (key, ppm(image, background), None)))
        except Exception as error:  # shown in place of the picture: the app keeps working
            self.q.put(("chests", (key, None, f"No preview: {error}")))

    def pick_colour(self, part: str):
        from tkinter import colorchooser
        if self.busy:
            return
        picked = colorchooser.askcolor(color=self.colours.get(part), title=cosmetics.PARTS[part].label,
                                       parent=self.root)[1]
        if picked:
            self.colours[part] = picked.upper()
            self._save_cfg()

    def clear_colour(self, part: str):
        """Right-click: a colour (or the original one) becomes Random, Random becomes the original colour."""
        if self.busy:
            return
        if self.colours.get(part) == cosmetics.RANDOM:
            del self.colours[part]
        else:
            self.colours[part] = cosmetics.RANDOM
        self._save_cfg()

    def random_colours(self):
        self.colours.update({part: cosmetics.RANDOM for part, info in cosmetics.PARTS.items()
                             if not (info.chest or info.breakable)})
        self._save_cfg()

    def save_colours(self):
        from tkinter import filedialog
        if self.busy:
            return
        COLOURS_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(parent=self.root, title="Save the colours", initialdir=str(COLOURS_DIR),
                                            defaultextension=".json", filetypes=[("OoTRR colours", "*.json")])
        if path:
            Path(path).write_text(json.dumps({"ootrr_colours": 1, "colours": self.colours}, indent=2),
                                  encoding="utf-8")
            self.log_line(f"Colours saved: {path}\n")

    def load_colours(self):
        from tkinter import filedialog, messagebox
        if self.busy:
            return
        COLOURS_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.askopenfilename(parent=self.root, title="Load colours", initialdir=str(COLOURS_DIR),
                                          filetypes=[("OoTRR colours", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            colours = read_colours(Path(path))
        except (OSError, ValueError) as exc:
            messagebox.showerror("Load colours", f"This file holds no OoTRR colours:\n{exc}", parent=self.root)
            return
        self.colours = colours
        self._save_cfg()

    def reset_colours(self):
        self.colours = {}
        self._save_cfg()

    # ---- screen ---------------------------------------------------------------------------------------------
    def draw(self):
        self.c.delete("dyn")
        self.regions = []
        self._banner()
        self._tabs()
        self._left_panel()
        self._right_column()
        self._race_buttons()

    def _banner(self):
        self.rect(0, 0, W, 62, fill=BANNER)
        self.rect(0, 40, W, 62, fill=BANNER_LO)
        self.rect(0, 58, W, 62, fill=BANNER_EDGE)
        for x in range(30, W, 120):  # faint embossed knots, like the carved banner
            self.oval(x, 8, x + 70, 44, outline="#7b5a30")
            self.oval(x + 20, 14, x + 50, 38, outline="#73532d")
        self.rect(0, 0, W, 62, outline="")
        self.text(W / 2 + 1, 33, "Ocarina of Time Randomizer", self.f_title, "#2b1c0a", anchor="center")
        self.text(W / 2, 31, "Ocarina of Time Randomizer", self.f_title, "#fff3d6", anchor="center")
        self.text(28, 31, TARGETS[self.target], self.f_small, "#e7cfa0", anchor="w")
        self._small_button((112, 18, 222, 44), "What's new", "whatsnew", self.open_whats_new, True,
                           "What changed in the last 5 versions of OoTRR.")
        self._small_button((230, 18, 340, 44), "APWorld", "apworld", self.start_apworld_update, not self.busy,
                           "Download the latest OoTRR Archipelago world (.apworld) from GitHub into Archipelago's "
                           "custom_worlds folder. Close Archipelago's Launcher first.")
        if not self.new_release:
            self.text(W - 28, 31, f"OoTRR v{__version__}", self.f_small, "#e7cfa0", anchor="e")
            return
        tag = self.new_release["tag"]
        if updates.packaged_file():
            label, what = f"Update to {tag}", "Click to download it and restart the app. Your options are kept."
        else:
            label, what = f"Update available: {tag}", "Open the release page."
        self._small_button((W - 270, 18, W - 28, 44), label, "update", self.start_update, not self.busy,
                           f"{self.new_release['name']} is out (this app is v{__version__}). {what} Racers must all "
                           "use the same version.")

    def _tabs(self):
        """One tab per setting category, then the starting items."""
        count = len(self._chosen())
        labels = list(TABS)
        if count:
            labels[ITEMS_TAB] = f"{TABS[ITEMS_TAB]} ({count})"
        if self._chosen_tricks():
            labels[TRICKS_TAB] = f"{TABS[TRICKS_TAB]} ({len(self._chosen_tricks())})"
        widths = [self.width_of(self.f_tab, label) for label in labels]
        pad = (1140 - 40 - 4 * (len(TABS) - 1) - sum(widths)) / len(TABS)
        x1 = 36
        for i, name in enumerate(TABS):
            x0, x1 = x1 + 4, x1 + 4 + widths[i] + pad
            rid = f"tab:{i}"
            on, hot = self.page == i, self.hover == rid
            self.rect(x0, 70, x1, 104, fill=AMBER if on else (CELL_HI if hot else CELL),
                      outline=AMBER_LO if on else CELL_EDGE)
            if on:
                self.line(x0 + 1, 71, x1 - 1, 71, fill=AMBER_HI)
            self.text((x0 + x1) / 2, 87, labels[i], self.f_tab, "#ffffff" if on else CREAM, anchor="center")
            if hot:
                self.focus_ring(x0, 70, x1, 104)
            hint = {ITEMS_TAB: ITEMS_HINT, COLOURS_TAB: COLOURS_HINT, CHESTS_TAB: CHESTS_HINT, MUSIC_TAB: MUSIC_HINT,
                    SOUNDS_TAB: SOUNDS_HINT, TRICKS_TAB: TRICKS_HINT}.get(i, f"Show the {name} options.")
            self.add_region((x0, 70, x1, 104), rid, lambda k=i: self.show_tab(k), None, hint)

    def _cell_row(self, y, label, rid, h=40, x0=70, x1=620, split=300):
        """Bronze label cell + value cell frame. Returns the value cell box."""
        self.rect(x0, y, split, y + h, fill=CELL, outline=CELL_EDGE)
        self.rect(split, y, x1, y + h, fill=TRACK, outline=TRACK_EDGE)
        self.text(x0 + 24, y + h / 2, label, self.f_row, CREAM)
        return (split, y, x1, y + h)

    def _left_panel(self):
        self.rect(40, 112, 650, 700, fill=PANEL, outline="")
        self.rect(40, 112, 50, 700, fill=PANEL_SIDE)
        self.rect(640, 112, 650, 700, fill=PANEL_SIDE)
        self.rect(40, 112, 650, 700, outline=PANEL_EDGE)

        # seed row: entry on a dark track, eye and dice at the end
        focus = self.root.focus_get() is self.entry
        y = 126
        cell = self._cell_row(y, "Seed", "seed")
        if focus:
            self.focus_ring(*cell)
        self.rect(cell[0], cell[1], cell[2], cell[3], outline=TRACK_EDGE if not focus else "")
        hot = self.hover == "dice"
        dx0 = cell[2] - 46
        self.rect(dx0, y + 4, cell[2] - 4, y + 36, fill=AMBER_HI if hot else AMBER, outline=AMBER_LO)
        for ox, oy in ((-6, -6), (6, 6), (0, 0), (-6, 6), (6, -6)):
            self.oval(dx0 + 21 + ox - 2, y + 20 + oy - 2, dx0 + 21 + ox + 2, y + 20 + oy + 2, fill="#fff7e2", outline="")
        self.add_region((dx0, y + 4, cell[2] - 4, y + 36), "dice", self.roll, None,
                        "Roll a random seed. Leave the field empty for a random one; any number or word works.")
        self._eye_button(dx0 - 46, y)

        # preset row: three segments
        y = 174
        cell = self._cell_row(y, "Preset", "preset")
        names = list(PRESETS)
        seg = (cell[2] - cell[0] - 8) / 3
        for i, name in enumerate(names):
            sx0 = cell[0] + 4 + i * seg
            on = self.preset == name
            rid = f"preset:{name}"
            if on:
                self.rect(sx0 + 1, y + 4, sx0 + seg - 1, y + 36, fill=AMBER, outline=AMBER_LO)
                self.line(sx0 + 2, y + 5, sx0 + seg - 2, y + 5, fill=AMBER_HI)
            self.text(sx0 + seg / 2, y + 20, name, self.f_row, "#ffffff" if on else FAINT, anchor="center")
            self.add_region((sx0, y, sx0 + seg, y + 40), rid, lambda n=name: self.apply_preset(n), None,
                            PRESET_HINTS[name])
            if self.hover == rid:
                self.focus_ring(sx0 + 1, y + 4, sx0 + seg - 1, y + 36)

        self.swirl(345, 230)

        items = self.page in (ITEMS_TAB, TRICKS_TAB)
        self.c.itemconfigure("items_w", state="normal" if items else "hidden")
        if items:
            self._items_page()
            return
        if self.page == COLOURS_TAB:
            self._colours_page()
            return
        if self.page == CHESTS_TAB:
            self._chests_page()
            return
        if self.page == MUSIC_TAB:
            self._music_page()
            return
        if self.page == SOUNDS_TAB:
            self._sounds_page()
            return
        defaults = settings_ui.defaults()
        names = PAGES[self.page][1]
        if PAGES[self.page][0] == "Breakables":
            self._breakable_pager()
            if self.breakable_page > 1:
                self._breakable_colours()
                return
            first = settings_ui.SHEETS["Breakables"]
            names = names[first:] if self.breakable_page else names[:first]
        for i, name in enumerate(names):
            self._rune_row(ROW_Y + i * ROW_STEP, name, defaults)
        if PAGES[self.page][0] == "Breakables":  # its pager takes the swirl's place
            self.text(345, ROW_Y + len(names) * ROW_STEP + 30, BREAKABLES_WARNING, self.f_small, RED,
                      anchor="center", width=540)
        else:
            self.swirl(345, 660)

    def _eye_button(self, x0, y):
        """Hides the seed like a password."""
        hot = self.hover == "eye"
        self.rect(x0, y + 4, x0 + 42, y + 36, fill=CELL_HI if hot else CELL, outline=CELL_EDGE)
        cx, cy = x0 + 21, y + 20
        col = DIM if self.hide_seed else CREAM
        self.line(cx - 12, cy, cx - 6, cy - 7, cx + 6, cy - 7, cx + 12, cy, cx + 6, cy + 7, cx - 6, cy + 7,
                  cx - 12, cy, fill=col, w=2, smooth=True)
        self.oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=col, outline="")
        if self.hide_seed:
            self.line(cx - 10, cy + 10, cx + 10, cy - 10, fill=AMBER_HI, w=2)
        if hot:
            self.focus_ring(x0, y + 4, x0 + 42, y + 36)
        self.add_region((x0, y + 4, x0 + 42, y + 36), "eye", self.toggle_seed, None,
                        "Show the seed number." if self.hide_seed else
                        "Hide the seed number like a password (in its field and in the log).")

    def _items_page(self):
        """Search field, available items or tricks and chosen ones (the real widgets sit on these frames)."""
        tricks = self.page == TRICKS_TAB
        if tricks:
            self._fill_available()  # an added trick leaves this list, presets and pasted strings bring it back
        self._fill_selected()
        self._cell_row(244, "Search", "search", split=200)
        self.text(70, 308, "Available tricks" if tricks else "Available items", self.f_row, DIM)
        chosen = "Allowed tricks" if tricks else "Starting items"
        self.text(350, 308, f"{chosen} ({len(self._listed())})", self.f_row, DIM)
        for x in (70, 350):
            self.rect(x, 324, x + 270, 636, fill=TRACK, outline=TRACK_EDGE)
        free = not self.busy
        for box, label, rid, fn, hint in (
                ((70, 650, 340, 684), "Add  \u2192", "add", self.add_items, "Add the selected tricks." if tricks else "Add the selected items."),
                ((350, 650, 480, 684), "\u2190  Remove", "remove", self.remove_items, "Remove the selected tricks." if tricks else "Remove the selected items."),
                ((490, 650, 620, 684), "Clear All", "clear", lambda: self._set_chosen([]),
                 "Allow no trick." if tricks else "Start with no extra item.")):
            self._small_button(box, label, rid, fn, free, hint)

    def _rune_row(self, y, name, defaults):
        label = settings_ui.title(name)
        disabled = not settings_ui.enabled(name, self.values)
        rid = f"rune:{name}"
        hot = self.hover == rid and not disabled
        cell = self._cell_row(y, label, rid)
        hint = settings_ui.caption(name)
        if self.values[name] != defaults[name] and not disabled:  # lit diamond = differs from the default
            self.poly(78, y + 20, 83, y + 15, 88, y + 20, 83, y + 25, fill=AMBER, outline="")
        if disabled:
            self.text(460, y + 20, "—", self.f_row, FAINT, anchor="center")
            self.text(79, y + 20, "", self.f_row, FAINT)
            return
        x0, _, x1, _ = cell
        val = self.values[name]
        default, allowed, _ = settings_mod.SETTINGS[name]
        if allowed is bool:
            mid = (x0 + x1) / 2
            for on_side, sx0, sx1, lab in ((True, x0 + 4, mid, "On"), (False, mid, x1 - 4, "Off")):
                active = val is on_side
                if active:
                    self.rect(sx0, y + 4, sx1, y + 36, fill=AMBER, outline=AMBER_LO)
                    self.line(sx0 + 1, y + 5, sx1 - 1, y + 5, fill=AMBER_HI)
                self.text((sx0 + sx1) / 2, y + 20, lab, self.f_row, "#ffffff" if active else FAINT, anchor="center")
            self.add_region((70, y, x1, y + 40), rid, lambda n=name: self.step(n, 1), lambda n=name: self.step(n, -1), hint)
        else:
            if allowed is int:
                lo, hi = settings_ui.int_range(name, self.values)
                first, last = val <= lo, val >= hi
            else:
                idx = allowed.index(val)
                first, last = idx == 0, idx == len(allowed) - 1
            self.rect(x0 + 4, y + 4, x1 - 4, y + 36, fill=AMBER, outline=AMBER_LO)
            self.line(x0 + 5, y + 5, x1 - 5, y + 5, fill=AMBER_HI)
            self.text((x0 + x1) / 2, y + 20, pretty(name, val), self.f_row, "#ffffff", anchor="center")
            if not last:
                self.poly(x1 - 18, y + 13, x1 - 18, y + 27, x1 - 11, y + 20, fill="#fff7e2")
            if not first:
                self.poly(x0 + 18, y + 13, x0 + 18, y + 27, x0 + 11, y + 20, fill="#fff7e2")
            mid = (x0 + x1) / 2
            self.add_region((70, y, mid, y + 40), rid, lambda n=name: self.step(n, -1), lambda n=name: self.step(n, 1), hint)
            self.add_region((mid, y, x1, y + 40), rid, lambda n=name: self.step(n, 1), lambda n=name: self.step(n, -1), hint)
        if hot:
            self.focus_ring(x0 + 4, y + 4, x1 - 4, y + 36)

    def _box(self, x0, y0, x1, y1):
        self.rect(x0, y0, x1, y1, fill=BOX, outline=BOX_EDGE)

    def _right_column(self):
        # target card: Longshot / Eden selector, game and RomFS folders
        self._box(690, 112, 1140, 230)
        self.text(708, 130, "Target", self.f_small, DIM)
        seg_x0, seg_x1 = 776, 1124
        seg = (seg_x1 - seg_x0) / len(TARGETS)
        for i, (key, name) in enumerate(TARGETS.items()):
            sx0 = seg_x0 + i * seg
            on = self.target == key
            rid = f"target:{key}"
            self.rect(sx0 + 1, 118, sx0 + seg - 1, 142, fill=AMBER if on else TRACK,
                      outline=AMBER_LO if on else TRACK_EDGE)
            self.text(sx0 + seg / 2, 130, name, self.f_small, "#ffffff" if on else DIM, anchor="center")
            if self.hover == rid:
                self.focus_ring(sx0 + 1, 118, sx0 + seg - 1, 142)
            hint = ("Build the mod from Longshot's own RomFS and write it to Longshot's mods folder."
                    if key == "longshot" else
                    "Build the mod from the extracted update RomFS and install it in the emulator "
                    f"(load/{TITLE_ID}/{MOD_NAME}). Disable any other OoTRR mod there (e.g. OoTRR-menu).")
            self.add_region((sx0, 116, sx0 + seg, 144), rid, lambda k=key: self.set_target(k), None, hint)
        ok = self._game_ok()
        romfs = self._romfs()
        rom_ok = romfs is not None and valid_romfs(romfs)
        game_dir = self.longshot if self.target == "longshot" else self.emu_dir
        y = 156
        for label, path, good in (("Game" if self.target == "longshot" else "Emulator", game_dir, ok),
                                  ("RomFS", romfs, rom_ok)):
            self.text(708, y, label, self.f_small, DIM)
            self.oval(770, y - 4, 778, y + 4, fill=AMBER if good else RED, outline="")
            shown = "not found" if path is None else str(path).replace(str(Path.home()), "~")
            if label == "Game" and ok:
                version = self._version()
                shown = self._short(shown, 36 - len(version)) + f"  ({version})"
            else:
                shown = self._short(shown, 38)
            self.text(786, y, shown, self.f_small, CREAM if good else RED)
            y += 20
        bw = 134
        if self.target == "longshot":
            buttons = (("Game Folder", "pick_game", self.pick_game, True,
                        "Choose the Longshot profile folder (Longshot 4: %LOCALAPPDATA%\\Longshot\\data\\profiles\\default; "
                        "Longshot 3: the version folder with the Longshot executable)."),
                       ("RomFS", "pick_romfs", self.pick_romfs, True,
                        "RomFS used to build the mod. Defaults to the game Longshot plays (its files are read from the "
                        ".nup the first time, about 200 MB)."),
                       ("Mods Folder", "modsdir", self.open_mods, ok, "Open Longshot's mods folder."))
        else:
            buttons = (("Emulator Folder", "pick_game", self.pick_game, True,
                        "Choose the emulator's data folder, the one with load/ (e.g. %APPDATA%\\eden or "
                        "%APPDATA%\\fritchii)."),
                       ("RomFS", "pick_romfs", self.pick_romfs, True,
                        "RomFS of the extracted update (.../updates/<version>/romfs), used to build the mod."),
                       ("Mods Folder", "modsdir", self.open_mods, ok,
                        f"Open the emulator's mods folder for the game (load/{TITLE_ID})."))
        for i, (lab, rid, fn, en, hint) in enumerate(buttons):
            bx = 706 + i * (bw + 8)
            self._small_button((bx, 196, bx + bw, 222), lab, rid, fn, en, hint)

        # Hint box
        self._box(690, 242, 1140, 356)
        font = self.f_row  # a long hint takes a smaller font so that it fits the box
        for font in (self.f_row, self.f_small, self.f_tiny):
            if self._lines(font, self.hint, 410) * font.metrics("linespace") / self.S <= 92:
                break
        self.text(710, 256, self.hint, font, CREAM, anchor="nw", width=410)

        # Forge box
        self._box(690, 368, 1140, 590)
        s, col = self.status
        self.oval(708, 384, 716, 392, fill=col, outline="")
        self.text(724, 388, self._short(s, 44), self.f_small, col)
        self._hash_row(402)
        self.rect(698, 448, 1132, 582, fill="#1a130b", outline="#33250f")

        # Install Seed and Multiworld, side by side
        y = 602
        ready = self._ready() and not self.busy
        label = "Install Seed"
        if self.busy:
            label = "Updating\u2026" if self.updating else "Forging\u2026"
        elif self.done_at and self.t - self.done_at < 4 and self.result.get("ok"):
            label = "Installed \u2713"
        self._big_button((690, y, 911, y + 62), label, "install", self.install, ready, self._ready(),
                         f"Build the mod and install it for {TARGETS[self.target]} (Enter).")
        if self.busy:  # amber light sweeping under the label while forging
            sx = 696 + (self.t * 240) % 260
            self.rect(max(696, min(905, sx - 60)), y + 52, max(696, min(905, sx)), y + 56, fill=AMBER)
        self._big_button((919, y, 1140, y + 62), "Multiworld", "multiworld", self.open_multiworld,
                         not self.updating, not self.updating,
                         "Host or join a multiworld; hosting uses these settings for your world.")

    def _big_button(self, box, label, rid, fn, enabled, lit, hint):
        x0, y0, x1, y1 = box
        hot = self.hover == rid and enabled
        self.rect(x0, y0, x1, y1, fill=CELL_HI if hot else CELL, outline=CELL_EDGE)
        self.crest(x0 + 10, y0 + 13)
        self.smallcaps(x0 + 56, y0 + 40, label, CREAM if lit else DIM)
        if hot:
            self.focus_ring(x0, y0, x1, y1)
        if enabled:
            self.add_region(box, rid, fn, None, hint)

    def _hash_row(self, y):
        """The seed's 5 hash symbols (empty slots until a seed is built)."""
        seed_hash = self.result.get("hash")
        names = race.hash_symbols(seed_hash) if seed_hash else [None] * race.HASH_SYMBOLS
        if seed_hash:
            self.text(1124, 364, f"Hash {seed_hash}", self.f_small, DIM, anchor="e")
        step, size = 74, 38
        x = 915 - step * (len(names) - 1) / 2
        for i, name in enumerate(names):
            x0 = x + i * step - size / 2 - 3
            self.rect(x0, y, x0 + size + 6, y + size + 6, fill=TRACK, outline=TRACK_EDGE)
            if name:
                seed_icons.draw(self, name, x0 + 3, y + 3, size)
                hint = (f"Hash symbol {i + 1}: {name}. Racers with the same 5 symbols, in the same order, "
                        "play the same seed.")
            else:
                self.text(x0 + size / 2 + 3, y + size / 2 + 3, "?", self.f_row, FAINT, anchor="center")
                hint = "The seed's 5 hash symbols appear here once it is installed."
            self.add_region((x0, y, x0 + size + 6, y + size + 6), f"hash:{i}", None, None, hint)

    def _small_button(self, box, label, rid, fn, enabled, hint):
        x0, y0, x1, y1 = box
        hot = self.hover == rid and enabled
        self.rect(x0, y0, x1, y1, fill=CELL_HI if hot else CELL, outline=CELL_EDGE)
        self.text((x0 + x1) / 2, (y0 + y1) / 2, label, self.f_small, CREAM if enabled else DIM, anchor="center")
        if hot:
            self.focus_ring(x0, y0, x1, y1)
        if enabled:
            self.add_region(box, rid, fn, None, hint)

    def _race_buttons(self):
        """Copy / paste a settings string, open the spoiler log and export an Archipelago YAML, under Install
        Seed."""
        free = not self.busy
        buttons = (
                ("Copy Settings", "copy", lambda: self.copy_settings(False), free,
                 "Copy a short string of these settings to the clipboard, to share them for a race."),
                ("Copy with Seed", "copyseed", lambda: self.copy_settings(True), free,
                 "Copy these settings and the seed: everyone who pastes it builds exactly the same seed "
                 "(same OoTRR version needed). Install first: the string then carries the seed hash."),
                ("Paste Settings", "paste", self.paste_settings, free,
                 "Apply a settings string from the clipboard (and its seed, if it has one). If it has the host's "
                 "seed hash, the app says after the install whether you got the same seed."),
                ("Spoiler Log", "spoiler", self.open_spoiler, bool(self.result.get("spoiler")),
                 "Open the spoiler log of the installed seed."),
                ("Export YAML", "yaml", self.export_yaml, free,
                 "Save your Archipelago YAML: these settings and starting items, under the name "
                 "you choose."))
        # each as wide as its label, the row filling the column
        widths = [self.width_of(self.f_small, button[0]) for button in buttons]
        pad = (450 - 5 * (len(buttons) - 1) - sum(widths)) / len(buttons)
        bx = 690
        for (lab, rid, fn, enabled, hint), width in zip(buttons, widths):
            self._small_button((bx, 674, bx + width + pad, 700), lab, rid, fn, enabled, hint)
            bx += width + pad + 5

    # ---- state helpers --------------------------------------------------------------------------------------
    def _romfs(self) -> Path | None:
        if self.target == "eden":
            return self.eden_romfs
        if self.romfs_override:
            return self.romfs_override
        return longshot_romfs(self.longshot)

    def _game_ok(self) -> bool:
        if self.target == "eden":
            return self.emu_dir is not None and self.emu_dir.is_dir()
        return self.longshot is not None and self.longshot.is_dir()

    def _mods_dir(self) -> Path:
        """Folder the mod folder is written into."""
        if self.target == "eden":
            return self.emu_dir / "load" / TITLE_ID
        return self.longshot / "mods"

    def _version(self) -> str:
        return longshot_version(self.longshot)

    @staticmethod
    def _short(s: str, n: int) -> str:
        return s if len(s) <= n else "…" + s[-(n - 1):]

    def _ready(self) -> bool:
        r = self._romfs()
        return bool(self._game_ok() and r and valid_romfs(r))

    # ---- interaction ----------------------------------------------------------------------------------------
    def _hit(self, e):
        x, y = e.x / self.S, e.y / self.S
        for r in reversed(self.regions):
            x0, y0, x1, y1 = r["box"]
            if x0 <= x <= x1 and y0 <= y <= y1:
                return r
        return None

    def _motion(self, e):
        r = self._hit(e)
        default = self._default_hint()
        self._set_hover(r["id"] if r else None, (r["hint"] or default) if r else default)

    def _set_hover(self, rid, hint=DEFAULT_HINT):
        if rid != self.hover or hint != self.hint:
            self.hover, self.hint = rid, hint
            self.c.configure(cursor="hand2" if rid else "")
            if not self.busy:
                self.draw()

    def _click(self, e, side):
        self.c.focus_set()
        r = self._hit(e)
        if r and r[side]:
            r[side]()
        if not self.busy:
            self.draw()

    def step(self, name, d):
        default, allowed, _ = settings_mod.SETTINGS[name]
        cur = self.values[name]
        if allowed is bool:
            self.values[name] = not cur
        elif allowed is int:
            lo, hi = settings_ui.int_range(name, self.values)
            self.values[name] = min(hi, max(lo, cur + d))
        else:  # stops at both ends, like the menu's arrows
            self.values[name] = allowed[min(len(allowed) - 1, max(0, allowed.index(cur) + d))]
        count = settings_mod.COUNT_SETTINGS.get(name)
        if count and self.values[name] in BRIDGE_MAX:
            self.values[count] = min(self.values[count], BRIDGE_MAX[self.values[name]])
        self.preset = "Custom"

    def apply_preset(self, name):
        self.values = settings_ui.defaults()
        self.values.update(PRESETS[name])
        self.preset = name

    def copy_settings(self, with_seed: bool):
        if with_seed and not self.seed_var.get().strip():
            self.roll()
        seed = self.seed_var.get().strip() if with_seed else None
        self._keep_secret(seed or "")
        try:
            s = race.encode(self.values, seed)
            # the hash of the installed seed, if it was built from these very settings and seed
            if with_seed and self.result.get("ok") and self.result.get("hash") and self.result.get("code") == s:
                s = race.encode(self.values, seed, self.result["hash"])
        except (race.SettingsStringError, settings_mod.SettingsError) as exc:
            self.status = ("These settings cannot be copied", RED)
            self.log_line(f"{exc}\n")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(s)
        self.status = ("Settings and seed copied" if with_seed else "Settings copied", AMBER_HI)
        self.log_line(f"Copied to the clipboard: {s}\n")

    def paste_settings(self):
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            text = ""
        try:
            values, seed, seed_hash = race.decode_full(text)
        except race.SettingsStringError as exc:
            self.status = ("Not a valid settings string", RED)
            self.log_line(f"Paste Settings: {exc}.\n")
            return
        defaults = settings_ui.defaults()
        # hidden settings, whatever the string says: the forced values
        values.update({k: defaults[k] for k in settings_ui.FORCED})
        self.values = values
        self.preset = next((n for n, over in PRESETS.items() if {**defaults, **over} == values), "Custom")
        if seed is not None:
            self.seed_var.set(seed)
        self.result = {}
        self.expected = (race.encode(values, seed), seed_hash) if seed_hash else None
        self.status = ("Settings and seed pasted" if seed is not None else "Settings pasted", AMBER_HI)
        self._keep_secret(seed or "")
        self.log_line(f"Pasted {''.join(text.split()).upper()}" + (f" (seed {seed})" if seed else "") + ".\n")
        if seed_hash:
            self.log_line("Press Install Seed: the app will check that you get the host's seed.\n")
        self._save_cfg()

    def roll(self):
        self.seed_var.set(str(secrets.randbelow(10 ** 9)))

    def set_target(self, key):
        if key != self.target and not self.busy:
            self.target = key
            self.running = game_running(key)
            self.status = ("Ready", CREAM)
            self.result = {}
            self._save_cfg()

    def pick_game(self):
        from tkinter import filedialog
        if self.target == "eden":
            d = filedialog.askdirectory(title="Emulator data folder (the one with load/)",
                                        initialdir=str(self.emu_dir or Path.home()))
            if d and (Path(d) / "load").is_dir():
                self.emu_dir = Path(d)
                self._save_cfg()
            elif d:
                self.status = ("No load folder in that folder", RED)
            return
        d = filedialog.askdirectory(title="Longshot profile folder (Longshot 4: Longshot/data/profiles/default)",
                                    initialdir=str(self.longshot or Path.home()))
        if d and longshot_folder(d):
            self.longshot, self.romfs_override = longshot_folder(d), None
            self._save_cfg()
        elif d:
            self.status = ("No Longshot profile (profile.json) or executable there", RED)

    def pick_romfs(self):
        from tkinter import filedialog
        d = filedialog.askdirectory(title="RomFS folder", initialdir=str(self._romfs() or Path.home()))
        if d and self.target == "eden":
            self.eden_romfs = Path(d)
            self._save_cfg()
        elif d:
            self.romfs_override = Path(d)
            self._save_cfg()
        if d and not valid_romfs(Path(d)):
            self.status = ("Not a RomFS folder (no GameData / Pack)", RED)

    def export_yaml(self):
        """Asks for the slot name, then saves these settings as an Archipelago YAML (tools.yaml_window)."""
        win = getattr(self, "_yaml_window", None)
        if win is not None and win.winfo_exists():
            win.lift()
            return
        from . import yaml_window

        def saved(path: Path, name: str, death_link: bool, notes: list[str]):
            self.ap_name, self.ap_death_link, self.ap_dir = name, death_link, path.parent
            self.status = ("Archipelago YAML saved", AMBER_HI)
            self.log_line("".join(f"{note}\n" for note in notes) + f"Archipelago YAML of {name}: {path}\n")
            self._save_cfg()
            self.draw()

        self._yaml_window = yaml_window.dialog(self.root, dict(self.values), self.ap_name, self.ap_death_link,
                                               self.ap_dir, saved)

    def open_spoiler(self):
        if self.result.get("spoiler"):
            open_path(self.result["spoiler"])

    def open_preview(self):
        """Link with the Colours tab's colours (tools.preview_window), following them as they change."""
        win = getattr(self, "_preview_window", None)
        if win is not None and win.root.winfo_exists():
            win.root.lift()
            return
        from .preview_window import PreviewWindow
        self._preview_window = PreviewWindow(
            self.root, lambda: dict(self.colours), self._romfs, getattr(self, "_icon", None))

    def open_whats_new(self):
        """The notes of the last releases (tools.whatsnew_window)."""
        win = getattr(self, "_whatsnew_window", None)
        if win is not None and win.root.winfo_exists():
            win.root.lift()
            return
        from .whatsnew_window import WhatsNewWindow
        self._whatsnew_window = WhatsNewWindow(self.root, getattr(self, "_icon", None), self.S)

    def open_multiworld(self):
        """Host or join a multiworld (tools.mw_app), with these settings for every player when hosting."""
        win = getattr(self, "_mw_window", None)
        if win is not None and win.root.winfo_exists():
            win.root.lift()
            return
        from .mw_app import MultiworldWindow
        romfs = self._romfs() if self.target == "longshot" else longshot_romfs(self.longshot)
        self._mw_window = MultiworldWindow(self.root, settings=dict(self.values), longshot=self.longshot, romfs=romfs)

    # ---- update ---------------------------------------------------------------------------------------------
    def start_update(self):
        if self.busy or not self.new_release:
            return
        if not updates.packaged_file():  # run from source: nothing to replace
            webbrowser.open(self.new_release["url"])
            return
        win = getattr(self, "_mw_window", None)
        if win is not None and win.root.winfo_exists():
            self.status = ("Close the Multiworld window first", RED)
            self.log_line("The update restarts the app: close the Multiworld window, then click again.\n")
            return
        self.busy = self.updating = True
        self.done_at = 0.0
        self.status = ("Downloading the update…", AMBER_HI)
        self.log_line(f"Downloading {self.new_release['tag']}…\n")
        threading.Thread(target=self._download_update, args=(self.new_release,), daemon=True).start()

    def _download_update(self, release: dict):
        try:
            # ask again: the files are uploaded a few minutes after the release is published
            release = updates.check() or release
            found = updates.installable(release)
            if not found:
                raise updates.UpdateError(f"{release['tag']} has no file for this app yet")
            asset, target = found
            shown = [-1]

            def progress(done, size):
                percent = done * 100 // size
                if percent != shown[0]:
                    shown[0] = percent
                    self.q.put(("update_progress", (release["tag"], percent)))

            self.q.put(("update_ready", (updates.download(asset, target, progress), target, release)))
        except Exception as exc:  # whatever happens, the app must not stay locked
            self.q.put(("update_failed", (str(exc), release["url"])))

    def _finish_update(self, new: Path, target: Path, release: dict) -> bool:
        """Swaps the files and restarts; True if the window was closed for it. No import after `updates.apply` (see
        ootrr.updates)."""
        try:
            updates.apply(new, target)
        except updates.UpdateError as exc:
            self._update_failed(str(exc), release["url"])
            return False
        self._save_cfg()
        try:
            updates.restart(target)
        except updates.UpdateError as exc:
            self.busy = self.updating = False
            self.new_release = None
            self.status = ("Updated: close and reopen the app", AMBER_HI)
            self.log_line(f"{release['tag']} is installed, but the app could not restart by itself ({exc}).\n")
            return False
        self.root.destroy()
        return True

    def start_apworld_update(self):
        """Downloads the latest release's .apworld into Archipelago's custom_worlds (asks for the folder if needed)."""
        if self.busy:
            return
        ap = self.ap_install or apworld_update.DEFAULT_AP_DIR
        if not apworld_update.is_archipelago_dir(ap):
            from tkinter import filedialog
            picked = filedialog.askdirectory(parent=self.root, initialdir=str(ap) if ap.is_dir() else None,
                                             title="Archipelago's folder (the one that holds custom_worlds)")
            if not picked:
                return
            ap = Path(picked)
            if not apworld_update.is_archipelago_dir(ap):
                self.status = ("No custom_worlds folder there", RED)
                self.log_line(f"{ap} has no custom_worlds folder: pick Archipelago's own folder.\n")
                self.draw()
                return
        self.ap_install = ap
        self._save_cfg()
        self.busy = True
        self.status = ("Downloading the APWorld…", AMBER_HI)
        self.log_line("Downloading the latest OoTRR APWorld…\n")
        self.draw()

        def work():
            try:
                shown = [-1]

                def progress(done, size):
                    percent = done * 100 // size
                    if percent != shown[0]:
                        shown[0] = percent
                        self.q.put(("update_progress", ("the APWorld", percent)))

                self.q.put(("apworld_done", (ap, *apworld_update.update(ap, progress))))
            except Exception as exc:  # the app must not stay locked
                self.q.put(("apworld_failed", str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def _update_failed(self, why: str, url: str):
        self.busy = self.updating = False
        self.status = ("Update not installed", RED)
        self.log_line(f"The update could not be installed: {why}.\nThis version is unchanged. Download the new "
                      f"one from the release page: {url}\n")
        webbrowser.open(url)

    def open_mods(self):
        mods = self._mods_dir()
        mods.mkdir(parents=True, exist_ok=True)
        open_path(mods)

    # ---- install --------------------------------------------------------------------------------------------
    def install(self):
        if self.busy or not self._ready():
            return
        name = TARGETS[self.target]
        if game_running(self.target):
            self.status = (f"Close {name} first", RED)
            self.log_line(f"{name} is running: its mod files are locked. Close it and try again.\n")
            self.draw()
            return
        if not self.seed_var.get().strip():
            self.roll()
        seed = self.seed_var.get().strip()
        mods = self._mods_dir()
        argv = ["--seed", seed, "--romfs", str(self._romfs()), "--out", str(SEEDS_DIR), "--mod-name", MOD_NAME]
        if self.target == "eden":
            os.environ["OOTRR_EMU_DIR"] = str(self.emu_dir)  # read by modbuild.emulator_root() for --install
            argv.append("--install")
        else:
            argv += ["--mod-out", str(mods)]
        for k, v in self.values.items():
            if k != "spawn_point" and v != settings_mod.defaults()[k]:
                argv += ["--set", f"{k}={v}"]
        for part, value in self.colours.items():
            argv += ["--color", f"{part}={value}"]
        for theme, choice in self.music.items():
            argv += ["--music-theme", f"{theme}={choice}"]
        for sound, choice in self.sounds.items():
            argv += ["--sound", f"{sound}={choice}"]
        try:  # what the seed is built from, to add its hash to "Copy with Seed"
            code = race.encode(self.values, seed)
        except (race.SettingsStringError, settings_mod.SettingsError):
            code = None
        self.busy, self.result = True, {}
        self.status = ("Forging the seed…", AMBER_HI)
        self.log_parts.clear()
        self._show_log()
        self._keep_secret(seed)
        self.log_line(f"Seed {seed}\n")
        self._save_cfg()
        mods.mkdir(parents=True, exist_ok=True)
        SEEDS_DIR.mkdir(parents=True, exist_ok=True)
        threading.Thread(target=self._work, args=(argv, code), daemon=True).start()

    def _work(self, argv, code):
        from ..__main__ import main as cli
        w = QueueWriter(self.q)
        code, err = 1, None
        try:
            with contextlib.redirect_stdout(w), contextlib.redirect_stderr(w):
                code = cli(argv)
        except SystemExit as exc:
            err = exc.code if isinstance(exc.code, str) else None
            code = exc.code if isinstance(exc.code, int) else 1
        except Exception as exc:  # shown in the log
            err, code = f"{type(exc).__name__}: {exc}", 1
        spoilers = sorted(SEEDS_DIR.glob("*_spoiler.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
        ok = code == 0 and bool(spoilers)
        # OoTRR_<seed>_<hash>_spoiler.txt (the app's seeds are numbers, see __main__.seed_to_int)
        seed_hash = spoilers[0].name.split("_")[2] if ok else None
        self.q.put(("done", {"ok": code == 0, "err": err, "spoiler": str(spoilers[0]) if ok else None,
                             "hash": seed_hash, "code": code}))

    def _tick(self):
        self.t += 0.033
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "pots":
                    key, picture, message = data
                    self._pots_working, self._pots_shown = False, key
                    self._pots_image = tk.PhotoImage(data=picture, format="ppm") if picture else None
                    self._pots_message = message or ""
                    self.draw()
                elif kind == "chests":
                    key, picture, message = data
                    self._chest_working, self._chest_shown = False, key
                    self._chest_image = tk.PhotoImage(data=picture, format="ppm") if picture else None
                    self._chest_message = message or ""
                    self.draw()
                elif kind == "log":
                    self.log_line(data)
                elif kind == "status":
                    self.status = (data, AMBER_HI)
                    self.draw()
                elif kind == "imported":
                    self.busy = False
                    self.status = (f"Imported {data} song(s)", CREAM)
                    self.draw()
                elif kind == "update_progress":
                    self.status = (f"Downloading {data[0]}… {data[1]}%", AMBER_HI)
                elif kind == "apworld_done":
                    ap, tag, before, now = data
                    self.busy = False
                    self.status = (f"APWorld updated ({now})", AMBER_HI)
                    self.log_line(f"APWorld {before or 'not installed'} -> {now} ({tag}): "
                                  f"{apworld_update.custom_worlds(ap) / apworld_update.NAME}\n"
                                  "Restart Archipelago's Launcher to load it. Everyone in a room needs the same "
                                  "version.\n")
                    if tag.lstrip("v") != __version__:
                        self.log_line(f"Note: this app is v{__version__} but the APWorld is from {tag}.\n")
                    self.draw()
                elif kind == "apworld_failed":
                    self.busy = False
                    self.status = ("APWorld not updated", RED)
                    self.log_line(f"The APWorld could not be updated: {data}.\n")
                    self.draw()
                elif kind == "update_failed":
                    self._update_failed(*data)
                    self.draw()
                elif kind == "update_ready":
                    if self._finish_update(*data):
                        return  # restarting: the window is gone
                    self.draw()
                elif kind == "update":
                    self.new_release = data
                    if data:
                        self.log_line(f"{data['name']} is available (this app is v{__version__}): see the "
                                      "button at the top right.\n")
                    if not self.busy:
                        self.draw()
                else:
                    self.busy = False
                    self.result = data
                    self.done_at = self.t
                    if data["err"]:
                        self.log_line(f"\n{data['err']}\n")
                    if data["ok"]:
                        name = TARGETS[self.target]
                        self.status = (f"Installed. Start {name} to play.", AMBER_HI)
                        self.log_line(f"\nDone. The mod is in {name}'s mods folder; start the game to play.\n")
                        self._check_host_hash(data)
                        others = self._other_ootrr_mods()
                        if others:
                            self.log_line(f"Other OoTRR mods are installed ({', '.join(others)}): disable them in "
                                          "the emulator (right-click the game > Configure > Add-Ons), only one "
                                          "OoTRR mod may be active.\n")
                    else:
                        self.status = ("Something went wrong", RED)
                    self.draw()
        except queue.Empty:
            pass
        if self.busy:
            self.draw()
        elif self.done_at and self.t - self.done_at < 4.1 and int(self.t * 30) % 4 == 0:
            self.draw()
        self._poll_running += 1
        if self._poll_running % 90 == 0 and not self.busy:
            running = game_running(self.target)
            if running != self.running:
                self.running = running
                self.status = ((f"{TARGETS[self.target]} is running: close it to install", AMBER_HI) if running
                               else ("Ready", CREAM))
                self.draw()
        self.root.after(33, self._tick)

    def _check_host_hash(self, data: dict):
        """After an install of a pasted seed: compare its hash with the host's (if the string had it)."""
        if not self.expected or data.get("code") != self.expected[0]:
            return
        expected = self.expected[1]
        if data.get("hash") == expected:
            self.status = ("Installed: same seed as the host \u2713", AMBER_HI)
            self.log_line(f"Same seed as the host (hash {expected}).\n")
        else:
            self.status = ("Not the host's seed: check the OoTRR version", RED)
            self.log_line(f"Your seed hash is {data.get('hash')}, the host's is {expected}: same settings and seed, "
                          "but another placement. You and the host must use the same OoTRR version.\n")

    def _other_ootrr_mods(self) -> list[str]:
        if self.target != "eden":
            return []
        with contextlib.suppress(OSError):
            return sorted(p.name for p in self._mods_dir().iterdir()
                          if p.is_dir() and p.name.lower().startswith("ootrr") and p.name != MOD_NAME)
        return []

    def run(self):
        self.root.mainloop()


def main() -> int:
    App().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
