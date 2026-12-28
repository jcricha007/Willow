"""Configure optional physical packages without changing measured run records."""
from dataclasses import asdict
from decimal import Decimal, InvalidOperation
import tkinter as tk
from tkinter import ttk

from .installation import Installation, Equipment, Duct, configure


def units(text):
    try:
        number = Decimal(text.strip()) * 1000
        if number.is_finite() and abs(number) <= 1000000 and number == number.to_integral_value():
            return int(number)
    except (InvalidOperation, ArithmeticError):
        pass
    raise ValueError("Use values up to 1000 with at most three decimal places.")


def open_stack(editor):
    design = editor.state.fixture
    if not design.parameters:
        editor.message.set("Enable parametric controls to add a stack.")
        return
    old = design.installation
    win = tk.Toplevel(editor.root)
    win.title("Propulsion stack and ducts")
    win.transient(editor.root)
    frame = ttk.Frame(win, padding=14)
    frame.pack(fill="both", expand=True)
    status = tk.StringVar(win)
    enabled = tk.BooleanVar(win, bool(old.equipment))
    ttk.Checkbutton(frame, text="Install Bench hardware", variable=enabled).grid(row=0, columnspan=3, sticky="w")
    ttk.Label(frame, text="Add hardware in Bench. Motor dimensions come from Motor & shaft.").grid(
        row=1, columnspan=7, sticky="w", pady=4)
    picks, sources = [], {}
    for i, kind in enumerate(("motor", "esc", "battery")):
        choices = {n: r for n, r in editor.library.items.items() if r["kind"] == kind}
        options = {n: (n, r) for n, r in choices.items()}
        if old.equipment:
            name, row = old.equipment.records()[i]
            key = name
            if choices.get(name) != row:
                key = "Saved / "+name
                while key in options:
                    key = "Saved / "+key
                options[key] = (name, row)
        else:
            key = next(iter(options), "")
        sources[kind] = options
        ttk.Label(frame, text=kind.title() if i != 1 else "ESC").grid(row=2+i, column=0, sticky="w")
        box = ttk.Combobox(frame, values=tuple(options), state="readonly", width=35)
        box.set(key)
        box.grid(row=2+i, column=1, columnspan=4, sticky="ew", pady=1)
        picks.append(box)

    def field(row, col, value):
        entry = ttk.Entry(frame, width=9)
        entry.insert(0, str(value/1000))
        entry.grid(row=row, column=col, padx=2, pady=2)
        return entry
    ttk.Label(frame, text="Max pack V").grid(row=2, column=5)
    volts = field(2, 6, old.equipment.pack_mv if old.equipment else 0)
    defaults = ((20000, 28000, 60000, 67000, 0, 30000), (35000, 45000, 110000, -78000, 0, 25000))
    for col, name in enumerate(("Body (mm)", "Size X", "Size Y", "Size Z", "Center X", "Center Y", "Center Z")):
        ttk.Label(frame, text=name).grid(row=5, column=col, pady=(10, 1))
    boxes = []
    for i, label in enumerate(("ESC", "Battery")):
        values = getattr(old.equipment, label.lower()+"_box") if old.equipment else defaults[i]
        ttk.Label(frame, text=label).grid(row=6+i, column=0, sticky="w")
        boxes.append([field(6+i, j+1, val) for j, val in enumerate(values)])
    for col, name in enumerate(("Duct (mm)", "Length", "Free ID", "Wall")):
        ttk.Label(frame, text=name).grid(row=8, column=col, pady=(10, 1))
    ducts = {}
    for i, (name, default) in enumerate((("intake", (65000,108000,1400)), ("exhaust", (35000,86000,1500)),
                                           ("tube", (95000,77000,1200)))):
        item = getattr(old, name)
        active = tk.BooleanVar(win, bool(item))
        ttk.Checkbutton(frame, text="Thrust tube" if name == "tube" else name.title(), variable=active).grid(
            row=9+i, column=0, sticky="w")
        values = asdict(item).values() if item else default
        ducts[name] = active, [field(9+i, j+1, val) for j,val in enumerate(values)]
    ttk.Label(frame, text="Outlet Z = 0. Intake extends toward +Z. Exhaust and tube extend toward −Z.").grid(
        row=12, columnspan=7, sticky="w", pady=6)
    ttk.Label(frame, textvariable=status, wraplength=650).grid(row=13, columnspan=7, sticky="w")

    def candidate():
        equipment = None
        if enabled.get():
            try:
                selected = [sources[k][box.get()] for k, box in zip(sources, picks)]
            except KeyError as exc:
                raise ValueError("Add and select a motor, ESC and battery in Bench first.") from exc
            (m, motor), (e, esc), (b, battery) = selected
            equipment = Equipment(m, e, b, motor["kv"], motor["limit_a"], esc["limit_a"], esc["max_v"],
                                  battery["cells"], battery["mah"], battery["c_rate"], units(volts.get()),
                                  *(tuple(units(entry.get()) for entry in group) for group in boxes))
        items = {k: Duct(*(units(entry.get()) for entry in fields)) for k, (active, fields) in ducts.items()
                 if active.get()}
        return configure(design, Installation(equipment, **items))

    def review(apply=False):
        try:
            new = candidate()
            d, length = new.installation.envelope(new.layout())
            info = new.installation.equipment.summary() if new.installation.equipment else "No electrical package"
            removed = [pin.part for pin in design.assignments if pin not in new.assignments]
            warning = "\nClears assignments for " + ", ".join(removed) if removed else ""
            status.set(f"{info}\nCentered clearance envelope Ø{d:.2f} × {length:.2f} mm{warning}")
            if apply:
                if removed or "WARNING" in info:
                    from tkinter import messagebox
                    if not messagebox.askyesno("Review package", status.get()+"\nApply this fit study?", parent=win):
                        return
                editor.state.apply_fixture(new)
                editor.show_fields()
                editor.message.set(info)
                win.destroy()
        except Exception as exc:
            status.set(str(exc))
    ttk.Button(frame, text="Review", command=review).grid(row=14, column=0, pady=6)
    ttk.Button(frame, text="Cancel", command=win.destroy).grid(row=14, column=5)
    ttk.Button(frame, text="Apply", command=lambda: review(True)).grid(row=14, column=6)
    win.grab_set()
    review()
