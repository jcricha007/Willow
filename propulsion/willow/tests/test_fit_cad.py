"""CAD-only checks. Run with requirements-cad.txt to exercise the solid backend."""

from dataclasses import replace
from itertools import combinations
from math import pi
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
import importlib.util
import subprocess
import sys

from willow_cad import POWERFUN_V2, drawing, sample, synthetic
from willow_cad.publish import publish
from willow_cad.cad import EDF_PART_IDS, MOUNT_REFERENCE_MM, PART_IDS, backend, build, geometry_key
from willow_cad.editor_state import EditorState, to_um

_HAS_CAD = importlib.util.find_spec("cadquery") is not None
_ROOT = Path(__file__).resolve().parents[1]
_DRAWING_PARTS = ("Shroud_and_stator", "Inlet_ring", "Motor_case", "Motor_end_bell",
                  "Motor_shaft", "Impeller", "Spinner", "Spinner_screw")


class PublicationTests(TestCase):
    def test_destination_created_during_staging_survives(self):
        with TemporaryDirectory() as td:
            staged, target = Path(td) / "pending", Path(td) / "destination"
            staged.write_bytes(b"complete")
            target.write_bytes(b"concurrent save")
            with self.assertRaises(FileExistsError):
                publish(staged, target, overwrite=False)
            self.assertEqual(target.read_bytes(), b"concurrent save")
            publish(staged, target, overwrite=True)
            self.assertEqual(target.read_bytes(), b"complete")


