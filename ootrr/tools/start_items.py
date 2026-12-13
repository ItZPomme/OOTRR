"""The "Starting items" window of the seed installer and the plandomizer: pick items, several copies allowed."""

from __future__ import annotations

import json
import tkinter as tk
from tkinter import ttk
from typing import Callable

from .. import plando as plando_mod
from .. import settings as settings_mod
from ..world import DATA_DIR, World


def labels() -> dict[str, str]:
    """{item: English name} of every item Link can start with, sorted by name."""
    names = json.loads((DATA_DIR / "archipelago.json").read_text(encoding="utf-8"))["item_names"]
    items = plando_mod.startable_items(World(settings_mod.defaults()))
    return dict(sorted(((i, names.get(i, i)) for i in items), key=lambda pair: pair[1].lower()))


def dialog(parent: tk.Misc, chosen: list[str], on_change: Callable[[], None] = lambda: None) -> tk.Toplevel:
    """Edits `chosen` (item names) in place; `on_change` after each edit."""
    names = labels()
    win = tk.Toplevel(parent)
    win.title("Starting items")
    win.geometry("760x480")
    win.minsize(620, 360)
    win.transient(parent)

    search_var = tk.StringVar(win)
    search = ttk.Frame(win, padding=8)
    search.pack(fill="x")
    ttk.Label(search, text="Search").pack(side="left")
    entry = ttk.Entry(search, textvariable=search_var)
    entry.pack(side="left", fill="x", expand=True, padx=6)

    lists = ttk.PanedWindow(win, orient="horizontal")
    lists.pack(fill="both", expand=True, padx=8)
    boxes = []
    for title in ("Available items", "Selected starting items"):
        frame = ttk.LabelFrame(lists, text=title)
        lists.add(frame, weight=1)
        box = tk.Listbox(frame, selectmode="extended", exportselection=False)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=scroll.set)
        box.pack(side="left", fill="both", expand=True, padx=(5, 0), pady=5)
        scroll.pack(side="right", fill="y", padx=(0, 5), pady=5)
        boxes.append(box)
    available, selected = boxes
    shown: list[str] = []  # items of the rows of `available`

    def refresh_available():
        needle = search_var.get().lower().strip()
        shown[:] = [i for i, name in names.items() if needle in name.lower() or needle in i.lower()]
        available.delete(0, "end")
        for item in shown:
            available.insert("end", names[item])

    def refresh_selected():
        selected.delete(0, "end")
        for item in chosen:
            selected.insert("end", names.get(item, item))

    def changed():
        refresh_selected()
        on_change()

    def add():
        chosen.extend(shown[i] for i in available.curselection())
        changed()

    def remove():
        for i in reversed(selected.curselection()):
            del chosen[i]
        changed()

    def add_double_clicked(event: tk.Event):
        index = available.nearest(event.y)
        if index >= 0:
            available.selection_clear(0, "end")
            available.selection_set(index)
            add()

    search_var.trace_add("write", lambda *_: refresh_available())
    available.bind("<Double-Button-1>", add_double_clicked)
    selected.bind("<Delete>", lambda e: remove())
    buttons = ttk.Frame(win, padding=8)
    buttons.pack(fill="x")
    ttk.Button(buttons, text="Add selected →", command=add).pack(side="left")
    ttk.Button(buttons, text="← Remove selected", command=remove).pack(side="left", padx=6)
    ttk.Button(buttons, text="Clear all", command=lambda: (chosen.clear(), changed())).pack(side="left")
    ttk.Button(buttons, text="Done", command=win.destroy).pack(side="right")
    win.bind("<Escape>", lambda e: win.destroy())
    refresh_available()
    refresh_selected()
    entry.focus_set()
    return win
