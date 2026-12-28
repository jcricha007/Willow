"""View-only inspection. All dimensions use untransformed CAD solids."""
from dataclasses import dataclass
from math import isfinite
import tkinter as tk
from tkinter import ttk

from .cad import _bounds


@dataclass(frozen=True)
class View:
    hidden: tuple = ()
    axis: str = "Off"
    offset: float = 0.
    reverse: bool = False
    gap: float = 0.


def measure(assembly, first, second):
    a = assembly.shapes[assembly.part_ids.index(first)]
    b = assembly.shapes[assembly.part_ids.index(second)]
    bounds = _bounds(a)
    size = tuple(bounds[i+3] - bounds[i] for i in range(3))
    return size, a.Volume(), a.distance(b)


def inspect(editor):
    if not editor.apply():
        return
    assembly = editor.state.assembly
    names = assembly.part_ids
    view = editor.inspection
    win = tk.Toplevel(editor.root)
    win.title("Inspect assembly")
    win.transient(editor.root)
    win.grab_set()
    frame = ttk.Frame(win, padding=12)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(1, weight=1)
    frame.columnconfigure(2, weight=1)
    info = tk.StringVar(win)
    def choice(row, title, choices, initial):
        ttk.Label(frame, text=title).grid(row=row, column=0, sticky="w")
        box = ttk.Combobox(frame, values=choices, state="readonly", width=18)
        box.set(initial)
        box.grid(row=row, column=1, columnspan=2, sticky="ew", pady=2)
        return box
    axis = choice(0, "Section", ("Off", "X", "Y", "Z"), view.axis)
    offset = tk.StringVar(win, f"{view.offset:g}")
    reverse = tk.BooleanVar(win, view.reverse)
    gap = tk.StringVar(win, f"{view.gap:g}")
    for row, title, var in ((1, "Plane (mm)", offset), (2, "Explode (mm)", gap)):
        ttk.Label(frame, text=title).grid(row=row, column=0, sticky="w")
        ttk.Entry(frame, textvariable=var, width=10).grid(row=row, column=1, sticky="ew")
    ttk.Checkbutton(frame, text="Flip", variable=reverse).grid(row=1, column=2)
    visible = {n: tk.BooleanVar(win, n not in view.hidden) for n in names}
    for i, (name, var) in enumerate(visible.items()):
        ttk.Checkbutton(frame, text=name.replace("_", " "), variable=var).grid(
            row=3+i//2, column=0 if i%2 == 0 else 1, columnspan=1+i%2, sticky="w")
    row = 3+(len(names)+1)//2
    def update():
        try:
            z, distance = float(offset.get()), float(gap.get())
            if not isfinite(z) or abs(z) > 5000 or not 0 <= distance <= 1000:
                raise ValueError("Plane must be within ±5000 mm and gap 0–1000 mm.")
            hidden = tuple(n for n,v in visible.items() if not v.get())
            if len(hidden) == len(names):
                raise ValueError("Leave at least one part visible.")
            editor.inspection = View(hidden, axis.get(), z, reverse.get(), distance)
            editor.isolate.set(False)
            editor.queue_draw()
            info.set("View updated. Measurements use assembled CAD.")
        except ValueError as exc:
            info.set(str(exc))
    def reset():
        for v in visible.values():
            v.set(True)
        axis.set("Off")
        reverse.set(False)
        gap.set("0")
        offset.set("0")
        update()
    ttk.Button(frame, text="Apply view", command=update).grid(row=row, column=0, sticky="ew")
    ttk.Button(frame, text="Reset view", command=reset).grid(row=row, column=1, columnspan=2, sticky="ew")
    first = choice(row+1, "Part A", names, names[0])
    second = choice(row+2, "Part B", names, names[1])
    def finish(job):
        if not job.done():
            win.after(60, finish, job)
            return
        button.state(["!disabled"])
        try:
            a, b, size, volume, dist = job.result()
            info.set(f"{a} / {b}\nA XYZ (mm)  " + " × ".join(f"{v:.3f}" for v in size) +
                     f"\nA volume  {volume:.3f} mm³\nAssembled gap A–B  {dist:.4f} mm")
        except Exception as exc:
            info.set(str(exc))
    def report():
        a, b = first.get(), second.get()
        if a == b:
            info.set("Choose two different parts.")
            return
        info.set("Measuring assembled solids…")
        button.state(["disabled"])
        finish(editor.pool.submit(lambda: (a, b, *measure(assembly, a, b))))
    button = ttk.Button(frame, text="Measure", command=report)
    button.grid(row=row+3, column=0, sticky="ew")
    ttk.Button(frame, text="Close", command=win.destroy).grid(row=row+3, column=1, columnspan=2, sticky="ew")
    ttk.Label(frame, textvariable=info, wraplength=345).grid(row=row+4, columnspan=3, sticky="w", pady=5)
    info.set("Measurements use assembled CAD.")
