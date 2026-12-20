"""The desktop app's "What's new" window: the notes of the last releases, read from GitHub when it opens."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk

from .. import __version__, updates

COUNT = 5
BG, PANEL, TEXT, CREAM, DIM = "#24261d", "#3b2a1a", "#1a130b", "#f6ecd8", "#8c7f66"
AMBER, CELL, CELL_HI = "#e3a02c", "#6b5230", "#7c6038"


class WhatsNewWindow:
    def __init__(self, parent: tk.Misc, icon=None, scale: float = 1.0):
        self.root = tk.Toplevel(parent)
        self.root.title("OoTRR \u00b7 What's new")
        self.root.configure(bg=BG)
        self.root.geometry(f"{int(640 * scale)}x{int(560 * scale)}")
        self.root.transient(parent)
        if icon is not None:
            self.root.iconphoto(False, icon)
        tk.Label(self.root, text="What's new", bg=BG, fg=CREAM, font=("Georgia", 17, "bold")).pack(pady=(12, 8))
        bottom = tk.Frame(self.root, bg=BG)
        bottom.pack(side="bottom", fill="x", padx=12, pady=10)
        for label, command, side in (("All releases", lambda: webbrowser.open(
                f"https://github.com/{updates.REPO}/releases"), "left"), ("Close", self.root.destroy, "right")):
            tk.Button(bottom, text=label, command=command, bg=CELL, fg=CREAM, activebackground=CELL_HI,
                      activeforeground=CREAM, relief="flat", bd=0, padx=18, pady=4, cursor="hand2",
                      font=("Segoe UI", 10)).pack(side=side)
        frame = tk.Frame(self.root, bg=TEXT)
        frame.pack(fill="both", expand=True, padx=12)
        scroll = ttk.Scrollbar(frame, orient="vertical")
        scroll.pack(side="right", fill="y")
        self.text = tk.Text(frame, bg=TEXT, fg=CREAM, relief="flat", bd=0, highlightthickness=0, wrap="word",
                            padx=14, pady=10, font=("Segoe UI", 11), cursor="arrow", yscrollcommand=scroll.set)
        self.text.pack(side="left", fill="both", expand=True)
        scroll.configure(command=self.text.yview)
        self.text.tag_configure("version", foreground=AMBER, font=("Georgia", 14, "bold"), spacing1=14, spacing3=4)
        self.text.tag_configure("date", foreground=DIM, font=("Segoe UI", 10))
        self.text.tag_configure("heading", font=("Segoe UI", 11, "bold"), spacing1=6, spacing3=2)
        self.text.tag_configure("bullet", lmargin1=8, lmargin2=22, spacing3=3)
        self.text.tag_configure("text", spacing3=3)
        self.root.bind("<Escape>", lambda e: self.root.destroy())

        self._write(("Loading\u2026", "date"))
        self.q: queue.Queue = queue.Queue()
        threading.Thread(target=lambda: self.q.put(updates.recent_releases(COUNT)), daemon=True).start()
        self.root.after(100, self._poll)

    def _poll(self):
        if not self.root.winfo_exists():
            return
        try:
            releases = self.q.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll)
            return
        self.show(releases)

    def show(self, releases: list[dict] | None):
        if not releases:
            self._write(("The release notes could not be loaded (GitHub did not answer). Check your connection, or "
                         "open \"All releases\".", "text"))
            return
        parts = []
        for release in releases:
            installed = updates.parse_version(release["tag"]) == updates.parse_version(__version__)
            note = f"   {release['date']}" + ("   \u00b7 your version" if installed else "")
            parts += [(release["tag"], "version"), (note + "\n", "date")]
            for kind, line in updates.summary(release["notes"]) or [("text", "No notes.")]:
                parts.append((("\u2022  " if kind == "bullet" else "") + line + "\n", kind))
        self._write(*parts)

    def _write(self, *parts: tuple[str, str]):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for s, tag in parts:
            self.text.insert("end", s, tag)
        self.text.configure(state="disabled")
