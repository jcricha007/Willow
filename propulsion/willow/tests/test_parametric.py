from dataclasses import replace
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch

from willow_cad import FitEnvelope, drawing, sample
from willow_cad.cad import backend, geometry_key
from willow_cad.editor_state import EditorState, build_preview
from willow_cad.parameters import CONTROLS, HOUSING, ROTOR

HAS_CAD = importlib.util.find_spec("cadquery") is not None


class ParameterRecords(unittest.TestCase):
    def test_each_driver_is_serialized_and_keys_the_geometry(self):
        base = sample()
        for key, control in CONTROLS.items():
            with self.subTest(key=key):
                values = base.values()
                values[key] += 100 if key == "root_fillet_um" else 1
                design = base.with_values(base.label, values)
                self.assertEqual(FitEnvelope.from_bytes(design.to_bytes()), design)
                self.assertNotEqual(geometry_key(design), geometry_key(base))
                self.assertEqual(design.reference, base.reference)
        self.assertEqual(drawing().revision, "sha256:ada6b3870a5a29e2ae86ebee154bf42dc1a1fa66905fad008def9dd97668ce0b")

    def test_parameter_records_require_exact_fields_types_and_units(self):
        doc = json.loads(sample().to_bytes())
        for change in ({"blade_count": True}, {"blade_count": 9.0}, {"unknown": 1},
                       {"stator_count": 0}, {"blade_sweep_mdeg": 70000}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                FitEnvelope.from_bytes(json.dumps(dict(doc, parameters={**doc["parameters"], **change})).encode())
        for record in (None, {}, [], {k: v for k, v in doc["parameters"].items() if k != "blade_count"}):
            with self.assertRaises(ValueError):
                FitEnvelope.from_bytes(json.dumps(dict(doc, parameters=record)).encode())
        self.assertEqual(CONTROLS["blade_sweep_mdeg"].parse("-2.125"), -2125)
        for text in ("9.5", "12 mm", "-1"):
            with self.assertRaises(ValueError):
                CONTROLS["blade_count"].parse(text)

    def test_coupled_constraints_explain_the_failed_fit(self):
        base = sample()
        for change, detail in (({"rotor_diameter_um": 100000}, "Shroud"),
                               ({"slot_pitch_um": 35000}, "pitch"), ({"shaft_extension_um": 50000}, "shaft"),
                               ({"rail_center_um": 58000}, "rails"), ({"slot_row_offset_um": 7000}, "slot"),
                               ({"blade_chord_um": 45000}, "impeller")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, detail):
                base.with_values(base.label, {**base.values(), **change}).layout().validate()


@unittest.skipUnless(HAS_CAD, "CadQuery required")
class ParametricCad(unittest.TestCase):
    def test_profile_controls_preserve_baseline_and_build_eight_valid_parts(self):
        base = sample()
        self.assertEqual(json.loads(base.to_bytes())["schema_version"], 4)
        profile = replace(base.parameters, blade_count=6, blade_camber_um=234, blade_thickness_um=1520,
                          tip_twist_mdeg=2000, tip_chord_pct=79000, tip_rake_um=-1500, root_fillet_um=100,
                          vane_sweep_um=800, vane_stagger_mdeg=3500, vane_clock_mdeg=5000,
                          barrel_fill_pct=70000, lip_round_um=900, vent_angle_mdeg=22000, shaft_step_um=340,
                          nose_control_um=7500, rail_corner_um=1600)
        edited = replace(base, parameters=profile)
        self.assertEqual(json.loads(edited.to_bytes())["schema_version"], 5)
        self.assertEqual(FitEnvelope.from_bytes(edited.to_bytes()), edited)
        from willow_cad.cad import build
        original = build(base)
        assembly = build(edited, original)
        for i in (0, 1, 2, 4, 5, 6):
            self.assertNotAlmostEqual(original.shapes[i].Volume(), assembly.shapes[i].Volume())
        with TemporaryDirectory() as td:
            assembly.export_step(Path(td)/"profile.step")

    def test_reference_upgrade_preserves_shortened_drawing(self):
        old = replace(drawing(), shroud_length_um=70000, shroud_outer_diameter_um=99125)
        state = EditorState(old)
        volumes = [s.Volume() for s in state.assembly.shapes]
        state.apply_fixture(old.enable_parameters())
        self.assertEqual(state.fixture.parameters.rail_center_um, 31350)
        for expected, s in zip(volumes, state.assembly.shapes):
            self.assertAlmostEqual(expected, s.Volume(), places=5)
        state.history()
        self.assertEqual(state.fixture.to_bytes(), old.to_bytes())
        shortest = replace(drawing(), shroud_length_um=61000, motor_envelope_diameter_um=33000)
        self.assertEqual(shortest.enable_parameters().parameters.rail_center_um, 22350)

    def test_incremental_build_mesh_and_undo_redo(self):
        state = EditorState()
        original = state.assembly
        triangles = state.preview
        base = state.fixture
        edited = replace(base, parameters=replace(base.parameters, blade_count=9, blade_sweep_mdeg=-4500))
        state.apply_fixture(edited)
        for i, name in enumerate(original.part_ids):
            self.assertEqual(original.shapes[i] is state.assembly.shapes[i], name != "Impeller")
            self.assertEqual(triangles[i] is state.preview[i], name != "Impeller")
        state.history()
        self.assertEqual(state.fixture, base)
        self.assertIs(state.preview, triangles)
        state.history(redo=True)
        self.assertEqual(state.fixture, edited)
        state.history()
        state.apply_fixture(replace(base, label="Second branch"))
        self.assertFalse(state.future)

    def test_variant_reopens_and_exports_measured_geometry(self):
        base = sample()
        design = base.with_values("Fit study", {**base.values(),
            "shroud_length_um": 83100, "lip_overhang_um": 9000, "rotor_diameter_um": 88400,
            "tip_clearance_um": 750, "hub_build_um": 3500, "blade_count": 9,
            "blade_sweep_mdeg": -4000, "stator_count": 6, "stator_thickness_um": 1600,
            "motor_envelope_diameter_um": 36200, "motor_body_length_um": 63500,
            "shaft_diameter_um": 7000, "shaft_extension_um": 24500, "bolt_circle_um": 26000,
            "spinner_projection_um": 7000, "rail_center_um": 35000, "rail_length_um": 41500,
            "rail_overhang_um": 9000, "slot_row_offset_um": 3600, "slots_per_rail": 4,
            "slot_pitch_um": 8000, "slot_width_um": 3000, "slot_length_um": 5000})
        with TemporaryDirectory() as td:
            project, step = Path(td)/"design.json", Path(td)/"variant.step"
            state = EditorState()
            state.apply_fixture(design)
            state.save(project)
            other = EditorState()
            other.open(project)
            self.assertEqual(other.fixture, design)
            other.assembly.export_step(step)
            imported = backend().Assembly.load(str(step))
            self.assertEqual(imported.name, "WILLOW_Fit_study")
            parts = {p.name: p.shapes[0] for p in imported.children}
        self.assertEqual(len(parts), 8)
        self.assertTrue(all(s.isValid() for s in parts.values()))
        def cylinders(shape):
            return [f._geomAdaptor().Cylinder().Radius() for f in shape.Faces() if f.geomType() == "CYLINDER"]
        self.assertEqual(sum(abs(r-44.2) < 1e-6 for r in cylinders(parts["Impeller"])), 9)
        self.assertIn(44.95, [round(r, 3) for r in cylinders(parts["Shroud_and_stator"])])
        self.assertAlmostEqual(parts["Inlet_ring"].BoundingBox().xlen, 116, places=4)
        self.assertAlmostEqual(parts["Shroud_and_stator"].BoundingBox().ylen, 116, places=4)
        self.assertAlmostEqual(parts["Motor_shaft"].BoundingBox().xlen, 7, places=4)
        self.assertAlmostEqual(parts["Motor_case"].BoundingBox().xlen, 36.2, places=4)
        depth = parts["Spinner_screw"].BoundingBox().zmax-parts["Motor_shaft"].BoundingBox().zmin
        self.assertAlmostEqual(depth, 122.6, places=4)
        self.assertAlmostEqual(depth, design.layout().total_length, places=4)
        ends = {(round(e.arcCenter().y, 3), round(e.arcCenter().z, 3))
                for e in parts["Shroud_and_stator"].Edges()
                if e.geomType() == "CIRCLE" and abs(e.radius()-1.5) < 1e-6 and e.arcCenter().x > 0}
        self.assertTrue({(y, z) for y in (-53.6, -51.6, 51.6, 53.6) for z in (23, 31, 39, 47)} <= ends)
        # Inspect a radial section inside the rear housing for all six stator vanes.
        probe = backend().Solid.makeCylinder(30.0, 1).cut(backend().Solid.makeCylinder(29.9, 1))
        section = parts["Shroud_and_stator"].intersect(probe.translate((0, 0, 12)))
        self.assertEqual(len(section.Solids()), 6)
        self.assertAlmostEqual(parts["Shroud_and_stator"].intersect(parts["Impeller"]).Volume(), 0, places=5)


@unittest.skipUnless(HAS_CAD, "CadQuery required")
class DraftWorkbench(unittest.TestCase):
    def test_isolation_wireframe_cube_and_section_restore(self):
        import tkinter as tk
        from types import SimpleNamespace
        from willow_cad.desktop import FixtureEditor
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Desktop display unavailable")
        self.addCleanup(root.destroy)
        editor = FixtureEditor(root, EditorState())
        root.update()
        baseline = editor.state.fixture
        editor.select(ROTOR)
        editor.isolate_button.invoke()
        editor.mode.set("Wireframe")
        editor.queue_draw()
        root.update()
        actors = editor.viewport.actors
        self.assertEqual({k for k, (a, _, _) in actors.items() if a.GetVisibility()}, {"Impeller"})
        self.assertEqual(actors["Impeller"][0].GetProperty().GetRepresentation(), 1)
        faces = editor.canvas.find_withtag("view:Front")
        target = next(i for i in faces if editor.canvas.type(i) == "text")
        x, y = editor.canvas.coords(target)
        event = SimpleNamespace(num=1, x=round(x), y=round(y))
        editor.begin_drag(event)
        editor.pick(event)
        self.assertEqual(editor.view_name.get(), "Front")
        self.assertEqual(editor.state.fixture.revision, baseline.revision)
        editor.vars["blade_count"].set("10")
        self.assertTrue(editor.apply())
        editor.restore()
        self.assertEqual(editor.state.fixture, baseline)
        editor.select("Assembly")
        self.assertFalse(editor.isolate.get())

    def test_newest_edit_wins_and_invalid_draft_cannot_export(self):
        import tkinter as tk
        from willow_cad.desktop import FixtureEditor
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Desktop display unavailable")
        self.addCleanup(root.destroy)
        editor = FixtureEditor(root, EditorState())
        root.update()
        entered, release = Event(), Event()
        def delayed(candidate, previous):
            if candidate.parameters.blade_count == 9:
                entered.set()
                if not release.wait(8):
                    raise RuntimeError("Timed out waiting for the test draft")
            return build_preview(candidate, previous)
        self.addCleanup(release.set)
        with patch("willow_cad.desktop.build_preview", side_effect=delayed):
            editor.select(ROTOR)
            editor.vars["blade_count"].set("9")
            editor.regenerate()
            self.assertTrue(entered.wait(2))
            editor.vars["blade_count"].set("11")
            editor.regenerate()
            editor.select(HOUSING)
            release.set()
            deadline = time.monotonic()+15
            while (editor.active or editor.waiting) and time.monotonic() < deadline:
                root.update()
                time.sleep(.015)
        self.assertEqual(editor.state.fixture.parameters.blade_count, 11)
        self.assertEqual(len(editor.state.past), 1)
        editor.undo()
        self.assertEqual(editor.state.fixture, sample())
        editor.redo()
        self.assertEqual(editor.state.fixture.parameters.blade_count, 11)
        editor.vars["rotor_diameter_um"].set("200")
        with patch("willow_cad.desktop.filedialog.asksaveasfilename") as dialog:
            editor.export()
            dialog.assert_not_called()
        self.assertIn("Shroud", editor.message.get())
        self.assertEqual(editor.state.fixture.parameters.rotor_diameter_um, 90200)