class FieldTests(TestCase):
    def test_millimeter_entry_does_not_round(self):
        for value, expected in (("50", 50_000), ("53.125", 53_125), ("0.001", 1), (" 90.0 ", 90_000)):
            with self.subTest(value=value):
                self.assertEqual(to_um(value), expected)
        for value in ("53.1251", "1e2", "NaN", "", "0,5", "1_000", "-1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                to_um(value)

    def test_source_revision_and_geometry_inputs_are_distinct(self):
        first = sample()
        renamed = replace(first, label="Renamed example")
        resized = replace(first, shroud_length_um=83_125)
        self.assertNotEqual(first.revision, renamed.revision)
        self.assertEqual(geometry_key(first), geometry_key(renamed))
        self.assertNotEqual(geometry_key(first), geometry_key(resized))


@skipUnless(_HAS_CAD, "CAD requirements not installed")
class CadTests(TestCase):
    def test_assembly_rejects_missing_extra_duplicate_shifted_and_open_parts(self):
        cq = backend()
        assembly = build(synthetic())
        with TemporaryDirectory() as td:
            path = Path(td) / "verified.step"
            assembly.export_step(path)
            prior = path.read_bytes()
            records = list(cq.Assembly.importStep(str(path)))
            shape, name, loc, color = records[0]
            inv = records[1:]
            shifted = cq.Location((0., 0., .02))
            extra = cq.Compound.makeCompound([shape, cq.Solid.makeBox(1, 1, 1)])
            bad = [inv, records + [records[0]], inv + [inv[0]],
                   inv + [(shape, name, shifted, color)], inv + [(extra, name, loc, color)],
                   inv + [(shape.Faces()[0], name, loc, color)]]
            for i, rows in enumerate(bad):
                with self.subTest(case=i), patch.object(cq.Assembly, "importStep", return_value=rows):
                    with self.assertRaisesRegex(RuntimeError, "STEP verification failed"):
                        assembly.export_step(path, overwrite=True)
                    self.assertEqual(path.read_bytes(), prior)
                    self.assertEqual(list(Path(td).iterdir()), [path])

    def test_assembly_rejects_mixed_units_before_publication(self):
        cq = backend()
        assembly = build(synthetic())
        with TemporaryDirectory() as td:
            path = Path(td) / "bad.step"
            export = cq.Assembly.export

            def wrong_units(obj, target, *args, **kwargs):
                export(obj, target, *args, **kwargs)
                saved = Path(target)
                data = saved.read_bytes()
                saved.write_bytes(data.replace(b"SI_UNIT(.MILLI.,.METRE.)", b"SI_UNIT($,.METRE.)", 1))

            with patch.object(cq.Assembly, "export", wrong_units):
                with self.assertRaisesRegex(RuntimeError, "millimetres"):
                    assembly.export_step(path)
            self.assertEqual(list(Path(td).iterdir()), [])

    def test_multi_body_slot_matches_per_solid_regardless_of_order(self):
        from willow_cad.cad import _compare_solids
        from willow_cad.hardware import component, substitute
        cq = backend()
        box = cq.Solid.makeBox(2, 3, 4)
        parts = [box.translate((x, 0, 0)) for x in (0, 10, 20)]
        group = cq.Compound.makeCompound(parts)
        _compare_solids(group, cq.Compound.makeCompound(parts[::-1]))
        # The overall bounds, solid count and total volume are unchanged.
        parts[1] = parts[1].translate((1, 0, 0))
        with self.assertRaisesRegex(ValueError, "changed"):
            _compare_solids(group, cq.Compound.makeCompound(parts))
        with TemporaryDirectory() as td:
            supplier = Path(td) / "vendor.step"
            cq.exporters.export(group, str(supplier))
            assembly = substitute(build(sample()), component(supplier, "Motor_case"),
                                  (1, 2, 3), (10, 12, 15))
            out = Path(td) / "fit.step"
            with self.assertRaisesRegex(ValueError, "requires one solid"):
                assembly.export_step(out, part="Motor_case")
            self.assertFalse(out.exists())
            assembly.export_step(out)
            data = cq.Assembly.importStep(str(out))
            self.assertEqual(len(data.children), 8)
            self.assertEqual(len(data.objects["Motor_case"].shapes[0].Solids()), 3)

    def test_all_part_exports_preserve_names_closed_solids_and_edited_dimensions(self):
        fixture = sample()
        edited = fixture.with_values("Edited", dict(fixture.values(), shroud_length_um=83125,
                                                   blade_count=10))
        assembly = EditorState(edited).assembly
        cq = backend()
        with TemporaryDirectory() as td:
            for name in _DRAWING_PARTS:
                with self.subTest(part=name):
                    path = Path(td) / (name + ".step")
                    assembly.export_step(path, part=name)
                    node, = cq.Assembly.load(str(path), importType="STEP").children
                    self.assertEqual(node.name, name)
                    self.assertIsNotNone(node.color)
                    solid, = cq.importers.importStep(str(path)).solids().vals()
                    self.assertTrue(solid.isValid() and solid.Volume() > 0)
                    self.assertTrue(all(shell.Closed() for shell in solid.Shells()))
                    if name == "Inlet_ring":
                        self.assertAlmostEqual(solid.BoundingBox().zmax, 83.125, places=4)
                    elif name == "Impeller":
                        tips = [f for f in solid.Faces() if f.geomType() == "CYLINDER"
                                and abs(f._geomAdaptor().Cylinder().Radius()-45.1) < 1e-5]
                        self.assertEqual(len(tips), 10)

    def test_failed_part_verification_preserves_destination(self):
        cq = backend()
        assembly = build(synthetic())
        with TemporaryDirectory() as td:
            path = Path(td) / "previous.step"
            path.write_bytes(b"previous")
            part = "Datum_block"
            original = assembly.shapes[-1]
            for name, shape in (("Wrong", original), (part, original.translate((0, 0, 1))),
                                (part, original.Faces()[0]), (part, cq.Solid.makeBox(1, 1, 1))):
                record = (shape, f"WILLOW_{part}/{name}", cq.Location(), None)
                with self.subTest(name=name), patch.object(cq.Assembly, "importStep", return_value=[record]):
                    with self.assertRaisesRegex(RuntimeError, "STEP verification failed"):
                        assembly.export_step(path, part=part, overwrite=True)
                    self.assertEqual(path.read_bytes(), b"previous")
                    self.assertEqual(list(Path(td).iterdir()), [path])

    def test_cli_part_selection_never_falls_back_to_assembly(self):
        from io import StringIO
        from willow_cad.__main__ import main
        with TemporaryDirectory() as td, patch("sys.stderr", new_callable=StringIO) as err:
            path = Path(td) / "datum block.stp"
            source = Path(td) / "original.json"
            source.write_bytes(synthetic().to_bytes())
            args = ["export", str(source), str(path), "--part"]
            self.assertEqual(main(args + ["Impeller"]), 2)
            self.assertIn("Datum_block", err.getvalue())
            self.assertFalse(path.exists())
            self.assertEqual(main(args + ["Datum_block"]), 0)
            solid, = backend().importers.importStep(str(path)).solids().vals()
            self.assertAlmostEqual(solid.BoundingBox().zmin, -5)
            self.assertEqual(main(args + ["Shroud_mockup"]), 2)

    def test_powerfun_drawing_dimensions_survive_step_round_trip(self):
        state = EditorState()
        self.assertEqual(state.fixture, sample())
        self.assertEqual(tuple(part[0] for part in state.preview), _DRAWING_PARTS)
        with TemporaryDirectory() as td:
            output = Path(td) / "Powerfun.step"
            state.assembly.export_step(output)
            imported = backend().Assembly.load(str(output), importType="STEP")
        self.assertEqual(imported.name, "Powerfun_PF-EDF-AM02_fit")
        self.assertEqual({part.name for part in imported.children}, set(_DRAWING_PARTS))
        parts = {}
        for node in imported.children:
            with self.subTest(part=node.name):
                self.assertIsNotNone(node.color)
                self.assertEqual(len(node.shapes), 1)
                self.assertEqual(len(node.shapes[0].Solids()), 1)
                self.assertTrue(node.shapes[0].isValid())
                parts[node.name] = node.shapes[0]

        case = parts["Motor_case"]
        bell = parts["Motor_end_bell"]
        shaft = parts["Motor_shaft"].BoundingBox()
        shroud = parts["Shroud_and_stator"]
        shell = shroud.BoundingBox()
        lip = parts["Inlet_ring"].BoundingBox()
        rotor = parts["Impeller"]
        for measured, drawing in ((shell.xlen, 98), (shell.ylen, 114.2), (shell.zmin, 0),
                                  (lip.xlen, 112), (lip.zmax-shell.zmin, 81.1),
                                  (rotor.BoundingBox().xlen, 90.2), (rotor.BoundingBox().ylen, 90.2),
                                  (case.BoundingBox().xlen, 35.2), (shaft.xlen, 6),
                                  (shaft.zmax-bell.BoundingBox().zmin, 80.7),
                                  (parts["Spinner_screw"].BoundingBox().zmax-shaft.zmin, 116.4)):
            self.assertAlmostEqual(measured, drawing, places=4)

        # Two semicircular ends of each slot on one of the flange faces.
        # Their separation plus the 3.5 mm cutter diameter gives 5.8 mm.
        slot_ends = {tuple(round(v, 3) for v in e.arcCenter().toTuple()[1:])
                     for e in shroud.Edges() if e.geomType() == "CIRCLE"
                     and abs(e.radius()-1.75) < 1e-5 and e.arcCenter().x > 0}
        self.assertEqual(slot_ends, {(y, z) for y in (-53.15, -50.85, 50.85, 53.15)
                                     for z in (23.3, 34.3, 45.3)})
        rail_edges = [e for e in shroud.Edges() if e.geomType() == "LINE"
                      and e.BoundingBox().ymax > 54.5 and e.BoundingBox().ylen > 1]
        self.assertEqual({round(e.Center().z, 3) for e in rail_edges}, {13.15, 55.45})

        def circle_centers(shape, radius):
            return {tuple(round(v, 3) for v in e.arcCenter().toTuple())
                    for e in shape.Edges() if e.geomType() == "CIRCLE" and abs(e.radius()-radius) < 1e-5}

        front_holes = circle_centers(case, 1.5)
        face_z = max(z for _, _, z in front_holes)
        self.assertEqual({(x, y) for x, y, z in front_holes if z == face_z},
                         {(0, 12.5), (0, -12.5), (12.5, 0), (-12.5, 0)})
        self.assertIn((0, 0, face_z), circle_centers(case, 15))  # Diameter 30 face
        self.assertAlmostEqual(face_z-bell.BoundingBox().zmin, 59.0, places=4)
        self.assertEqual(len({(x, y) for x, y, _ in circle_centers(bell, 1.25)}), 3)
        self.assertAlmostEqual(shaft.zmax-case.BoundingBox().zmax, 15.7, places=4)
        self.assertEqual({round(shaft.zmax-z, 3) for _, _, z in circle_centers(parts["Motor_shaft"], 2.5)},
                         {9.2, 14.2})
        # Each blade has one cylindrical tip face on the measured rotor diameter.
        tip_faces = [f for f in rotor.Faces() if f.geomType() == "CYLINDER"
                     and abs(f._geomAdaptor().Cylinder().Radius()-45.1) < 1e-5]
        self.assertEqual(len(tip_faces), 12)
        for one, two in combinations(parts, 2):
            with self.subTest(pair=(one, two)):
                self.assertAlmostEqual(parts[one].intersect(parts[two]).Volume(), 0, places=5)

    def test_edited_drawing_reopens_with_the_same_parts_and_lip_station(self):
        state = EditorState()
        state.apply(label="Bench EDF", outer="97.125", length="79", dummy="36")
        with TemporaryDirectory() as td:
            project = Path(td) / "my fan.json"
            state.save(project)
            other = EditorState(synthetic())
            other.open(project)
        self.assertEqual(other.fixture, state.fixture)
        self.assertEqual(other.fixture.reference, sample().reference)
        self.assertEqual(other.assembly.part_ids, _DRAWING_PARTS)
        lip_vertices = next(vertices for name, vertices, _ in other.preview if name == "Inlet_ring")
        self.assertAlmostEqual(max(z for x, y, z in lip_vertices), 79, places=4)

    def test_previous_powerfun_projects_rebuild_the_same_three_part_envelope(self):
        fixture = replace(drawing(), reference=POWERFUN_V2, geometry_revision=None,
                          shroud_length_um=81_000, motor_envelope_diameter_um=35_000)
        self.assertEqual(geometry_key(fixture),
                         "sha256:81878f6e198f41a60497be553c0fd443017b52c0732f7d4268c773e0dd9fd389")
        old = build(fixture)
        self.assertEqual(old.part_ids, EDF_PART_IDS)
        self.assertEqual(len(old.shapes), 3)
        self.assertAlmostEqual(old.shapes[0].BoundingBox().zlen, 81, places=4)

    def test_reference_refuses_undersized_shroud(self):
        state = EditorState()
        previous = state.preview
        with self.assertRaisesRegex(ValueError, "Shroud OD"):
            state.apply(label="Bad fit", outer="90", length="81", dummy="35")
        self.assertIs(state.preview, previous)

    def test_edit_preview_save_and_step_are_consistent(self):
        state = EditorState(synthetic())
        self.assertEqual(geometry_key(state.fixture),
                         "sha256:cd238ea27259d8f2eb9f7e679203951ec748a9cf55883d993094366f4088b01f")
        first = state.assembly
        self.assertEqual(MOUNT_REFERENCE_MM, (0, 0, 0))
        self.assertEqual(tuple(n for n, *_ in state.preview), PART_IDS)
        self.assertAlmostEqual(max(z for x, y, z in state.preview[0][1]), 50)
        state.apply(label=first.fixture.label, outer="90", length="53.125", dummy="25")
        edited = state.assembly
        self.assertAlmostEqual(max(z for x, y, z in state.preview[0][1]), 53.125)
        # Mesh-based bounding boxes can be padded by tessellation tolerance.
        self.assertAlmostEqual(min(v.Center().z for v in edited.shapes[0].Vertices()), 0, places=5)
        for index in (1, 2):
            a, b = first.shapes[index], edited.shapes[index]
            self.assertAlmostEqual(a.Volume(), b.Volume())
            self.assertEqual(a.Center().toTuple(), b.Center().toTuple())
        with TemporaryDirectory() as td:
            project = Path(td) / "saved fit.json"
            output = Path(td) / "edited fit.stp"
            state.save(project)
            other = EditorState()
            other.open(project)
            self.assertEqual(other.fixture, edited.fixture)
            self.assertAlmostEqual(max(z for x, y, z in other.preview[0][1]), 53.125)
            other.assembly.export_step(output)
            self.assertTrue(all(name in output.read_text(encoding="ascii") for name in PART_IDS))
            cq = backend()
            solids = cq.importers.importStep(str(output)).solids().vals()
            self.assertEqual(len(solids), 3)
            self.assertTrue(all(solid.isValid() for solid in solids))
            shroud = max(solids, key=lambda shape: shape.BoundingBox().zlen)
            self.assertAlmostEqual(shroud.BoundingBox().zmin, 0, places=5)
            self.assertAlmostEqual(shroud.BoundingBox().zlen, 53.125, places=5)

    def test_invalid_edit_and_tessellation_failure_keep_last_preview(self):
        state = EditorState()
        previous = state.fixture, state.assembly, state.preview
        with self.assertRaises(ValueError):
            state.apply(label="Test", outer="98", length="0.001", dummy="35")
        with patch("willow_cad.cad.FitAssembly.triangles", side_effect=RuntimeError("preview refused")):
            with self.assertRaisesRegex(RuntimeError, "preview refused"):
                state.apply(label="Test", outer="98", length="83.125", dummy="35.2")
        self.assertEqual((state.fixture, state.assembly, state.preview), previous)

    def test_label_only_edit_reuses_solid_and_preview(self):
        state = EditorState()
        solid, preview = state.assembly.shapes, state.preview
        state.apply(label="Renamed", outer="98", length="81.1", dummy="35.2")
        self.assertIs(state.assembly.shapes, solid)
        self.assertIs(state.preview, preview)

    def test_saves_refuse_clobber_and_failed_export_preserves_existing_file(self):
        state = EditorState()
        with TemporaryDirectory() as td:
            project = Path(td) / "design.json"
            output = Path(td) / "keep.step"
            state.save(project)
            output.write_bytes(b"do not overwrite")
            with self.assertRaises(FileExistsError):
                state.assembly.export_step(output)
            with patch.object(backend().Assembly, "export", side_effect=RuntimeError("writer stopped")):
                with self.assertRaisesRegex(RuntimeError, "writer stopped"):
                    state.assembly.export_step(output, overwrite=True)
            self.assertEqual(output.read_bytes(), b"do not overwrite")
            self.assertEqual(set(Path(td).iterdir()), {project, output})
            external = replace(state.fixture, label="External edit").to_bytes()
            project.write_bytes(external)
            with self.assertRaisesRegex(ValueError, "on disk changed"):
                state.save(project, overwrite=True)
            self.assertEqual(project.read_bytes(), external)

    def test_export_cli_works_in_a_path_with_spaces_and_refuses_overwrite(self):
        with TemporaryDirectory() as td:
            project = Path(td) / "fixture é.json"
            output = Path(td) / "result with spaces.step"
            project.write_bytes(sample().to_bytes())
            command = [sys.executable, "-m", "willow_cad", "export", str(project), str(output)]
            result = subprocess.run(command, cwd=_ROOT, capture_output=True, check=True)
            self.assertFalse(result.stdout)
            original = output.read_bytes()
            refused = subprocess.run(command, cwd=_ROOT, capture_output=True)
            self.assertEqual(refused.returncode, 2)
            self.assertEqual(output.read_bytes(), original)
            self.assertEqual(project.read_bytes(), sample().to_bytes())


@skipUnless(_HAS_CAD, "CAD requirements not installed")
class DesktopTests(TestCase):
    def test_part_menu_tracks_active_design_and_applies_only_valid_edits(self):
        import tkinter as tk
        from willow_cad.desktop import FixtureEditor
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Desktop display unavailable")
        self.addCleanup(root.destroy)
        self.addCleanup(root.update_idletasks)
        root.withdraw()
        editor = FixtureEditor(root, EditorState(), hosted=True)
        menu = editor.part_menu
        self.assertEqual(menu.index("end"), 7)
        with TemporaryDirectory() as td:
            out = Path(td) / "lip.step"
            editor.vars["shroud_length_um"].set("83.125")
            with patch("willow_cad.desktop.filedialog.asksaveasfilename", return_value=str(out)) as dialog:
                menu.invoke("Inlet ring")
                self.assertTrue(dialog.call_args.kwargs["initialfile"].endswith("_Inlet_ring.step"))
                solid, = backend().importers.importStep(str(out)).solids().vals()
                self.assertAlmostEqual(solid.BoundingBox().zmax, 83.125, places=4)
                self.assertTrue(editor.dirty())
                editor.vars["shroud_length_um"].set("0")
                menu.invoke("Inlet ring")
                dialog.assert_called_once()
            editor.state.apply_fixture(synthetic())
            editor.show_fields()
            self.assertEqual(menu.index("end"), 2)
            self.assertEqual(menu.entrycget(2, "label"), "Datum block")
            editor.undo()
            self.assertEqual(menu.index("end"), 7)

    def test_desktop_applies_measured_edit_and_keeps_preview_on_invalid_entry(self):
        try:
            import tkinter as tk
            from willow_cad.desktop import FixtureEditor
        except ImportError:
            self.skipTest("Tk not installed")
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Desktop display unavailable")
        self.addCleanup(root.destroy)
        editor = FixtureEditor(root, EditorState())
        root.update()
        self.assertGreater(len(editor.canvas.find_all()), 1)
        self.assertEqual(editor.heading.get(), "Powerfun 90 mm EDF")
        self.assertIn("B07MVV5L5N", editor.spec.get())
        for pitch, expected in ((pi/2, (0, 0, -1)), (0, (-1, 0, 0)), (-pi/2, (0, 0, 1))):
            editor.set_view(0, pitch)
            root.update()
            direction = editor.viewport.camera.GetDirectionOfProjection()
            for coordinate, target in zip(direction, expected, strict=True):
                self.assertAlmostEqual(coordinate, target)
        editor.fit_view()
        with TemporaryDirectory() as td:
            old = Path(td) / "old.json"
            old.write_bytes(synthetic().to_bytes())
            with patch("willow_cad.desktop.filedialog.askopenfilename", return_value=str(old)):
                editor.open()
            self.assertEqual(editor.heading.get(), "Synthetic fit fixture")
            self.assertNotIn("Powerfun", editor.spec.get())
            editor.new()
            self.assertIsNone(editor.state.path)
            self.assertEqual(editor.state.fixture, sample())
            self.assertFalse(editor.dirty())
            self.assertEqual(old.read_bytes(), synthetic().to_bytes())
        editor.inputs[2].set("83.125")
        self.assertTrue(editor.apply())
        root.update()
        self.assertEqual(editor.state.fixture.shroud_length_um, 83_125)
        editor.inputs[2].set("0")
        self.assertFalse(editor.apply())
        lip_vertices = next(vertices for name, vertices, _ in editor.state.preview if name == "Inlet_ring")
        self.assertAlmostEqual(max(z for x, y, z in lip_vertices), 83.125, places=4)
