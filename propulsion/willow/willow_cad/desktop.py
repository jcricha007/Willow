"""Standalone parametric EDF workbench."""

from concurrent.futures import ThreadPoolExecutor
from math import fsum, pi
from pathlib import Path
from queue import SimpleQueue
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import POWERFUN_DRAWING
from .branding import DARK, LIGHT, HUNTER, WHITE, apply_theme, load_mark
from .editor_state import EditorState, build_preview
from .parameters import BODY_CONTROLS, CONTROLS, GROUP_PARTS, HOUSING, MOUNTS, MOTOR, ROTOR, SPINNER, STATOR
from .solidworks import export_native
from .viewport import Viewport
from .inspection import View, inspect


_HOME = (.25, .76, 1.0)
_VIEWS = {"Isometric": _HOME[:2], "Front": (0, pi/2), "Side": (0, 0), "Left": (pi, 0), "Rear": (0, -pi/2),
          "Top": (pi/2, 0), "Bottom": (-pi/2, 0)}


def _toolbar_groups(parent, padding, style="TFrame"):
    """Stack button groups when font scaling leaves too little horizontal room."""
    bar = ttk.Frame(parent, style=style, padding=padding)
    bar.pack(fill="x")
    left, right = ttk.Frame(bar, style=style), ttk.Frame(bar, style=style)
    bar.columnconfigure(0, weight=1)
    left.grid(row=0, column=0, sticky="w")
    right.grid(row=0, column=1, sticky="e")

    def reflow(event):
        compact = event.width < left.winfo_reqwidth() + right.winfo_reqwidth() + 2 * padding[0]
        if compact and right.grid_info()["row"] == 0:
            right.grid_configure(row=1, column=0, sticky="ew", pady=(5, 0))
        elif not compact and right.grid_info()["row"] == 1:
            right.grid_configure(row=0, column=1, sticky="e", pady=0)

    bar.bind("<Configure>", reflow)
    return left, right


def _scrollable(widget, parent, row):
    """Reserve space for a scrollbar only while the content needs one."""
    scroll = ttk.Scrollbar(parent, orient="vertical", command=widget.yview)
    scroll.grid(row=row, column=1, sticky="ns")

    def scroll_range(first, last):
        scroll.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            scroll.grid_remove()
        else:
            scroll.grid()

    widget.configure(yscrollcommand=scroll_range)
    widget.grid(row=row, column=0, sticky="nsew")


