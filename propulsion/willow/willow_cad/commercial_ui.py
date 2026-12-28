"""Hardware library access to commercial sources and dimensional inspection."""
from tkinter import Toplevel, filedialog, messagebox, simpledialog, ttk

from .bench import MAX_BYTES
from .commercial import (MODELS, compare_supplier, inspect_sheet, reference, study,
                         supplier_deltas, write_sheet)
from .hardware import bounded
from .hardware_ui import load_design
from .performance import write_report


def supplier_checks(hardware):
    editor = hardware.editor
    fixture = editor.state.fixture
    win = Toplevel(hardware.win)
    win.title("WILLOW  /  Supplier checks")
    win.transient(hardware.win)
    frame = ttk.Frame(win, padding=14)
    frame.pack(fill="both", expand=True)
    model = ttk.Combobox(frame, values=list(MODELS), state="readonly", width=12)
    model.current(0)
    model.pack(anchor="w")
    info = ttk.Label(frame, wraplength=550, justify="left")
    info.pack(anchor="w", pady=8)

    def refresh(event=None):
        ref = reference(model.get())
        url.delete(0, "end")
        url.insert(0, ref["url"])
        text = (f"WeMoTec Mini Fan evo  /  HET {model.get()}  /  {ref['mass_without_ring_g']} g without ring\n"
                "69 mm bore, 72 mm OD, 60 mm housing without ring, 9 blades.\n"
                f"{ref['cells']}S   {ref['voltage_v']:g} V   {ref['current_a']:g} A   "
                f"{ref['thrust_n']:.3f} N\n{ref['conditions']}\n\n"
                "Fit study assumes a 68 mm rotor, 0.5 mm radial gap, 16 mm inlet segment "
                "and inherited motor, mount and blade profiles. Check these on the actual unit.")
        if fixture.parameters:
            diff = supplier_deltas(fixture)
            text += (f"\n\nActive CAD minus supplier   /   bore {diff['bore_mm']:+g} mm, "
                     f"OD {diff['housing_od_mm']:+g} mm, "
                     f"housing {diff['housing_without_ring_mm']:+g} mm, blades {diff['blades']:+g}")
        info.configure(text=text)

    url = ttk.Entry(frame, width=78)
    url.pack(fill="x")
    model.bind("<<ComboboxSelected>>", refresh)
    refresh()

    def action(parent, title, command):
        def invoke():
            try:
                command()
            except Exception as exc:
                messagebox.showerror("Supplier checks", str(exc), parent=win)
        ttk.Button(parent, text=title, command=invoke).pack(pady=4, anchor="w")

    def load():
        design = study(model.get())
        load_design(editor, design.label, design)
        hardware.win.destroy()

    def save(data, summary):
        if messagebox.askyesno("Save report?", summary+"\n\nSave the report?", parent=win):
            path = filedialog.asksaveasfilename(parent=win, title="New report", defaultextension=".json")
            if path:
                write_report(path, data)

    def compare():
        name = run.get()
        if not name:
            raise ValueError("Import a static run in Bench first.")
        record = editor.library.items[name]
        if not messagebox.askyesno("Check the test setup",
                f"Did you test the selected HET {model.get()} combination under the supplier conditions?\n"
                f"Recorded condition: {record['condition']}\nMotor: {record['hardware']['motor']['name']}",
                parent=win, default="no"):
            return
        throttle = simpledialog.askfloat("Static point", "Recorded throttle (%)", parent=win)
        if throttle is None:
            return
        path = filedialog.askopenfilename(title="Original Bench CSV", parent=win)
        if path:
            report = compare_supplier(model.get(), record, bounded(path, MAX_BYTES), throttle, confirmed=True)
            save(report, "Measured minus published\n" + "\n".join(
                f"{k}   {v:+.4g}" for k,v in report["observed_minus_supplier"].items()))

    def sheet():
        path = filedialog.asksaveasfilename(parent=win, title="New inspection sheet", defaultextension=".csv")
        if path:
            write_sheet(path, fixture)

    def inspect():
        path = filedialog.askopenfilename(parent=win, title="Completed inspection sheet")
        if not path:
            return
        unit = simpledialog.askstring("Inspection", "Unit serial or asset ID", parent=win)
        if not unit:
            return
        day = simpledialog.askstring("Inspection", "Measurement date (YYYY-MM-DD)", parent=win)
        if day:
            report = inspect_sheet(fixture, bounded(path, 65536), unit, day)
            gap = report["concentric_radial_gap_mm"]
            clearance = "" if gap is None else f"\nConcentric radial gap {gap:g} mm"
            if gap is not None and gap <= 0:
                clearance += "   WARNING, contact or interference"
            save(report, f"{len(report['readings'])} measured, {len(report['unmeasured'])} unchecked\n"
                 "Outside supplied tolerances: " + (", ".join(report["outside_tolerance"]) or "none") + clearance)

    action(frame, "Load supplier fit study", load)
    measured = ttk.LabelFrame(frame, text="Saved Bench run", padding=6)
    measured.pack(fill="x", pady=6)
    names = sorted(k for k,v in editor.library.items.items() if v["kind"] == "bench")
    run = ttk.Combobox(measured, values=names, state="readonly")
    run.pack(fill="x")
    if names:
        run.current(0)
    action(measured, "Compare static point", compare)
    box = ttk.LabelFrame(frame, text="Inspect active CAD   /   "+fixture.label, padding=6)
    box.pack(fill="x", pady=4)
    ttk.Label(box, text="Enter measurements, absolute tolerances and instrument IDs. Leave unchecked rows blank.").pack()
    action(box, "Create inspection CSV", sheet)
    action(box, "Check completed CSV", inspect)
    win.protocol("WM_DELETE_WINDOW", lambda: (win.destroy(), hardware.win.grab_set()))
    win.grab_set()
