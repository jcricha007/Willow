"""WILLOW comparison of measured runs, using named hardware snapshots."""
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

from .bench import HEADER, PARTS, METRICS, MAX_BYTES, metrics, run_record, summary
from .branding import HUNTER, LEAF, LIGHT, WHITE
from .hardware import bounded

LIGHT_SERIES = (HUNTER, "#185CA0", "#8B5304", "#774094", "#AB313E", "#006F74")
DARK_SERIES = (LEAF, "#98ceff", "#ffcd85", "#e0afff", "#ff9797", "#b3eee8")


class Bench:
    def __init__(self, editor):
        self.editor = editor
        self.theme = editor.theme
        self.colors = LIGHT_SERIES if self.theme == LIGHT else DARK_SERIES
        win = self.win = tk.Toplevel(editor.root)
        win.title("WILLOW  /  Measured propulsion")
        win.transient(editor.root)
        body = ttk.Frame(win, padding=12)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(2, weight=1)
        ttk.Label(body, text="Active EDF   /   "+editor.state.fixture.label).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
        hardware = ttk.LabelFrame(body, text="Test hardware", padding=8)
        hardware.grid(row=1, column=0, sticky="new", padx=(0, 10))
        self.components = {}
        for i, kind in enumerate(PARTS):
            ttk.Label(hardware, text=kind.upper() if kind == "esc" else kind.title()).grid(row=i,column=0,sticky="w")
            self.components[kind] = ttk.Combobox(hardware, state="readonly", width=21)
            self.components[kind].grid(row=i, column=1, padx=5, pady=2)
            ttk.Button(hardware, text="Add", width=5,
                       command=lambda k=kind: self.add_part(k)).grid(row=i, column=2)
        ttk.Button(hardware, text="Import measured CSV", command=self.add_run).grid(
            row=3, columnspan=3, sticky="ew", pady=(6, 3))
        ttk.Label(hardware, text=",".join(HEADER)+"\nOptional last column: airspeed_m_s",
                  wraplength=275).grid(row=4,columnspan=3,sticky="w")
        left = ttk.LabelFrame(body, text="Compare up to six runs", padding=8)
        left.grid(row=2, column=0, sticky="nsew", padx=(0,10))
        self.runs = tk.Listbox(left, selectmode="multiple", exportselection=False, height=6,
                               bg=self.theme.field, fg=self.theme.text, selectbackground=HUNTER,
                               selectforeground=WHITE, width=35)
        self.runs.pack(fill="both", expand=True)
        self.runs.bind("<<ListboxSelect>>", self.draw)
        self.tools = ttk.Frame(left)
        self.tools.pack(fill="x", pady=3)
        ttk.Button(self.tools, text="Analyze duty cycle", command=self.analyze).pack(side="left")
        from .transfer_ui import redpoint
        ttk.Button(self.tools, text="REDPOINT map", command=lambda: redpoint(self)).pack(side="left")
        self.selected = ttk.Combobox(left, values=list(METRICS.values()), state="readonly", width=33)
        self.selected.current(0)
        self.selected.pack(fill="x", pady=6)
        self.selected.bind("<<ComboboxSelected>>", self.draw)
        self.details = tk.Text(left, width=38, height=11, wrap="word",
                               background=self.theme.panel, foreground=self.theme.text)
        self.details.pack(fill="both", expand=True)
        chart = self.chart = tk.Canvas(body, width=620, height=333, bg=self.theme.canvas, highlightthickness=0)
        chart.grid(row=1,column=1,sticky="nsew")
        self.series = []
        chart.bind("<Configure>", self.plot)
        grid = ttk.Frame(body)
        grid.grid(row=2,column=1,sticky="nsew")
        columns = ("Run", "%", "V", "A", "N", "rpm", "W", "N/kW", "Eff. %")
        table = self.table = ttk.Treeview(grid, columns=columns, show="headings", height=11)
        for name in columns:
            table.heading(name, text=name)
            table.column(name, width=119 if name=="Run" else 63, anchor="e")
        bar = ttk.Scrollbar(grid, orient="vertical", command=table.yview)
        scroll = ttk.Scrollbar(grid, orient="horizontal", command=table.xview)
        table.configure(yscrollcommand=bar.set, xscrollcommand=scroll.set)
        scroll.pack(side="bottom", fill="x")
        bar.pack(side="right", fill="y")
        table.pack(fill="both", expand=True)
        ttk.Label(body, text="Static tests report thrust per input power. Propulsive efficiency requires positive airspeed and net thrust.",
                  wraplength=940).grid(row=3,columnspan=2,sticky="w",pady=(8,0))
        self.names = []
        self.refresh()
        package = editor.state.fixture.installation.equipment
        if package:
            for name, row in package.records():
                if editor.library.items.get(name) == row:
                    self.components[row["kind"]].set(name)
                else:
                    self.components[row["kind"]].set("")
        win.grab_set()

    def refresh(self, select=None):
        for kind, box in self.components.items():
            values = sorted(k for k,r in self.editor.library.items.items() if r["kind"] == kind)
            box.configure(values=values)
            if select in values:
                box.set(select)
            elif values and box.get() not in values:
                box.current(0)
        chosen = [self.names[n] for n in self.runs.curselection()]
        self.names = sorted(k for k,r in self.editor.library.items.items() if r["kind"] == "bench")
        self.runs.delete(0,"end")
        for n, name in enumerate(self.names):
            self.runs.insert("end", name)
            if name == select or name in chosen or not chosen and select is None and n == 0:
                self.runs.selection_set(n)
        self.draw()

    def chosen_runs(self):
        return [(self.names[i], self.editor.library.items[self.names[i]]) for i in self.runs.curselection()]

    def analyze(self):
        from .performance_ui import analyze
        runs = self.chosen_runs()
        if len(runs) not in (1, 2):
            messagebox.showerror("Performance", "Select one reference run and optionally one repeat.", parent=self.win)
            return
        analyze(self, runs)

    def add_part(self, kind):
        title = "Add " + kind.upper()
        name = simpledialog.askstring(title, "Hardware name", parent=self.win)
        if not name:
            return
        row = {"kind":kind}
        for key, prompt in PARTS[kind]:
            ask = simpledialog.askinteger if key == "cells" else simpledialog.askfloat
            value = ask(title, prompt, minvalue=0, parent=self.win)
            if value is None:
                return
            row[key] = value
        self.store(name, row)

    def store(self, name, row):
        try:
            self.editor.library = self.editor.library.add(name, row)
            self.refresh(name.strip())
        except ValueError as exc:
            messagebox.showerror("Hardware record", str(exc), parent=self.win)

    def add_run(self):
        path = filedialog.askopenfilename(parent=self.win, filetypes=[("Measurements", "*.csv")])
        if not path:
            return
        name = simpledialog.askstring("Bench run", "Run name", initialvalue=Path(path).stem, parent=self.win)
        if not name:
            return
        condition = simpledialog.askstring("Measurements", "Test conditions and measurement source", parent=self.win)
        if not condition:
            return
        try:
            row = run_record(self.editor.state.fixture, self.editor.library,
                             {k: box.get() for k, box in self.components.items()},
                             bounded(path, MAX_BYTES), condition)
        except Exception as exc:
            messagebox.showerror("Invalid measurements", str(exc), parent=self.win)
            return
        self.store(name, row)

    def draw(self, _event=None):
        self.table.delete(*self.table.get_children())
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        key = list(METRICS)[self.selected.current()]
        self.series = []
        speeds = set()
        chosen = self.runs.curselection()
        if len(chosen) > len(self.colors):
            self.details.insert("end", "Showing the first six selected runs.\n")
        for n, color in zip(chosen, self.colors):
            name = self.names[n]
            run = self.editor.library.items[name]
            speeds.add(run["points"][0][-1])
            self.details.tag_configure(color, foreground=color)
            self.details.insert("end", name+"\n"+summary(run)+"\n\n", color)
            readings = []
            for idx, p in enumerate(run["points"]):
                m = metrics(p)
                if m[key] is not None:
                    readings.append((p[0], m[key]))
                if idx < 1000:
                    cells = (*p[:5], m["power"], m["specific"], m["efficiency"])
                    self.table.insert("", "end", values=(name, *["-" if v is None else f"{v:.5g}" for v in cells]))
            if len(run["points"]) > 1000:
                self.details.insert("end", "Table limited to 1000 readings per run. Plot uses all readings.\n")
            self.series.append((color, readings))
        if len(speeds) > 1:
            self.details.insert("1.0", "Different airspeeds. Compare test conditions before drawing conclusions.\n")
        self.details.configure(state="disabled")
        self.plot()

    def plot(self, _event=None):
        """Resizing a plot must not reinsert the table or reset its scroll position."""
        canvas = self.chart
        canvas.delete("all")
        w, h = max(260, canvas.winfo_width()), max(150, canvas.winfo_height())
        key = list(METRICS)[self.selected.current()]
        ymax = max((v for _, pts in self.series for _, v in pts), default=None)
        if ymax is None:
            text = "Select a run or import measurements." if not self.series else "No applicable readings for this metric."
            canvas.create_text(w/2,h/2,text=text,fill=self.theme.secondary)
            return
        top = max(ymax*1.06, .001)
        left, right, bottom = 72, w-24, h-47
        canvas.create_text(left,16,text=METRICS[key],fill=self.theme.accent,anchor="w")
        canvas.create_text(w/2,h-12,text="Throttle (%)",fill=self.theme.text)
        for n in range(6):
            y = bottom - (bottom-34)*n/5
            x = left + (right-left)*n/5
            canvas.create_line(left,y,right,y,fill=self.theme.border)
            canvas.create_text(left-7,y,text=f"{top*n/5:.4g}",anchor="e",fill=self.theme.secondary)
            canvas.create_text(x,bottom+14,text=str(20*n),fill=self.theme.secondary)
        for color, readings in self.series:
            coords = [(left + t*(right-left)/100, bottom - value*(bottom-34)/top) for t,value in readings]
            if len(coords)>1:
                canvas.create_line(*coords, fill=color, width=2)
            for x,y in coords[::max(1,len(coords)//100)]:
                canvas.create_oval(x-2,y-2,x+2,y+2,fill=color,outline="")