class FixtureEditor:
    def __init__(self, root, state, *, hosted=False, project_action=None):
        self.root, self.state = root, state
        from .hardware import Library
        self.library = Library()
        self.saved_library = self.library.payload
        self.hosted = hosted
        self.project_action = project_action
        self.suite_revision = state.fixture.revision
        if not hosted:
            root.title("WILLOW | Parametric EDF")
            root.geometry("1190x735")
            root.minsize(900, 570)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.theme = LIGHT
        self.appearance = tk.StringVar(root, "Light")
        apply_theme(root, self.theme)
        self.logo = None if hosted else load_mark(root)
        if self.logo is not None:
            root.iconphoto(False, self.logo)
        self.vars = {key: tk.StringVar(root) for key in CONTROLS}
        self.label = tk.StringVar(root)
        self.inputs = [self.label, *(self.vars[c.key] for c in BODY_CONTROLS)]
        self.heading, self.spec, self.message = (tk.StringVar(root) for _ in range(3))
        self.summary, self.dimensions = tk.StringVar(root), tk.StringVar(root)
        self.group = HOUSING
        self.view_name = tk.StringVar(root, "Isometric")
        self.mode = tk.StringVar(root, "Shaded")
        self.isolate = tk.BooleanVar(root, False)
        self.yaw, self.pitch, self.zoom = _HOME
        self.pan = (0, 0)
        self.last = self.pressed = (0, 0)
        self.cube_press = None
        self.viewport = Viewport(self.theme)
        self.inspection = View()
        self.photo = None
        self.pending_draw = self.debounce = self.poll = None
        self.generation = 0
        self.active = self.waiting = None
        self.native_job = self.native_poll = None
        self.native_status = SimpleQueue()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="WILLOW geometry")
        self.loading = True
        self.entries = {}
        self._toolbar()
        body = ttk.Frame(root)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        self._tree_panel(body)
        self._viewport_panel(body)
        self._properties_panel(body)
        footer = ttk.Frame(root, style="Band.TFrame", padding=(14, 7))
        footer.pack(fill="x", side="bottom", before=body)
        ttk.Label(footer, text="Rear datum   Z = 0 mm", style="Band.TLabel").pack(side="right")
        status = ttk.Label(footer, textvariable=self.message, style="Status.Band.TLabel", anchor="w")
        status.pack(side="left", fill="x", expand=True)
        status.bind("<Configure>", lambda e: status.configure(wraplength=max(1, e.width - 6)))
        for var in (*self.vars.values(), self.label):
            var.trace_add("write", self.edited)
        for key, action in (("<Control-s>", self.save), ("<Control-o>", self.open),
                            ("<Control-z>", self.undo), ("<Control-y>", self.redo),
                            ("<Control-Shift-Z>", self.redo), ("<Control-n>", self.new)):
            root.bind(key, lambda event, fn=action: (fn(), "break")[1])
        root.bind("<MouseWheel>", self._inspector_wheel, add="+")
        root.bind("<Destroy>", self._dispose, add="+")
        self.show_fields()
        self.message.set("Ready")

    def _toolbar(self):
        top, actions = _toolbar_groups(self.root, (12, 7), "Band.TFrame")
        if self.logo is not None:
            ttk.Label(top, image=self.logo, style="Band.TLabel").pack(side="left", padx=(0, 7))
        if not self.hosted:
            brand = ttk.Frame(top, style="Band.TFrame")
            brand.pack(side="left", padx=(0, 12))
            ttk.Label(brand, text="W I L L O W", style="Brand.Band.TLabel").pack(anchor="w")
            ttk.Label(brand, text="Parametric EDF", style="Band.TLabel").pack(anchor="w")
        self.undo_button = ttk.Button(top, text="Undo", command=self.undo, width=5, style="Band.TButton")
        self.redo_button = ttk.Button(top, text="Redo", command=self.redo, width=5, style="Band.TButton")
        self.file_button = ttk.Menubutton(top, text="File", width=4, style="Band.TMenubutton")
        menu = self.file_menu = tk.Menu(self.file_button, tearoff=False,
                                        background=self.theme.panel, foreground=self.theme.text,
                                        activebackground=HUNTER, activeforeground=WHITE)
        for name, action in (("New", self.new), ("Open…", self.open), ("Save", self.save),
                             ("Export JSON..." if self.hosted else "Save as…", lambda: self.save(as_new=True)),
                             ("Export assembly STEP…", self.export)):
            menu.add_command(label=name, command=action)
        self.part_menu = tk.Menu(menu, tearoff=False, background=self.theme.panel,
                                 foreground=self.theme.text, activebackground=HUNTER, activeforeground=WHITE)
        menu.add_cascade(label="Export part STEP", menu=self.part_menu)
        menu.add_command(label="Send to SolidWorks…", command=self.send_to_solidworks)
        self.file_button.configure(menu=menu)
        menu.add_command(label="Materials and mass…", command=self.open_mass)
        menu.add_command(label="Propulsion stack and ducts…", command=self.open_stack)
        menu.add_command(label="ANVIL and WHISPER component…", command=self.open_transfer)
        menu.add_command(label="WHISPER internal passage…", command=self.open_passage)
        menu.add_separator()
        if not self.hosted:
            menu.add_command(label="Open workspace…", command=self.open_workspace)
        menu.add_command(label="Export workspace copy…", command=self.export_workspace)
        self.file_button.pack(side="left", padx=(6, 10))
        from .hardware_ui import Hardware
        ttk.Button(top, text="Hardware", width=0, style="Band.TButton",
                   command=lambda: Hardware(self)).pack(side="left", padx=(0, 6))
        ttk.Button(top, text="Bench", width=0, command=self.open_bench,
                   style="Band.TButton").pack(side="left", padx=(0, 6))
        self.undo_button.pack(side="left")
        self.redo_button.pack(side="left", padx=3)
        self.native_button = ttk.Button(actions, text="Send to SolidWorks", command=self.send_to_solidworks,
                                        style="Accent.TButton")
        self.native_button.pack(side="right")
        ttk.Button(actions, text="Export STEP", command=self.export, style="Band.TButton").pack(side="right", padx=(0, 7))
        ttk.Button(actions, text="Save", command=self.save, width=5, style="Band.TButton").pack(side="right", padx=7)
        modes = ttk.Frame(actions, style="Band.TFrame")
        modes.pack(side="left", padx=(0, 10))
        self.theme_buttons = {}
        for mode in ("Light", "Dark"):
            button = ttk.Radiobutton(modes, style="Theme.Toolbutton", text=mode,
                                     variable=self.appearance, value=mode, command=self._change_theme)
            button.pack(side="left")
            self.theme_buttons[mode] = button

    def _change_theme(self):
        theme = LIGHT if self.appearance.get() == "Light" else DARK
        if self.theme == theme:
            return
        self.theme = theme
        apply_theme(self.root, theme)
        self.file_menu.configure(background=theme.panel, foreground=theme.text)
        self.part_menu.configure(background=theme.panel, foreground=theme.text)
        self.form.configure(background=theme.panel)
        self.canvas.configure(background=theme.canvas)
        self.viewport.set_theme(theme)
        self.queue_draw()

    def _tree_panel(self, parent):
        width = max(190, self.root.winfo_pixels("105p"))
        rail = ttk.Frame(parent, width=width, padding=(11, 14))
        rail.grid(row=0, column=0, sticky="nsew")
        rail.grid_propagate(False)
        rail.columnconfigure(0, weight=1)
        rail.rowconfigure(1, weight=1)
        ttk.Label(rail, text="Model", style="Title.TLabel").grid(row=0, sticky="w", pady=(0, 9))
        self.tree = ttk.Treeview(rail, show="tree", selectmode="browse")
        self.tree.column("#0", width=158, minwidth=90, stretch=True)
        _scrollable(self.tree, rail, 1)
        self.tree.bind("<Configure>", lambda e: self.tree.see(self.group) if self.tree.exists(self.group) else None)
        self.tree.bind("<<TreeviewSelect>>", self._selected)
        ttk.Separator(rail).grid(row=2, columnspan=2, sticky="ew", pady=10)
        ttk.Label(rail, text="Reference", style="Meta.TLabel").grid(row=3, sticky="w")
        ttk.Label(rail, textvariable=self.heading, wraplength=width-25).grid(
            row=4, columnspan=2, sticky="w", pady=(4, 1))
        ttk.Label(rail, textvariable=self.spec, style="Meta.TLabel", wraplength=width-25).grid(
            row=5, columnspan=2, sticky="w")

    def _viewport_panel(self, parent):
        center = ttk.Frame(parent, style="Divider.TFrame", padding=(1, 0))
        center.grid(row=0, column=1, sticky="nsew")
        bar, actions = _toolbar_groups(center, (8, 7))
        self.view_box = ttk.Combobox(bar, textvariable=self.view_name, values=tuple(_VIEWS), state="readonly", width=9)
        self.view_box.pack(side="left")
        self.view_box.bind("<<ComboboxSelected>>", lambda e: self.set_view(*_VIEWS[self.view_name.get()]))
        modes = ttk.Combobox(bar, textvariable=self.mode, values=("Shaded", "Wireframe"), state="readonly", width=9)
        modes.pack(side="left", padx=5)
        modes.bind("<<ComboboxSelected>>", self.queue_draw)
        ttk.Button(bar, text="Inspect", command=lambda: inspect(self)).pack(side="left")
        self.isolate_button = ttk.Checkbutton(actions, text="Isolate", variable=self.isolate, command=self.queue_draw)
        self.isolate_button.pack(side="left")
        ttk.Button(actions, text="Fit", command=self.fit_view, width=4).pack(side="right", padx=(8, 0))
        summary = ttk.Label(center, textvariable=self.summary, padding=(9, 7), style="Summary.TLabel")
        summary.pack(side="bottom", fill="x")
        summary.bind("<Configure>", lambda e: summary.configure(wraplength=max(1, e.width - 22)))
        self.canvas = tk.Canvas(center, bg=self.theme.canvas, highlightthickness=0, width=1, height=1)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.queue_draw)
        self.canvas.bind("<Destroy>", lambda e: self.viewport.close())
        self.canvas.bind("<ButtonPress-1>", self.begin_drag)
        self.canvas.bind("<B1-Motion>", self.orbit)
        self.canvas.bind("<ButtonRelease-1>", self.pick)
        self.canvas.bind("<ButtonPress-2>", self.begin_drag)
        self.canvas.bind("<B2-Motion>", self.pan_view)
        self.canvas.bind("<MouseWheel>", lambda e: (self.zoom_view(e.delta > 0), "break")[1])
        self.canvas.bind("<Button-4>", lambda e: self.zoom_view(True))
        self.canvas.bind("<Button-5>", lambda e: self.zoom_view(False))

    def _properties_panel(self, parent):
        pane = ttk.Frame(parent, width=max(355, self.root.winfo_pixels("190p")), padding=(13, 12))
        pane.grid(row=0, column=2, sticky="nsew")
        pane.grid_propagate(False)
        pane.columnconfigure(0, weight=1)
        pane.rowconfigure(2, weight=1)
        self.title = ttk.Label(pane, style="Title.TLabel")
        self.title.grid(row=0, columnspan=2, sticky="w")
        ttk.Separator(pane).grid(row=1, columnspan=2, sticky="ew", pady=10)
        self.form = tk.Canvas(pane, borderwidth=0, highlightthickness=0, width=1, bg=self.theme.panel)
        _scrollable(self.form, pane, 2)
        self.fields = ttk.Frame(self.form)
        self.form_window = self.form.create_window(0, 0, anchor="nw", window=self.fields)
        self.form.bind("<Configure>", lambda e: self.form.itemconfigure(self.form_window, width=e.width))
        self.fields.bind("<Configure>", lambda e: self.form.configure(scrollregion=self.form.bbox("all")))
        ttk.Separator(pane).grid(row=3, columnspan=2, sticky="ew", pady=8)
        ttk.Label(pane, textvariable=self.dimensions, style="Meta.TLabel", justify="left",
                  wraplength=310).grid(row=4, columnspan=2, sticky="w", pady=(0, 8))
        self.reset_button = ttk.Button(pane, text="Restore section", command=self.restore)
        self.reset_button.grid(row=5, columnspan=2, sticky="ew")

    def _inspector_wheel(self, event):
        if str(event.widget).startswith(str(self.form)):
            self.form.yview_scroll(-1 if event.delta > 0 else 1, "units")
            return "break"

    def _selected(self, _event=None):
        rows = self.tree.selection()
        if rows and rows[0] != self.group:
            self.select(rows[0])

    def select(self, group):
        if not self.tree.exists(group):
            return
        self.group = group
        self.tree.selection_set(group)
        self.tree.see(group)
        self.title.configure(text=group)
        self.entries.clear()
        for widget in self.fields.winfo_children():
            widget.destroy()
        self.form.yview_moveto(0)
        self.fields.columnconfigure(0, weight=1)
        fixture = self.state.fixture
        if group in fixture.installation.names():
            ttk.Button(self.fields, text="Edit stack and ducts", command=self.open_stack).grid(row=0, column=0)
        elif group == "Assembly":
            ttk.Label(self.fields, text="Project name").grid(row=0, columnspan=3, sticky="w")
            entry = ttk.Entry(self.fields, textvariable=self.label)
            entry.grid(row=1, columnspan=3, sticky="ew", pady=(4, 15))
            entry.bind("<Return>", self.regenerate)
            for index, name in enumerate(self.state.assembly.part_ids, 2):
                ttk.Label(self.fields, text=name.replace("_", " ")).grid(row=index, columnspan=3, sticky="w", pady=2)
        else:
            for col, title in enumerate(("Parameter", "Design", "Reference")):
                ttk.Label(self.fields, text=title, style="Meta.TLabel").grid(row=0, column=col, sticky="w", padx=2)
            active = fixture.values()
            for row, c in enumerate((c for c in CONTROLS.values() if c.key in active and c.group == group), 1):
                suffix = f" ({c.unit})" if c.unit else ""
                label = ttk.Label(self.fields, text=c.label+suffix, wraplength=139, anchor="w")
                label.grid(row=row, column=0, sticky="ew", pady=7)
                label.bind("<Configure>", lambda e: e.widget.configure(wraplength=max(1, e.width - 6)))
                entry = ttk.Entry(self.fields, textvariable=self.vars[c.key], width=8)
                entry.grid(row=row, column=1, padx=(3, 8), pady=5, sticky="ew")
                entry.bind("<Return>", self.regenerate)
                self.entries[c.key] = entry
                baseline = self._baseline(c.key)
                ttk.Label(self.fields, text=c.display(baseline), style="Ref.TLabel").grid(row=row, column=2, sticky="e", padx=4)
        if fixture.geometry_revision == POWERFUN_DRAWING:
            ttk.Button(self.fields, text="Enable component parameters", command=self.enable_parameters).grid(
                row=self.fields.grid_size()[1], columnspan=3, sticky="ew", pady=12)
        self._style_entries()
        self.reset_button.configure(text="Restore reference dimensions" if group == "Assembly" else "Restore section")
        self.reset_button.state(["disabled"] if group in fixture.installation.names() else ["!disabled"])
        can_isolate = group != "Assembly" and fixture.geometry_revision
        if not can_isolate:
            self.isolate.set(False)
        self.isolate_button.state(["!disabled"] if can_isolate else ["disabled"])
        self._measurements()
        self.queue_draw()

    def _baseline(self, key):
        f = self.state.fixture
        if not f.geometry_revision:
            values = (98000, 81000, 35000) if f.reference else (90000, 50000, 25000)
            return dict(zip((c.key for c in BODY_CONTROLS), values))[key]
        return CONTROLS[key].baseline

    def _style_entries(self):
        for key, entry in self.entries.items():
            try:
                changed = CONTROLS[key].parse(self.vars[key].get()) != self._baseline(key)
            except ValueError:
                changed = True
            entry.configure(style="Edited.TEntry" if changed else "TEntry")

    def show_fields(self):
        self.inspection = View()
        self.loading = True
        f = self.state.fixture
        self.label.set(f.label)
        for key, value in f.values().items():
            self.vars[key].set(CONTROLS[key].display(value))
        self.heading.set(f.reference.title if f.reference else "Synthetic fit fixture")
        self.spec.set(f"{f.reference.model}\n{f.reference.description}\n{f.reference.asin}" if f.reference else "Original WILLOW preset")
        if f.parameters and f.modified_parameters:
            self.heading.set(f.label)
            self.spec.set("Parametric fit study. Powerfun values are the comparison baseline.")
        self.tree.delete(*self.tree.get_children())
        self.tree.insert("", "end", iid="Assembly", text="Assembly", open=True)
        self.part_menu.delete(0, "end")
        for part in self.state.assembly.part_ids:
            self.part_menu.add_command(label=part.replace("_", " "), command=lambda key=part: self.export(key))
        groups = GROUP_PARTS if f.parameters else (HOUSING, MOTOR)
        for name in groups:
            self.tree.insert("Assembly", "end", iid=name, text=name)
        for name in f.installation.names():
            self.tree.insert("Assembly", "end", iid=name, text=name.replace("_", " "))
        self.select(self.group if self.tree.exists(self.group) else HOUSING)
        self.loading = False
        self._committed()

    def _measurements(self):
        f = self.state.fixture
        if not f.geometry_revision:
            self.dimensions.set("Saved envelope dimensions in millimeters")
            return
        d = f.layout()
        p = d.p
        notes = {
            HOUSING: f"Inlet lip Ø{2*d.lip_r:g} mm  ·  Bore Ø{2*d.bore:g} mm",
            ROTOR: f"Hub Ø{2*d.hub:g} mm  ·  Tip clearance {p.tip_clearance_um/1000:g} mm",
            STATOR: f"{p.stator_count} integral vanes  ·  Motor seat Ø{d.motor_od+.6:g} mm",
            MOTOR: f"Front face at Z {d.face:g} mm  ·  Shaft tip at Z {d.face+p.shaft_extension_um/1000:g} mm",
            SPINNER: f"Base Ø{2*d.hub:g} mm  ·  Nose tip at Z {d.length+p.spinner_projection_um/1000:g} mm",
            MOUNTS: f"Across rails {d.outer+2*p.rail_overhang_um/1000:g} mm  ·  Row spacing {d.outer+2*p.slot_row_offset_um/1000:g} mm",
            "Assembly": f"Rigid length {d.total_length:g} mm  ·  Outlet datum Z = 0 mm",
        }
        self.dimensions.set(notes.get(self.group, "Package coordinates use the EDF outlet datum."))

    def _committed(self):
        f = self.state.fixture
        changed = len(f.modified_parameters)
        if f.parameters:
            d = f.layout()
            text = f"Ø{2*d.rotor_r:g} mm rotor   ·   {d.p.blade_count} blades   ·   {d.total_length:g} mm overall"
            text += f"   |   {changed} modified" if changed else "   |   Drawing baseline"
        else:
            text = "Saved drawing" if f.geometry_revision else "Saved envelope"
        self.summary.set(text)
        self._measurements()
        self._style_entries()
        self.undo_button.state(["!disabled"] if self.state.past or self._has_draft() else ["disabled"])
        self.redo_button.state(["!disabled"] if self.state.future and not self._has_draft() else ["disabled"])
        if not self.hosted:
            saved = self.state.saved_revision or self.state.initial_revision
            self.root.title(f"{f.label}{' *' if f.revision != saved else ''} | WILLOW")
        self.queue_draw()

    def candidate(self):
        f = self.state.fixture
        values = {k: CONTROLS[k].parse(self.vars[k].get()) for k in f.values()}
        return f.with_values(self.label.get(), values)

    def _has_draft(self):
        try:
            return self.candidate() != self.state.fixture
        except ValueError:
            return True

    def restore_suite_design(self, payload, hardware=None):
        from . import FitEnvelope
        from .hardware import Library
        library = Library.read(hardware) if hardware is not None else Library()
        if self.dirty():
            raise ValueError("WILLOW has pending edits. Reopen it to restore the saved design.")
        replacement = EditorState(FitEnvelope.from_bytes(payload))
        self._invalidate()
        self.state = replacement
        self.library, self.saved_library = library, library.payload
        self.suite_revision = replacement.fixture.revision
        self.group = HOUSING
        self.isolate.set(False)
        self.show_fields()
        self.fit_view()
        self.message.set("Restored from SKYFALL")

    def suite_saved(self):
        self.saved_library = self.library.payload
        self.suite_revision = self.state.fixture.revision
        self._committed()
        self.message.set("Saved in the SKYFALL project")

    def dirty(self):
        if self.library.payload != self.saved_library:
            return True
        if self.hosted:
            return self._has_draft() or self.state.fixture.revision != self.suite_revision
        return self._has_draft() or self.state.fixture.revision != (self.state.saved_revision or self.state.initial_revision)

    def _invalidate(self):
        self.generation += 1
        self.waiting = None
        if self.debounce is not None:
            self.root.after_cancel(self.debounce)
            self.debounce = None

    def edited(self, *_):
        if self.loading:
            return
        self._invalidate()
        self._style_entries()
        self.undo_button.state(["!disabled"])
        self.redo_button.state(["disabled"])
        self.message.set("Editing…")
        self.debounce = self.root.after(420, self.regenerate)

    def regenerate(self, _event=None):
        self._invalidate()
        try:
            candidate = self.candidate()
        except ValueError as exc:
            self.message.set(str(exc))
            return "break"
        built = self.state.cached(candidate)
        if built:
            self.state.commit(built)
            self._committed()
            self.message.set("Ready")
        else:
            if self.active and self.active[1] == candidate:
                self.active = self.generation, candidate, self.active[2]
            else:
                self.waiting = self.generation, candidate
            self.message.set("Rebuilding geometry…")
            self._advance()
        return "break"

    def _advance(self):
        if self.active is None and self.waiting is not None:
            token, candidate = self.waiting
            self.waiting = None
            previous = self.state.assembly, self.state.preview
            self.active = token, candidate, self.pool.submit(build_preview, candidate, previous)
        if self.active is not None and self.poll is None:
            self.poll = self.root.after(35, self._collect)

    def _collect(self):
        self.poll = None
        if self.active and self.active[2].done():
            token, _, future = self.active
            self.active = None
            if token == self.generation:
                try:
                    self.state.commit(future.result())
                    self._committed()
                    self.message.set("Geometry updated")
                except Exception as exc:
                    self.message.set(str(exc))
        self._advance()

    def apply(self):
        """Finish the exact draft before saving or exporting."""
        self._invalidate()
        try:
            candidate = self.candidate()
            built = self.state.cached(candidate)
            if self.active:
                _, active_candidate, future = self.active
                try:
                    completed = future.result()
                except Exception:
                    if active_candidate == candidate and built is None:
                        raise
                else:
                    if active_candidate == candidate:
                        built = completed
                finally:
                    self.active = None
            self.state.commit(built or build_preview(candidate, (self.state.assembly, self.state.preview)))
            self._committed()
            self.message.set("Ready")
            return True
        except Exception as exc:
            self.message.set(str(exc))
            return False

    def restore(self):
        self.loading = True
        for key in self.state.fixture.values():
            if self.group == "Assembly" or CONTROLS[key].group == self.group:
                self.vars[key].set(CONTROLS[key].display(self._baseline(key)))
        self.loading = False
        self.regenerate()

    def enable_parameters(self):
        if self.apply():
            try:
                self.state.apply_fixture(self.state.fixture.enable_parameters())
                self.show_fields()
                self.message.set("Component parameters enabled")
            except (ValueError, RuntimeError) as exc:
                self.message.set(str(exc))

    def undo(self):
        self._history(False)

    def redo(self):
        self._history(True)

    def _history(self, redo):
        if self._has_draft():
            if not redo:
                self._invalidate()
                self.show_fields()
                self.message.set("Draft reverted")
            return
        self._invalidate()
        try:
            if self.state.history(redo=redo):
                self.show_fields()
                self.message.set("Edit restored" if redo else "Edit undone")
        except (ValueError, RuntimeError) as exc:
            self.message.set(str(exc))

    def can_discard(self):
        warning = ("Unsaved library changes. Save the library or export a workspace copy first. Discard edits?"
                   if self.library.payload != self.saved_library else "Discard the unsaved changes?")
        return not self.dirty() or messagebox.askyesno("Discard edits?", warning,
                                                      parent=self.root, default="no")

    def close(self):
        if self.native_job is not None:
            self.message.set("Wait for the active SolidWorks export before closing WILLOW.")
            return
        if self.can_discard():
            self.root.destroy()

    def _dispose(self, event):
        if event.widget is self.root:
            for timer in (self.debounce, self.poll, self.pending_draw, self.native_poll):
                if timer is not None:
                    self.root.after_cancel(timer)
            self.pool.shutdown(wait=False, cancel_futures=True)

    def new(self):
        if self.can_discard():
            self._invalidate()
            try:
                fresh = EditorState()
            except (ValueError, RuntimeError) as exc:
                self.message.set(str(exc))
                return
            self.state = fresh
            self.group = HOUSING
            self.isolate.set(False)
            self.show_fields()
            self.fit_view()
            self.message.set("New Powerfun design")

    def open_bench(self):
        if self.apply():
            from .bench_ui import Bench
            Bench(self)

    def open_passage(self):
        if self.apply():
            from .passage import export_passage
            export_passage(self)

    def open_transfer(self):
        if self.apply():
            from .transfer_ui import component
            component(self)

    def open_stack(self):
        if self.apply():
            from .installation_ui import open_stack
            open_stack(self)

    def open_mass(self):
        if self.apply():
            from .mass_ui import open_mass
            open_mass(self)

    def open_workspace(self):
        from .workspace import Workspace
        path = filedialog.askopenfilename(parent=self.root, filetypes=(
            ("WILLOW workspace", "*.willow"), ("Saved SKYFALL suite", "*.skyfall")))
        if not path or not self.can_discard():
            return
        try:
            from .legacy import import_suite
            workspace = import_suite(path) if Path(path).suffix.lower() == ".skyfall" else Workspace.read(path)
            replacement = EditorState(workspace.design)
        except (OSError, ValueError, RuntimeError) as exc:
            self.message.set(str(exc))
            return
        self._invalidate()
        self.state = replacement
        self.library = workspace.library
        self.saved_library = self.library.payload
        self.group = HOUSING
        self.isolate.set(False)
        self.show_fields()
        self.fit_view()
        self.message.set("Workspace loaded. Export a new workspace copy to keep the library and EDF together.")

    def export_workspace(self):
        from .workspace import Workspace
        if not self.apply():
            return
        path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".willow",
            initialfile=self.state.fixture.file_stem()+".willow", title="Export a new workspace copy")
        if path:
            try:
                Workspace(self.state.fixture, self.library).save(Path(path))
                self.message.set(f"Exported {Path(path).name}. The active save destination is unchanged.")
            except (OSError, ValueError, RuntimeError) as exc:
                self.message.set(str(exc))

    def open(self):
        path = filedialog.askopenfilename(parent=self.root, filetypes=(("WILLOW project", "*.json"),))
        if path and self.can_discard():
            try:
                self.state.open(Path(path))
                self._invalidate()
                self.isolate.set(False)
                self.show_fields()
                self.fit_view()
                self.message.set(f"Opened {Path(path).name}")
            except (OSError, ValueError, RuntimeError) as exc:
                self.message.set(str(exc))

    def save(self, *, as_new=False):
        if not self.apply():
            return
        if self.hosted and not as_new:
            callback = self.project_action or getattr(self, "_skyfall_project_action", None)
            if callback is None:
                self.message.set("The host is unavailable. Export a workspace copy.")
            else:
                callback("save")
            return
        path = self.state.path
        if as_new or path is None:
            choice = filedialog.asksaveasfilename(parent=self.root, defaultextension=".json", initialfile=self.state.fixture.file_stem()+".json")
            if not choice:
                return
            path = Path(choice)
        try:
            self.state.save(path, overwrite=path.exists())
            self._committed()
            self.message.set(f"Saved {path.name}")
        except (OSError, ValueError, RuntimeError) as exc:
            self.message.set(str(exc))

    def export(self, part=None):
        if not self.apply():
            return
        name = self.state.path.stem if self.state.path else self.state.fixture.file_stem()
        if part is not None:
            name += "_" + part
        choice = filedialog.asksaveasfilename(parent=self.root, defaultextension=".step", initialfile=name+".step")
        if choice:
            path = Path(choice)
            try:
                self.state.assembly.export_step(path, part=part, overwrite=path.exists())
                self.message.set(f"Exported {path.name}")
            except (OSError, ValueError, RuntimeError) as exc:
                self.message.set(str(exc))

    def send_to_solidworks(self):
        if self.native_job is not None or not self.apply():
            return
        if self.state.fixture.parameters is None:
            self.message.set("Enable component parameters or start a new design for SolidWorks export.")
            return
        folder = filedialog.askdirectory(parent=self.root, mustexist=True,
            title="Choose a parent folder for a new SolidWorks assembly and eight parts")
        if not folder:
            return
        self.native_button.state(["disabled"])
        self.message.set("Starting SolidWorks export. Leave SolidWorks idle until the assembly opens.")
        self.native_job = self.pool.submit(export_native, self.state.assembly, Path(folder), self.native_status.put)
        self.native_poll = self.root.after(100, self._collect_native)

    def _collect_native(self):
        self.native_poll = None
        while not self.native_status.empty():
            self.message.set(self.native_status.get())
        if not self.native_job.done():
            self.native_poll = self.root.after(100, self._collect_native)
            return
        job, self.native_job = self.native_job, None
        self.native_button.state(["!disabled"])
        try:
            path = job.result()
        except Exception as exc:
            self.message.set("SolidWorks export stopped")
            messagebox.showerror("SolidWorks export", str(exc), parent=self.root)
        else:
            self.message.set(f"Opened in SolidWorks · {path}")

    def _cube_target(self, x, y):
        for item in reversed(self.canvas.find_overlapping(x, y, x, y)):
            for tag in self.canvas.gettags(item):
                if tag.startswith("view:"):
                    return tag[5:]
        return None

    def begin_drag(self, event):
        self.cube_press = self._cube_target(event.x, event.y) if event.num == 1 else None
        self.last = self.pressed = (event.x, event.y)

    def orbit(self, event):
        if self.cube_press:
            return
        self.yaw += (event.x-self.last[0])*.01
        self.pitch = max(-1.57, min(1.57, self.pitch+(event.y-self.last[1])*.01))
        self.last = event.x, event.y
        self.view_name.set("Orbit")
        self.queue_draw()

    def pan_view(self, event):
        self.pan = self.pan[0]+event.x-self.last[0], self.pan[1]+event.y-self.last[1]
        self.last = event.x, event.y
        self.queue_draw()

    def pick(self, event):
        if self.cube_press:
            if self._cube_target(event.x, event.y) == self.cube_press:
                self.set_view(*_VIEWS[self.cube_press])
            self.cube_press = None
            return
        if not self.state.fixture.geometry_revision or max(abs(event.x-self.pressed[0]), abs(event.y-self.pressed[1])) > 3:
            return
        part = self.viewport.pick(event.x, event.y)
        if part and part not in GROUP_PARTS.get(self.group, ()):
            self.select(next((group for group, parts in GROUP_PARTS.items() if part in parts), part))

    def zoom_view(self, inward):
        self.zoom = max(.3, min(5, self.zoom*(1.12 if inward else 1/1.12)))
        self.queue_draw()

    def set_view(self, yaw, pitch):
        self.yaw, self.pitch, self.zoom = yaw, pitch, 1
        self.pan = (0, 0)
        self.view_name.set(next((name for name, angle in _VIEWS.items() if angle == (yaw, pitch)), "Orbit"))
        self.queue_draw()

    def fit_view(self):
        self.set_view(*_HOME[:2])

    def queue_draw(self, _event=None):
        if self.pending_draw is None:
            self.pending_draw = self.root.after_idle(self.draw)

    def draw(self):
        self.pending_draw = None
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width < 2 or height < 2:
            return
        selected = GROUP_PARTS.get(self.group, ()) if self.state.fixture.geometry_revision else ()
        if self.group in self.state.fixture.installation.names():
            selected = (self.group,)
        rgb = self.viewport.rgb(self.state.preview, width, height, self.yaw, self.pitch, self.zoom,
                                inspection=self.inspection,
                                selected=selected, isolate=self.isolate.get(), wire=self.mode.get()=="Wireframe", pan=self.pan)
        self.photo = tk.PhotoImage(master=self.canvas, format="PPM", data=f"P6\n{width} {height}\n255\n".encode()+rgb.tobytes())
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        self._draw_cube(width)

    def _draw_cube(self, width):
        # The cube uses the actual VTK camera basis, including the top/bottom view-up.
        view = tuple(-v for v in self.viewport.camera.GetDirectionOfProjection())
        up = self.viewport.camera.GetViewUp()
        right = (up[1]*view[2]-up[2]*view[1], up[2]*view[0]-up[0]*view[2], up[0]*view[1]-up[1]*view[0])
        def project(point):
            return (width - 57 + 23*fsum(a*b for a, b in zip(point, right)),
                    50 - 23*fsum(a*b for a, b in zip(point, up)))
        for axis, (negative, positive) in enumerate((("Left", "Side"), ("Bottom", "Top"), ("Rear", "Front"))):
            sign = 1 if view[axis] > 0 else -1
            if abs(view[axis]) < .015:
                continue
            name = positive if sign > 0 else negative
            points = []
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                pos = [0, 0, 0]
                pos[axis], pos[(axis+1)%3], pos[(axis+2)%3] = sign, a, b
                points.extend(project(pos))
            tag = "view:" + name
            self.canvas.create_polygon(points, fill=self.theme.cube[axis],
                                       outline=self.theme.accent, tags=(tag,))
            if abs(view[axis]) > .32:
                center = [0, 0, 0]
                center[axis] = sign
                self.canvas.create_text(*project(center), text=name, font=("Segoe UI", -11),
                                        fill=self.theme.text, tags=(tag,))


def run(path=None):
    from .workspace import Workspace
    from .editor_state import read_project
    workspace = Workspace.read(path) if path and path.suffix.lower() == ".willow" else None
    state = EditorState(workspace.design if workspace else read_project(path) if path else None)
    if path and not workspace:
        state.path, state.saved_revision = path, state.fixture.revision
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise RuntimeError("The WILLOW editor requires a desktop display.") from exc
    app = FixtureEditor(root, state)
    if workspace:
        app.library, app.saved_library = workspace.library, workspace.library.payload
        app.message.set("Workspace loaded. Export a new workspace copy to keep the library and EDF together.")
    root.mainloop()
