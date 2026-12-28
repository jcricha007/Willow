"""Per-part FOUNDRY selection with an offline, revision-pinned fallback."""
from dataclasses import replace
import tkinter as tk
from tkinter import ttk

from .mass import Assignment, materials, properties


def open_mass(editor):
    base = editor.state.fixture
    if not base.parameters:
        editor.message.set("Enable parametric controls for materials.")
        return
    window = tk.Toplevel(editor.root)
    window.title("Materials and mass")
    window.transient(editor.root)
    frame = ttk.Frame(window, padding=12)
    frame.pack(fill="both", expand=True)
    note = tk.StringVar(window)
    try:
        cards, errors = materials()
        if errors:
            note.set("Some personal cards could not be loaded.")
    except (ImportError, OSError, ValueError) as exc:
        cards = {}
        note.set(f"Offline. Existing assignments and mass overrides available. {exc}")
    for i, heading in enumerate(("Component", "FOUNDRY density", "Override (g)", "Mass (g)")):
        ttk.Label(frame, text=heading).grid(row=0, column=i, sticky="w")
    old = {p.part: p for p in base.assignments}
    fields = {}
    for i, part in enumerate(editor.state.assembly.part_ids, 1):
        pin = old.get(part)
        saved = f"Saved / {pin.material} r{pin.revision} / {pin.density:g} kg/m³" if pin and pin.density else ""
        ttk.Label(frame, text=part.replace("_", " ")).grid(row=i, column=0, sticky="w")
        box = ttk.Combobox(frame, width=54, state="readonly", values=("", *([saved] if saved else []), *cards))
        box.set(saved)
        box.grid(row=i, column=1, padx=6, pady=2)
        entry = ttk.Entry(frame, width=12)
        if pin and pin.grams:
            entry.insert(0, str(pin.grams))
        entry.grid(row=i, column=2)
        value = ttk.Label(frame)
        value.grid(row=i, column=3, sticky="e", padx=6)
        fields[part] = (box, entry, value, saved)
    result = tk.StringVar(window)
    row = len(fields)+1
    ttk.Label(frame, textvariable=result, wraplength=770).grid(row=row, columnspan=4, sticky="w", pady=8)
    ttk.Label(frame, textvariable=note, wraplength=770).grid(row=row+1, columnspan=4, sticky="w")

    def update(save=False):
        try:
            pins = []
            for part, (box, entry, value, saved) in fields.items():
                value.configure(text="—")
                text = entry.get().strip()
                grams = float(text) if text else 0.
                if text and not grams > 0:
                    raise ValueError("Enter a positive mass or clear the field.")
                name = box.get()
                if name and name == saved:
                    pins.append(replace(old[part], grams=grams))
                elif name:
                    pins.append(Assignment.from_card(part, cards[name], grams))
                elif grams:
                    pins.append(Assignment(part, grams))
            design = replace(base, assignments=tuple(pins))
            rows, missing, totals = properties(replace(editor.state.assembly, fixture=design))
            for part, (mass, _, _) in rows.items():
                fields[part][2].configure(text=f"{mass:.3f}")
            if missing:
                result.set("Incomplete. Assign all parts for totals.")
            else:
                total, cg, tensor, rotor = totals
                xyz = lambda values: " / ".join(f"{v:.3f}" for v in values)
                result.set(f"Total {total:.3f} g    CG XYZ (mm)  {xyz(cg)}\n"
                           f"CG inertia XX / YY / ZZ (g mm²)  {xyz(tensor.diagonal())}\n"
                           f"Rotating parts about Z  {rotor:.3f} g mm²")
            if save:
                editor.state.apply_fixture(design)
                editor._committed()
                window.destroy()
        except Exception as exc:
            result.set(str(exc))
    ttk.Button(frame, text="Recalculate", command=update).grid(row=row+2, column=0)
    ttk.Button(frame, text="Cancel", command=window.destroy).grid(row=row+2, column=2)
    ttk.Button(frame, text="Apply", command=lambda: update(True)).grid(row=row+2, column=3)
    window.grab_set()
    update()
