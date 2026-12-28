"""WILLOW's presentation colors and local, interpreter-owned artwork."""

from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import ttk


HUNTER = "#18543D"
LEAF = "#A6DF92"
BLACK = "#0A0E0C"
SILVER = "#C5CFD0"
WHITE = "#FFFFFF"
STEEL = "#627B6F"
GRAPHITE = "#151D19"
PINE = "#40544B"
MIST = "#EFF4F0"
FOREST = "#103D2C"
MINT = "#E6F3EA"
LOGO = Path(__file__).with_name("assets") / "willow.png"


@dataclass(frozen=True)
class Palette:
    canvas: str
    panel: str
    text: str
    secondary: str
    accent: str
    on_accent: str
    band: str
    border: str
    field: str
    cube: tuple[str, str, str]


DARK = Palette("#0B1511", "#14271F", WHITE, SILVER, LEAF, BLACK, FOREST, PINE,
               "#0C1D16", (PINE, HUNTER, GRAPHITE))
LIGHT = Palette(WHITE, WHITE, BLACK, PINE, HUNTER, WHITE, HUNTER, SILVER,
                MIST, ("#C4E1CE", MINT, WHITE))


def load_mark(master):
    """Keep the workbench usable without the asset or a SKYFALL installation."""
    try:
        source = tk.PhotoImage(master=master, file=str(LOGO))
        if (source.width(), source.height()) == (168, 168):
            return source.subsample(3)
    except (OSError, tk.TclError):
        pass
    return None


def apply_theme(root, palette):
    """Apply the workbench palette to the active WILLOW interpreter."""
    p = palette
    root.configure(background=p.canvas)
    s = ttk.Style(root)
    if s.theme_use() != "clam":
        s.theme_use("clam")
    s.configure(".", font=("Segoe UI", 10), background=p.panel, foreground=p.text,
                bordercolor=p.border, lightcolor=p.panel, darkcolor=p.panel,
                focuscolor=p.accent, selectbackground=HUNTER, selectforeground=WHITE)
    s.configure("Title.TLabel", foreground=p.accent, font=("Segoe UI Semibold", 15))
    s.configure("TLabelframe.Label", foreground=p.accent, font=("Segoe UI Semibold", 10))
    s.configure("Treeview.Heading", background=p.field, foreground=p.accent,
                font=("Segoe UI Semibold", 10))
    s.map("Treeview.Heading", background=[("active", p.field)])
    s.configure("Meta.TLabel", foreground=p.secondary, font=("Segoe UI", 9))
    s.configure("Ref.TLabel", foreground=p.secondary, font=("Consolas", 10))
    s.configure("Band.TFrame", background=p.band)
    s.configure("Band.TLabel", background=p.band, foreground=MINT, font=("Segoe UI", 9))
    s.configure("Brand.Band.TLabel", foreground=WHITE, font=("Segoe UI Semibold", 15))
    s.configure("Status.Band.TLabel", foreground=WHITE)
    s.configure("Divider.TFrame", background=p.border)
    s.configure("Summary.TLabel", background=p.field, foreground=p.accent, font=("Segoe UI Semibold", 9))
    s.configure("TSeparator", background=p.border)
    for name in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        s.configure(name, background=p.border, troughcolor=p.panel,
                    bordercolor=p.panel, arrowcolor=p.text)
        s.map(name, background=[("active", HUNTER)], arrowcolor=[("active", WHITE)])
    for name in ("TButton", "TMenubutton"):
        s.configure(name, padding=(9, 5), arrowcolor=p.accent, foreground=p.accent, background=p.field)
        s.map(name, background=[("disabled", p.canvas), ("pressed", HUNTER),
                                ("selected", HUNTER), ("active", HUNTER)],
              foreground=[("disabled", p.secondary), ("pressed", WHITE),
                          ("selected", WHITE), ("active", WHITE)],
              bordercolor=[("focus", p.accent), ("selected", HUNTER), ("active", HUNTER)],
              arrowcolor=[("active", WHITE)])
    for name in ("Band.TButton", "Band.TMenubutton", "Theme.Toolbutton", "Accent.TButton"):
        primary = name == "Accent.TButton"
        bg, fg = (LEAF, FOREST) if primary else (p.band, WHITE)
        border = LEAF if primary else "#669C81"
        s.configure(name, background=bg, foreground=fg, bordercolor=border,
                    lightcolor=bg, darkcolor=bg, arrowcolor=fg, focuscolor=fg, padding=(8, 5))
        s.map(name, background=[("disabled", p.band), ("selected", WHITE), ("active", MINT)],
              foreground=[("disabled", SILVER), ("selected", FOREST), ("active", FOREST)],
              bordercolor=[("focus", LEAF), ("selected", WHITE), ("active", MINT)],
              arrowcolor=[("active", FOREST)], focuscolor=[("selected", FOREST), ("active", FOREST)])
    s.configure("Accent.TButton", font=("Segoe UI Semibold", 10))
    s.configure("TCheckbutton", indicatorbackground=p.field, indicatorforeground=p.accent,
                indicatorcolor=p.canvas, foreground=p.text)
    s.map("TCheckbutton", background=[("active", p.panel)],
          foreground=[("disabled", p.secondary), ("active", p.accent)],
          indicatorbackground=[("selected", p.accent)])
    s.configure("Treeview", background=p.panel, fieldbackground=p.panel, foreground=p.text, indent=14,
                lightcolor=p.panel, darkcolor=p.panel, bordercolor=p.panel,
                borderwidth=0, rowheight=max(34, int(root.winfo_fpixels("20p"))))
    s.map("Treeview", background=[("selected", HUNTER)], foreground=[("selected", WHITE)])
    for name in ("TEntry", "TCombobox"):
        s.configure(name, fieldbackground=p.field, foreground=p.text, insertcolor=p.text,
                    background=p.panel, padding=4, arrowcolor=p.text)
        s.map(name, fieldbackground=[("readonly", p.field)], foreground=[("readonly", p.text)],
              bordercolor=[("focus", p.accent), ("active", p.accent)],
              arrowcolor=[("active", p.accent)], background=[("active", p.panel)])
    s.configure("Edited.TEntry", fieldbackground=HUNTER, foreground=WHITE, insertcolor=WHITE,
                selectbackground=LEAF, selectforeground=BLACK)
    for key, color in (("background", p.panel), ("foreground", p.text),
                       ("selectBackground", HUNTER), ("selectForeground", WHITE)):
        root.option_add(f"*TCombobox*Listbox.{key}", color)
