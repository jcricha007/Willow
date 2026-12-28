from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, Toplevel, ttk

from .bench import MAX_BYTES
from .hardware import bounded
from .performance import write_report
from .transfers import export_component, operating_map


def redpoint(bench):
    parent = bench.win
    runs = [run for _, run in bench.chosen_runs()]
    if not runs:
        messagebox.showerror("REDPOINT", "Select measured runs first.", parent=parent)
        return
    if not messagebox.askyesno("REDPOINT", "Do all selected runs measure installed net thrust "
            "per engine, including installation losses, at the same altitude and compatible "
            "conditions? Airspeed must be true airspeed. Omitted airspeed means static only.",
            parent=parent, default="no"):
        return
    values = {}
    for key, prompt in (("throttle", "Recorded throttle shared by all runs (%)"),
                        ("altitude_m", "Measured altitude above sea level (m)"),
                        ("reduction_pct", "Lower-bound thrust reduction (0 to <100%)")):
        value = simpledialog.askfloat("REDPOINT", prompt, parent=parent, minvalue=0)
        if value is None:
            return
        values[key] = value
    paths = filedialog.askopenfilenames(parent=parent, title="Select the original CSV for every run")
    if not paths:
        return
    try:
        if len(paths) != len(runs) or len(paths) > 16:
            raise ValueError("Choose one original CSV per selected run, up to 16.")
        data = operating_map(runs, [bounded(p, MAX_BYTES) for p in paths], installed_net=True, **values)
        path = filedialog.asksaveasfilename(parent=parent, title="New REDPOINT map", defaultextension=".json")
        if path:
            write_report(path, data)
            messagebox.showinfo("REDPOINT", "Map saved. Zero fuel flow excludes battery use. "
                                "Check endurance in Bench.", parent=parent)
    except (OSError, ValueError) as exc:
        messagebox.showerror("REDPOINT", str(exc), parent=parent)


def component(editor):
    assembly = editor.state.assembly
    win = Toplevel(editor.root)
    win.title("ANVIL and WHISPER")
    win.transient(editor.root)
    panel = ttk.Frame(win, padding=14)
    panel.pack()
    ttk.Label(panel, text="One solid at the EDF datum for structural or external flow studies.").pack()
    parts = ttk.Combobox(panel, values=assembly.part_ids, state="readonly")
    parts.current(0)
    parts.pack(pady=6)
    ttk.Label(panel, text="ANVIL target element size (mm)").pack()
    size = ttk.Entry(panel)
    size.insert(0, "1")
    size.pack(pady=6)

    def save():
        parent = filedialog.askdirectory(parent=win, title="Choose a parent for a new transfer folder")
        if not parent:
            return
        path = Path(parent)/f"WILLOW-{parts.get()}-{assembly.fixture.revision[7:19]}"
        try:
            export_component(assembly, parts.get(), path, float(size.get()))
        except Exception as exc:
            messagebox.showerror("Component transfer", str(exc), parent=win)
            return
        editor.message.set(f"Saved component transfer in {path}")
        win.destroy()

    ttk.Button(panel, text="Export component", command=save).pack(pady=4)
    win.grab_set()
