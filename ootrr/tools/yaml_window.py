"""The "Export YAML" window of the desktop app: the player's Archipelago YAML, under the name they choose."""

from __future__ import annotations

import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Any, Callable, Mapping

from .. import ap_logic


def players_dir() -> Path | None:
    """The Players folder of the Archipelago installed on this PC (Windows installer's default place)."""
    path = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Archipelago" / "Players"
    return path if path.is_dir() else None


def file_name(name: str) -> str:
    """`name`.yaml, without the characters a file name cannot hold."""
    return (re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(". ") or "player") + ".yaml"


def dialog(parent: tk.Misc, values: Mapping[str, Any], name: str, death_link: bool, folder: Path | None,
           saved: Callable[[Path, str, bool, list[str]], None]) -> tk.Toplevel:
    """Asks for the slot name and DeathLink, then where to save. `values`: the app's settings; `saved(path, name,
    death_link, notes)` once the file is written."""
    win = tk.Toplevel(parent)
    win.title("Archipelago YAML")
    win.resizable(False, False)
    win.transient(parent)

    frame = ttk.Frame(win, padding=14)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=f"Your name in Archipelago ({ap_logic.PLAYER_NAME_MAX} characters max)").pack(anchor="w")
    name_var = tk.StringVar(win, value=name)
    entry = ttk.Entry(frame, textvariable=name_var, width=34)
    entry.pack(fill="x", pady=(4, 10))
    death_var = tk.BooleanVar(win, value=death_link)
    ttk.Checkbutton(frame, text="DeathLink (deaths are shared with the other DeathLink players)",
                    variable=death_var).pack(anchor="w")
    error = ttk.Label(frame, foreground="#b00020", wraplength=360)
    error.pack(anchor="w", pady=(8, 0))

    def export(_event: tk.Event | None = None) -> None:
        try:
            chosen = ap_logic.player_name(name_var.get())
            text = ap_logic.player_yaml(chosen, values, death_var.get())
        except ValueError as exc:
            error.configure(text=str(exc))
            return
        start = folder if folder is not None and folder.is_dir() else players_dir()
        target = filedialog.asksaveasfilename(
            parent=win, title="Save your Archipelago YAML", initialdir=str(start) if start else None,
            initialfile=file_name(chosen), defaultextension=".yaml",
            filetypes=[("Archipelago YAML", "*.yaml *.yml"), ("All files", "*.*")])
        if not target:
            return
        try:
            Path(target).write_text(text, encoding="utf-8", newline="\n")
        except OSError as exc:
            error.configure(text=f"Not saved: {exc}")
            return
        death = death_var.get()
        win.destroy()
        saved(Path(target), chosen, death, ap_logic.yaml_notes(values))

    buttons = ttk.Frame(frame)
    buttons.pack(fill="x", pady=(10, 0))
    ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right")
    ttk.Button(buttons, text="Export…", command=export).pack(side="right", padx=(0, 6))
    entry.bind("<Return>", export)
    win.bind("<Escape>", lambda e: win.destroy())
    entry.focus_set()
    entry.select_range(0, "end")
    return win
