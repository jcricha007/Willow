"""Bench operating points and duty-cycle reports."""
from tkinter import filedialog, messagebox, ttk
import tkinter as tk

from .bench import MAX_BYTES
from .hardware import bounded
from .performance import assess, check_source, compare, write_report


def analyze(bench, runs):
    win = tk.Toplevel(bench.win)
    win.transient(bench.win)
    win.title("WILLOW  /  Bench analysis")
    panel = ttk.Frame(win, padding=14)
    panel.pack(fill="both", expand=True)
    ref = ttk.Combobox(panel, state="readonly", values=[n for n,_ in runs])
    ref.current(0)
    ttk.Label(panel, text="Reference run").grid(row=0, column=0, sticky="w")
    ref.grid(row=0, column=1, sticky="ew")
    def entry(row, title, default=""):
        ttk.Label(panel, text=title).grid(row=row, column=0, sticky="w")
        field = ttk.Entry(panel, width=43)
        field.insert(0, default)
        field.grid(row=row, column=1, sticky="ew", pady=3)
        return field
    ttk.Label(panel, text="One throttle %, seconds pair per line").grid(row=1, column=0, sticky="w")
    holds = tk.Text(panel, width=40, height=4, bg=bench.theme.field, fg=bench.theme.text,
                    insertbackground=bench.theme.text)
    holds.grid(row=1, column=1)
    holds.insert("end", f"{runs[0][1]['points'][-1][0]:g}, 60")
    capacity = entry(2, "Usable capacity (%)", "80")
    resistance = entry(3, "Pack resistance (mΩ, optional)")
    thermal = entry(4, "Optional °C ambient, J/K, K/W, °C limit")
    result = tk.StringVar(win)
    ttk.Label(panel, textvariable=result, wraplength=650, justify="left").grid(
        row=5, column=0, columnspan=2, sticky="w", pady=8)
    def calculate(save=False, validate=False):
        try:
            name, run = runs[ref.current()]
            values = [tuple(map(float, row.split(","))) for row in holds.get("1.0","end").splitlines() if row.strip()]
            options = dict(usable_pct=float(capacity.get()),
                            resistance_mohm=float(resistance.get()) if resistance.get().strip() else None,
                            thermal=list(map(float, thermal.get().split(","))) if thermal.get().strip() else None)
            if validate:
                from tkinter import simpledialog
                from .trace import validate_trace, HEADER
                original = filedialog.askopenfilename(parent=win, title="Original reference CSV")
                if not original:
                    return
                trace = filedialog.askopenfilename(parent=win, title="Logger CSV  /  " + ",".join(HEADER))
                if not trace:
                    return
                for key, prompt in (("unit", "Tested unit ID"), ("instrument", "Logger ID"),
                                    ("condition", "Test date and operating conditions")):
                    value = simpledialog.askstring("Independent cycle", prompt, parent=win)
                    if not value:
                        return
                    options[key] = value
                data = validate_trace(run, bounded(original, MAX_BYTES), bounded(trace, MAX_BYTES), values, **options)
                delta = data["measured_minus_model"]
                lines = [f"Measured minus predicted   {delta['energy_wh']:+.4g} Wh   "
                         f"{delta['charge_mah']:+.4g} mAh   {delta['impulse_ns']:+.4g} N s",
                         f"Peak recorded pack temperature   {data['peak_recorded_pack_c']:g} °C"]
                if data["prediction"]["thermal"]:
                    error = data["intervals_by_hold"][-1]["measured_minus_model"]["pack_c"]
                    lines.append(f"Final pack temperature difference   {error:+.3g} °C")
                result.set("\n".join(lines))
                path = filedialog.asksaveasfilename(parent=win, defaultextension=".json", initialfile="validation.json")
                if path:
                    write_report(path, data)
                return
            report = assess(run, values, **options)
            report["reference"] = name
            lines = [f"{name}  /  {run['condition']}  /  {report['airspeed_m_s']:g} m/s",
                     f"{report['mean_thrust_n']:.3f} N mean   {report['mean_power_w']:.1f} W mean   "
                     f"{report['energy_wh']:.3f} Wh   {report['remaining_mah']:.1f} mAh remaining"]
            if report["repeated_endurance_s"] is not None:
                lines.append(f"Capacity only, repeating schedule   {report['repeated_endurance_s']/60:.2f} min")
            lines.append("Rating margins   " + "   ".join(f"{k} {v:.2f} A" for k,v in report["minimum_margin_a"].items())
                         + f"   ESC {report['minimum_esc_margin_v']:.2f} V")
            for h in report["holds"][:5]:
                line = (f"{h['throttle_pct']:g}%   {h['seconds']:g} s   {h['rpm']:.0f} rpm   "
                        f"{h['thrust_n']:.2f} N   {h['current_a']:.2f} A   {h['input_w']:.1f} W")
                if h["pack_drop_v"] is not None:
                    line += f"   ΔV {h['pack_drop_v']:.2f} V"
                lines.append(line + ("   measured" if h["measured_node"] else "   interpolated"))
            if len(values)>5:
                lines.append("First five holds shown. Export for all holds.")
            if report["thermal"]:
                margin = min(h["thermal_margin_c"] for h in report["holds"])
                lines.append(f"One-cycle pack temperature margin   {margin:.2f} °C")
            if len(runs) == 2:
                other, repeat = runs[1-ref.current()]
                check = report["repeat"] = compare(run, repeat)
                lines.append(f"RMSE vs {other}   {check['count']} points, {check['excluded']} excluded")
                lines.append("   ".join(f"{k} {v:.3g}" for k,v in check["rmse"].items()))
            lines.append("Negative margins exceed inputs. Compare test conditions. Estimates only.")
            result.set("\n".join(lines))
            if save:
                path = filedialog.asksaveasfilename(parent=win, defaultextension=".json", initialfile="performance.json")
                if path:
                    write_report(path, report)
        except Exception as exc:
            result.set(str(exc))
    def verify():
        path = filedialog.askopenfilename(parent=win, filetypes=[("Original CSV","*.csv")])
        if path:
            try:
                check_source(runs[ref.current()][1], bounded(path, MAX_BYTES))
                messagebox.showinfo("Source", "Digest and samples match the original CSV.", parent=win)
            except Exception as exc:
                messagebox.showerror("Source mismatch", str(exc), parent=win)
    actions = ttk.Frame(panel)
    actions.grid(row=6, columnspan=2, sticky="ew")
    for label, action in (("Calculate", calculate), ("Verify source CSV", verify),
                          ("Compare trace", lambda: calculate(validate=True)),
                          ("Export new JSON", lambda: calculate(True)), ("Close", win.destroy)):
        ttk.Button(actions, text=label, command=action).pack(side="left", padx=3)
    win.grab_set()
    win.bind("<Destroy>", lambda e: bench.win.grab_set() if e.widget is win and bench.win.winfo_exists() else None)
    calculate()
