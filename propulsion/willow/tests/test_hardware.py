"""Library pinning and real, locally generated supplier fixtures."""
import tempfile
import json
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

from willow_cad import sample
from willow_cad.cad import backend, build
from willow_cad.hardware import (Library, PRESETS, component, preset, substitute, supplier_fit,
                                 study_record, reopen_study)


class HardwareTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("cadquery"), "CAD requirements not installed")
    def test_commercial_size_studies(self):
        for name, diameter, blades in (("WeMoTec Mini Fan evo", 68, 9),
                                       ("WeMoTec Midi Fan evo", 87.5, 11)):
            with self.subTest(name=name):
                f = preset(name)
                self.assertEqual(f.layout().rotor_r*2, diameter)
                self.assertEqual(f.parameters.blade_count, blades)
                assembly = build(f)
                self.assertEqual(len(assembly.shapes), 8)
                self.assertTrue(all(s.isValid() for s in assembly.shapes))

    @unittest.skipUnless(importlib.util.find_spec("cadquery"), "CAD requirements not installed")
    def test_supplier_roundtrip_and_swap(self):
        cq = backend()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "supplier.step"
            cq.exporters.export(cq.Workplane().box(4, 8, 6), str(path))
            record = component(path, "Motor_case")
            library = Library().add("Motor v1", record)
            path.unlink()
            saved = path.with_suffix(".willowlib")
            library.save(saved)
            loaded = Library.read(saved.read_bytes())
            self.assertEqual(loaded.payload, library.payload)
            original = build(sample())
            swap = substitute(original, loaded.items["Motor v1"], (0, 0, 10))
            self.assertAlmostEqual(swap.shapes[2].Volume(), 4*8*6)
            self.assertAlmostEqual(swap.shapes[2].Center().z, 10)
            self.assertIsNot(swap.shapes[2], original.shapes[2])
            self.assertIs(swap.shapes[0], original.shapes[0])
            rows = supplier_fit(swap, "Motor_case")
            self.assertEqual(len(rows), 7)
            overlap, = [r for r in rows if r[2] == "Overlap"]
            self.assertEqual(overlap[:3], (1, "Motor_shaft", "Overlap"))
            self.assertAlmostEqual(overlap[3], 132.476218, places=5)
            swap.export_step(path)
            self.assertEqual(len(cq.importers.importStep(str(path)).solids().vals()), 8)
            with self.assertRaises(ValueError):
                Library().add("damaged", dict(record, sha256="0"*64))

    @unittest.skipUnless(importlib.util.find_spec("cadquery"), "CAD requirements not installed")
    def test_supplier_fit_reports_each_body_and_fails_closed_on_kernel_error(self):
        from willow_cad.cad import FitAssembly
        cq = backend()
        box = cq.Solid.makeBox(2, 2, 2)
        pair = cq.Compound.makeCompound([box, box.translate((10, 0, 0))])
        shapes = (box.translate((2, 0, 0)), box.translate((11, 0, 0)), pair,
                  *(box.translate((x, 0, 0)) for x in range(20, 35, 3)))
        assembly = FitAssembly(sample(), shapes)
        rows = supplier_fit(assembly, "Motor_case")
        self.assertEqual(len(rows), 14)
        self.assertIn((1, "Shroud_and_stator", "Contact", 0.0), rows)
        self.assertEqual(sum(r[2] == "Separated" for r in rows), 12)
        overlap, = [r for r in rows if r[2] == "Overlap"]
        self.assertEqual(overlap[:3], (2, "Inlet_ring", "Overlap"))
        self.assertAlmostEqual(overlap[3], 4)
        with patch("willow_cad.hardware._pair_fit", side_effect=ValueError("failed")):
            with self.assertRaisesRegex(RuntimeError, "incomplete.*body 1.*Shroud_and_stator"):
                supplier_fit(assembly, "Motor_case")

    @unittest.skipUnless(importlib.util.find_spec("cadquery"), "CAD requirements not installed")
    def test_pinned_study_reopens_offline_and_rejects_damaged_links(self):
        cq = backend()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "part.step"
            cq.exporters.export(cq.Workplane().box(2, 4, 6).translate((2, 1, 3)), str(path))
            base = Library().add("Z part", component(path, "Motor_case"))
            self.assertEqual(json.loads(base.payload)["version"], 1)
            design = sample()
            record = study_record(design, base, "Z part", (1, 2, 3), (90, 0, 90))
            library = base.add("A study", record)
            saved = path.with_suffix(".willowlib")
            library.save(saved)
            path.unlink()
            with patch("willow_cad.hardware.read_shape", side_effect=AssertionError("eager CAD")):
                loaded = Library.read(saved.read_bytes())
                self.assertEqual(loaded.payload, library.payload)
            other = reopen_study(loaded, "A study")
            self.assertEqual(other.fixture, design)
            for actual, expected in zip(other.shapes[2].Center().toTuple(), (4, 4, 4)):
                self.assertAlmostEqual(actual, expected)
            for key, value in (("supplier", "missing"), ("slot", "Impeller"), ("sha256", "0"*64),
                               ("revision", "bad"), ("translation_mm", [1, True, 3]),
                               ("rotation_deg", [0, 181, 0]), ("rotation_deg", [float("nan"), 0, 0])):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    base.add("bad", dict(record, **{key: value}))
            with self.assertRaisesRegex(ValueError, "original STEP"):
                Library({"orphan": record})

    def test_bad_library_and_duplicate_names(self):
        row = {"kind":"edf", "design":sample().to_bytes().decode()}
        original = Library().add("Custom fan", row)
        for name in ("Custom fan", "", next(iter(PRESETS))):
            with self.assertRaises(ValueError):
                original.add(name, row)
        with self.assertRaises(ValueError):
            Library.read(b'{"version":1,"items":{},"items":{}}')

    @unittest.skipUnless(importlib.util.find_spec("cadquery"), "CAD requirements not installed")
    def test_hardware_picker_uses_real_editor(self):
        import tkinter as tk
        from willow_cad.desktop import FixtureEditor, EditorState
        from willow_cad.hardware_ui import Hardware
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        try:
            root.withdraw()
            editor = FixtureEditor(root, EditorState())
            picker = Hardware(editor)
            cq = backend()
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "part.step"
                cq.exporters.export(cq.Workplane().box(2, 4, 6), str(path))
                editor.library = editor.library.add("Case", component(path, "Motor_case"))
            picker.refresh("Case")
            picker.rotation.set("0, 0, 90")
            with patch("willow_cad.hardware_ui.simpledialog.askstring", return_value="Test"):
                picker.save_study()
            self.assertEqual(picker.selected(), "Test")
            self.assertIn("Current EDF", picker.info.get())
            editor.vars["blade_count"].set("10")
            picker.describe()
            self.assertIn("EDF changed", picker.info.get())
            self.assertEqual(picker.rotation.get(), "0.0, 0.0, 90.0")
            editor.vars["blade_count"].set("12")
            picker.refresh("WeMoTec Mini Fan evo")
            picker.use()
            self.assertEqual(editor.state.fixture.parameters.blade_count, 9)
            editor.undo()
            self.assertEqual(editor.state.fixture, sample())
        finally:
            root.update_idletasks()
            root.destroy()
