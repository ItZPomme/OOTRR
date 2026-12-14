"""The desktop app's 3D preview window: Link with the colours of the Colours tab (ootrr.preview3d).

Drag to turn him, Adult / Child to switch models. The picture follows the colours as they are picked (the window
reads them from the app every few tenths of a second). Rendering runs in a thread; the first one reads the model
and textures (from Longshot's game files, copied out of its .nup the first time like a build does).
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from typing import Callable

from .. import cosmetics

BG, PANEL, CREAM, DIM, AMBER, CELL = "#1a130b", "#3b2a1a", "#f6ecd8", "#8c7f66", "#e3a02c", "#6b5230"
WIDTH, HEIGHT = 380, 520
DRAG = 0.6  # degrees per pixel


class PreviewWindow:
    def __init__(self, parent: tk.Misc, colours: Callable[[], dict[str, str]], romfs: Callable[[], Path | None],
                 icon=None) -> None:
        self.colours_of, self.romfs_of = colours, romfs
        self.root = tk.Toplevel(parent)
        self.root.title("OoTRR - 3D Preview")
        self.root.configure(bg=PANEL)
        self.root.resizable(False, False)
        if icon is not None:
            self.root.iconphoto(False, icon)
        self.canvas = tk.Canvas(self.root, width=WIDTH, height=HEIGHT, bg=BG, highlightthickness=0)
        self.canvas.pack(padx=10, pady=(10, 6))
        bar = tk.Frame(self.root, bg=PANEL)
        bar.pack(fill="x", padx=10, pady=(0, 10))
        self.age = tk.StringVar(value="adult")
        for value, label in (("adult", "Adult"), ("child", "Child")):
            tk.Radiobutton(bar, text=label, value=value, variable=self.age, command=self.refresh, indicatoron=False,
                           bg=CELL, fg=CREAM, selectcolor=AMBER, activebackground=AMBER, relief="flat", width=8,
                           font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 6))
        tk.Label(bar, text="Drag to turn him", bg=PANEL, fg=DIM, font=("Segoe UI", 9)).pack(side="right")
        self.yaw = 20.0
        self.drag_x: int | None = None
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.photo = None
        self.preview = None
        self.preview_romfs: Path | None = None
        self.results: queue.Queue = queue.Queue()
        self.working = False
        self.wanted: tuple | None = None  # (age, colours, yaw, supersample) still to draw
        self.shown: tuple | None = None
        self.message("Loading Link…")
        self.refresh()
        self.root.after(150, self._poll)

    # ---- state ------------------------------------------------------------------------------------------------
    def colours(self) -> dict[str, tuple[int, int, int]]:
        try:
            colours = cosmetics.parse([f"{k}={v}" for k, v in self.colours_of().items()])
        except ValueError:
            return {}
        return {k: v for k, v in colours.items() if v != cosmetics.RANDOM}  # drawn with the seed: not known yet

    def refresh(self, fast: bool = False) -> None:
        self.wanted = (self.age.get(), tuple(sorted(self.colours().items())), round(self.yaw) % 360, 1 if fast else 2)

    def message(self, text: str) -> None:
        self.canvas.delete("msg")
        self.canvas.create_text(WIDTH / 2, HEIGHT / 2, text=text, fill=DIM, font=("Segoe UI", 11), tags="msg",
                                width=WIDTH - 40, justify="center")

    # ---- mouse ------------------------------------------------------------------------------------------------
    def _press(self, event) -> None:
        self.drag_x = event.x

    def _motion(self, event) -> None:
        if self.drag_x is not None:
            self.yaw -= (event.x - self.drag_x) * DRAG
            self.drag_x = event.x
            self.refresh(fast=True)

    def _release(self, _event) -> None:
        self.drag_x = None
        self.refresh()

    # ---- rendering --------------------------------------------------------------------------------------------
    def _poll(self) -> None:
        if not self.root.winfo_exists():
            return
        try:
            while True:
                kind, key, value = self.results.get_nowait()
                self.working = False
                if kind == "image":
                    self._show(key, value)
                else:
                    self.message(value)
                    self.shown = key
        except queue.Empty:
            pass
        if self.drag_x is None:
            current = (self.age.get(), tuple(sorted(self.colours().items())))
            if self.wanted is None and self.shown and self.shown[:2] != current:
                self.refresh()
        if not self.working and self.wanted and self.wanted != self.shown:
            key, self.wanted = self.wanted, None
            self.working = True
            threading.Thread(target=self._render, args=(key,), daemon=True).start()
        self.root.after(60, self._poll)

    def _render(self, key: tuple) -> None:
        age, colours, yaw, supersample = key
        try:
            romfs = self.romfs_of()
            if romfs is None:
                raise FileNotFoundError("No game files yet: pick Longshot (or a RomFS) in the app first.")
            from ..formats.zs import ZsCodec
            from ..longshot_profile import resolve_romfs
            from ..preview3d import Preview
            if self.preview is None or self.preview_romfs != romfs:
                folder = resolve_romfs(romfs, log=lambda _line: None)
                self.preview, self.preview_romfs = Preview(folder, ZsCodec(folder)), romfs
            image = self.preview.render(age, dict(colours), yaw, WIDTH, HEIGHT, supersample)
            self.results.put(("image", key, image))
        except Exception as error:  # shown in the window: the app keeps working
            self.results.put(("error", key, f"No preview: {error}"))

    def _show(self, key: tuple, image) -> None:
        from ..preview3d import ppm
        background = tuple(int(BG[i:i + 2], 16) for i in (1, 3, 5))
        self.photo = tk.PhotoImage(data=ppm(image, background), format="ppm")
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.shown = key
