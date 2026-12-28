"""Library commands are explicit. Opening a project never loads supplier CAD."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

from . import FitEnvelope
from .hardware import (Library, PRESETS, SLOTS, LIBRARY_LIMIT, bounded, component,
                       preset, substitute, supplier_fit, study_record, reopen_study)


def choose_design(editor, name):
    if name in PRESETS:
        design = preset(name)
    else:
        row = editor.library.items[name]
        if row["kind"] != "edf":
            raise ValueError("Select a saved EDF or a catalog preset.")
        design = FitEnvelope.from_bytes(row["design"].encode())
    load_design(editor, name, design)


def load_design(editor, name, design):
    if not editor.apply():
        raise ValueError("Finish the active edit before selecting hardware.")
    editor._invalidate()
    editor.state.apply_fixture(design)
    editor.show_fields()
    editor.fit_view()
    editor.message.set(f"Loaded {name}. Undo restores the previous assembly.")


class Hardware:
    def __init__(self, editor):
        self.editor = editor
        win = self.win = tk.Toplevel(editor.root)
        win.title("WILLOW  /  Hardware library")
        win.transient(editor.root)
        frame = ttk.Frame(win, padding=15)
        frame.pack(fill="both", expand=True)
        self.table = ttk.Treeview(frame, columns=("type",), selectmode="browse", height=10)
        self.table.heading("#0", text="Hardware")
        self.table.column("#0", width=350)
        self.table.heading("type", text="Record")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.describe)
        self.info = tk.StringVar(win)
        ttk.Label(frame, textvariable=self.info, wraplength=610, justify="left").pack(anchor="w", pady=10)
        edits = ttk.Frame(frame)
        edits.pack(fill="x")
        self.button(edits, "Use EDF", self.use)
        self.button(edits, "Store current EDF", self.store)
        self.button(edits, "Import library", self.load)
        self.button(edits, "Save library", self.save)
        self.button(edits, "Remove", self.remove)
        self.button(edits, "Supplier checks", self.supplier)
        row = ttk.LabelFrame(frame, text="Supplier STEP  /  aligned fit study", padding=8)
        row.pack(fill="x", pady=8)
        self.slot = ttk.Combobox(row, values=SLOTS, state="readonly", width=20)
        self.slot.current(0)
        self.slot.pack(side="left")
        self.button(row, "Import STEP", self.add_step)
        self.button(row, "Preview swap", self.preview)
        self.button(row, "Save study", self.save_study)
        pose = ttk.Frame(frame)
        pose.pack(fill="x", pady=(0, 8))
        self.offset = tk.StringVar(win, "0, 0, 0")
        self.rotation = tk.StringVar(win, "0, 0, 0")
        self.pose_fields = []
        for caption, variable in (("Rotate XYZ (°)", self.rotation), ("Move XYZ (mm)", self.offset)):
            ttk.Label(pose, text=caption).pack(side="left")
            field = ttk.Entry(pose, textvariable=variable, width=18)
            field.pack(side="left", padx=5)
            self.pose_fields.append(field)
        ttk.Label(frame, wraplength=620, text=(
            "Rotate about fixed X, Y, Z through the origin, then translate. Select a STEP to save a study. "
            "Select a saved study and choose Preview swap to reopen it. "
            "The editable EDF and the revision installed in HELIX stay parametric.")).pack(anchor="w")
        self.refresh()
        win.grab_set()

    def button(self, parent, text, fn):
        def run():
            try:
                fn()
            except Exception as exc:
                messagebox.showerror("Hardware library", str(exc), parent=self.win)
        ttk.Button(parent, text=text, command=run).pack(side="left", padx=3)

    def refresh(self, name=None):
        self.table.delete(*self.table.get_children())
        self.names = list(PRESETS) + sorted(self.editor.library.items)
        for index, key in enumerate(self.names):
            kind = "preset" if key in PRESETS else self.editor.library.items[key]["kind"]
            self.table.insert("", "end", str(index), text=key, values=(kind.upper(),))
        index = str(self.names.index(name) if name in self.names else 0)
        self.table.selection_set(index)
        self.table.see(index)
        self.describe()

    def selected(self):
        selection = self.table.selection()
        if not selection:
            raise ValueError("Select a library record.")
        return self.names[int(selection[0])]

    def describe(self, _event=None):
        if not self.table.selection():
            return
        name = self.selected()
        row = self.editor.library.items.get(name, {})
        for field in self.pose_fields:
            field.configure(state="readonly" if row.get("kind") == "study" else "normal")
        if name in PRESETS:
            changes, source = PRESETS[name]
            description = source
            if changes:
                description = (f"{changes['rotor_diameter_um']/1000:g} mm rotor, {changes['blade_count']} blades. "
                    "Nominal bore from fan class. Housing OD is estimated. Other geometry uses the "
                    "Powerfun template and requires verification.\n" + source)
        elif row["kind"] == "step":
            description = row["slot"] + "   /   " + " x ".join(f"{d:.3f}" for d in row["size_mm"])
            description += " mm   /   SHA-256 " + row["sha256"][:14]
            self.slot.set(row["slot"])
        elif row["kind"] == "study":
            self.slot.set(row["slot"])
            self.offset.set(", ".join(map(str, row["translation_mm"])))
            self.rotation.set(", ".join(map(str, row["rotation_deg"])))
            state = ("Current EDF" if self.editor.state.fixture.revision == row["revision"]
                     and not self.editor._has_draft() else "EDF changed. Preview uses the saved revision.")
            description = (f"{row['supplier']} / {row['slot']} / EDF {row['revision'][7:19]}\n{state}")
        elif row["kind"] == "edf":
            description = "Saved editable assembly   /   " + FitEnvelope.from_bytes(row["design"].encode()).revision[:21]
        else:
            from .bench import PARTS, summary
            description = (summary(row) if row["kind"] == "bench" else
                           "    ".join(f"{title} {row[key]:g}" for key, title in PARTS[row["kind"]]))
        self.info.set(description)

    def supplier(self):
        from .commercial_ui import supplier_checks
        if self.editor.apply():
            supplier_checks(self)

    def use(self):
        choose_design(self.editor, self.selected())
        self.win.destroy()

    def store(self):
        if not self.editor.apply():
            raise ValueError("Correct the active edit first.")
        f = self.editor.state.fixture
        name = simpledialog.askstring("Store EDF", "Library name", initialvalue=f.label, parent=self.win)
        if name:
            self.editor.library = self.editor.library.add(name, {"kind":"edf", "design":f.to_bytes().decode()})
            self.refresh(name.strip())

    def add_step(self):
        path = filedialog.askopenfilename(parent=self.win, filetypes=[("STEP", "*.step *.stp")])
        if path:
            name = simpledialog.askstring("Import STEP", "Component name", initialvalue=Path(path).stem, parent=self.win)
            if name:
                self.editor.library = self.editor.library.add(name, component(path, self.slot.get()))
                self.refresh(name.strip())

    def remove(self):
        name = self.selected()
        if name in PRESETS:
            raise ValueError("Built-in presets are read-only.")
        if messagebox.askyesno("Remove record", f"Remove {name} from this library?", default="no", parent=self.win):
            rows = dict(self.editor.library.items)
            del rows[name]
            self.editor.library = Library(rows)
            self.refresh()

    def save(self):
        path = filedialog.asksaveasfilename(parent=self.win, defaultextension=".willowlib",
                                            filetypes=[("WILLOW library", "*.willowlib")])
        if path:
            self.editor.library.save(path, overwrite=True)
            if not self.editor.hosted:
                self.editor.saved_library = self.editor.library.payload
            self.info.set(f"Saved {Path(path).name}")

    def load(self):
        path = filedialog.askopenfilename(parent=self.win, filetypes=[("WILLOW library", "*.willowlib")])
        if path:
            imported = Library.read(bounded(path, LIBRARY_LIMIT))
            combined = dict(self.editor.library.items)
            for name, row in imported.items.items():
                if name in combined and combined[name] != row:
                    raise ValueError(f"Conflicting library record: {name}. Keep only one revision per name.")
                combined[name] = row
            self.editor.library = Library(combined)
            self.refresh()

    def alignment(self):
        try:
            return tuple(tuple(float(v) for v in var.get().split(",")) for var in (self.offset, self.rotation))
        except ValueError as exc:
            raise ValueError("Enter X, Y, Z as comma-separated numbers in both fields.") from exc

    def save_study(self):
        supplier = self.selected()
        if self.editor.library.items.get(supplier, {}).get("kind") != "step" or not self.editor.apply():
            raise ValueError("Finish edits and select a supplier STEP to save a new study.")
        row = study_record(self.editor.state.fixture, self.editor.library, supplier, *self.alignment())
        name = simpledialog.askstring("Save study", "Study name", parent=self.win)
        if name:
            self.editor.library = self.editor.library.add(name, row)
            self.refresh(name.strip())

    def preview(self):
        from .viewport import Viewport
        name = self.selected()
        row = self.editor.library.items.get(name, {})
        if row.get("kind") == "study":
            assembly = reopen_study(self.editor.library, name)
        elif row.get("kind") == "step" and self.editor.apply():
            assembly = substitute(self.editor.state.assembly, row, *self.alignment())
        else:
            raise ValueError("Finish edits and select an imported STEP component.")
        triangles = tuple(assembly.triangles())
        viewport = Viewport(self.editor.theme)
        try:
            pixels = viewport.rgb(triangles, 640, 420, .25, .76, 1.,
                                  selected=(row["slot"],))
        finally:
            viewport.close()
        top = tk.Toplevel(self.win)
        top.title(f"Supplier fit  /  {name}  /  {row['slot']}  /  EDF {assembly.fixture.revision[7:19]}")
        top.transient(self.win)
        top.photo = tk.PhotoImage(master=top, format="PPM", data=b"P6\n640 420\n255\n"+pixels.tobytes())
        ttk.Label(top, image=top.photo).pack()
        def export():
            path = filedialog.asksaveasfilename(parent=top, defaultextension=".step",
                                                filetypes=[("STEP", "*.step *.stp")])
            if path:
                try:
                    assembly.export_step(Path(path), overwrite=True)
                except Exception as exc:
                    messagebox.showerror("Export fit study", str(exc), parent=top)
                    return
                top.destroy()
        actions = ttk.Frame(top)
        actions.pack(pady=10)
        save = ttk.Button(actions, text="Export substituted STEP", command=export)
        save.pack(side="right", padx=5)

        def check():
            check_button.configure(text="Checking…", state="disabled")
            save.configure(state="disabled")
            future = self.editor.pool.submit(supplier_fit, assembly, row["slot"])

            def receive():
                if not top.winfo_exists():
                    return
                if not future.done():
                    self.editor.root.after(100, receive)
                    return
                check_button.configure(text="Check interference", state="normal")
                save.configure(state="normal")
                try:
                    rows = future.result()
                except Exception as exc:
                    messagebox.showerror("Supplier fit", str(exc), parent=top)
                    return
                _fit_report(top, row["slot"], rows)

            self.editor.root.after(100, receive)

        check_button = ttk.Button(actions, text="Check interference", command=check)
        check_button.pack(side="left", padx=5)
        top.grab_set()
        self.win.wait_window(top)
        self.win.grab_set()


def _fit_report(parent, slot, rows):
    win = tk.Toplevel(parent)
    win.title("WILLOW  /  Supplier interference")
    win.transient(parent)
    frame = ttk.Frame(win, padding=12)
    frame.pack(fill="both", expand=True)
    overlaps = sum(status == "Overlap" for _, _, status, _ in rows)
    ttk.Label(frame, text=f"{slot}   /   {overlaps} overlapping pairs out of {len(rows)} checked").pack(anchor="w")
    area = ttk.Frame(frame)
    area.pack(fill="both", expand=True, pady=8)
    table = ttk.Treeview(area, columns=("body", "part", "status", "volume"), show="headings",
                         height=min(14, len(rows)))
    scroll = ttk.Scrollbar(area, command=table.yview)
    scroll.pack(side="right", fill="y")
    table.configure(yscrollcommand=scroll.set)
    table.pack(fill="both", expand=True)
    for key, title, width in (("body", "Body", 76), ("part", "Retained part", 210),
                              ("status", "Result", 115), ("volume", "Overlap (mm³)", 156)):
        table.heading(key, text=title)
        table.column(key, width=width, anchor="center")
    for body, name, status, volume in sorted(rows, key=lambda item: -item[3]):
        table.insert("", "end", values=(body, name, status, f"{volume:.6g}"))
    ttk.Label(frame, text="Static fit only. Contact includes gaps up to 0.000001 mm. Review mounting interfaces.").pack(anchor="w")
    ttk.Button(frame, text="Close", command=win.destroy).pack(pady=(8, 0))
    win.grab_set()
    parent.wait_window(win)
    parent.grab_set()
