"""Synthetic readings exercise units and edge cases, never bundled as EDF evidence."""
import importlib.util
import unittest

from willow_cad import sample
from willow_cad.hardware import Library
from willow_cad.bench import parse_csv, run_record, metrics, summary

BASE = b"throttle_pct,voltage_v,current_a,thrust_n,rpm"
STATIC = BASE + b"\n100,20,50,18,28000\n50,22,10,6,12000\n0,22,0,0,0\n"
MOVING = BASE + b",airspeed_m_s\n50,20,10,5,10000,20\n100,20,40,16,26000,20\n"


def library():
    return Library().add("M",dict(kind="motor", kv=1400, limit_a=40)).add(
        "E",dict(kind="esc", limit_a=60, max_v=25.2)).add(
        "B",dict(kind="battery", cells=6, mah=4000, c_rate=10))


def record(raw):
    return run_record(sample(), library(), {"motor":"M","esc":"E","battery":"B"}, raw, "synthetic test")


class BenchTest(unittest.TestCase):
    def test_measured_units_and_rating_flags(self):
        run = record(STATIC)
        self.assertEqual([p[0] for p in run["points"]], [0,50,100])
        self.assertIsNone(metrics(run["points"][0])["specific"])
        rated = metrics(run["points"][-1])
        self.assertEqual(rated["power"], 1000)
        self.assertEqual(rated["specific"], 18)
        self.assertIsNone(rated["efficiency"])
        self.assertIn("motor current, battery current", summary(run))
        self.assertEqual(metrics(record(MOVING)["points"][0])["efficiency"], 50)

    def test_reopen_without_catalog_and_original_csv(self):
        saved = Library().add("Trial A", record(STATIC)).add("Trial B", record(MOVING))
        reopened = Library.read(saved.payload)
        self.assertEqual(saved.items, reopened.items)
        self.assertIn(sample().revision[7:17], summary(reopened.items["Trial A"]))
        with self.assertRaises(ValueError):
            library().add("unrated",dict(kind="battery", cells=6.5, mah=3200, c_rate=30))
        with self.assertRaises(ValueError):
            library().add("bad",dict(kind="esc", limit_a=float("inf"), max_v=25))

    def test_refuse_bad_measurements_and_missing_components(self):
        for invalid in (STATIC.replace(b"rpm", b"wrong"), STATIC.replace(b"18,", b"nan,"),
                        STATIC.replace(b"100,", b"50,"), STATIC.replace(b"18,", b"-5,"),
                        STATIC.replace(b"100,", b"105,"), MOVING.replace(b"16,", b"10000,"),
                        MOVING.replace(b"10000,20", b"10000,10"), BASE+b"\n5,6,7,8,9\n"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_csv(invalid)
        with self.assertRaises(ValueError):
            run_record(sample(), library(), {}, STATIC, "no hardware")

    @unittest.skipUnless(importlib.util.find_spec("tkinter"), "requires Tk")
    def test_comparison_view(self):
        import tkinter as tk
        from types import SimpleNamespace
        from willow_cad.bench_ui import Bench
        from willow_cad.branding import DARK, LIGHT
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        try:
            root.withdraw()
            from pathlib import Path
            from tempfile import TemporaryDirectory
            from unittest.mock import patch

            data = library().add("Trial A", record(STATIC))
            for theme in (DARK, LIGHT):
                view = Bench(SimpleNamespace(root=root, theme=theme, library=data,
                                             state=SimpleNamespace(fixture=sample())))
                self.assertEqual(view.chart["background"], theme.canvas)
                self.assertEqual(view.details["background"], theme.panel)
                self.assertEqual(view.series[0][0], theme.accent)
                if theme == DARK:
                    view.win.destroy()
            with TemporaryDirectory() as directory:
                path = Path(directory) / "curve.csv"
                path.write_bytes(MOVING)
                with (patch("tkinter.filedialog.askopenfilename", return_value=str(path)),
                      patch("tkinter.simpledialog.askstring", side_effect=["Trial B", "synthetic test"]),
                      patch("tkinter.messagebox.showerror") as error):
                    view.add_run()
                    error.assert_not_called()
            self.assertEqual(view.editor.library.items["Trial B"], record(MOVING))
            view.runs.selection_set(0,1)
            for index in range(5):
                view.selected.current(index)
                view.draw()
                self.assertEqual(len(view.table.get_children()),5)
                self.assertTrue(view.chart.find_all())
                rows = view.table.get_children()
                view.plot()
                self.assertEqual(rows, view.table.get_children())
            self.assertIn("Different airspeeds",view.details.get("1.0","end"))
        finally:
            root.update_idletasks()
            root.destroy()
