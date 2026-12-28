"""SolidWorks export contracts that can run without a CAD license."""

from contextlib import nullcontext
from importlib.util import find_spec
import json
from math import dist
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, get_ident
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from willow_cad import drawing, sample
from willow_cad import solidworks as sw
from willow_cad.powerfun import PARTS
from willow_cad.sw_features import _local, validate_body


class NativeChecks(unittest.TestCase):
    def test_coordinates_use_sketch_axes_and_meters(self):
        top = (1, 0, 0, 0, 0, 1, 0, -1, 0, 0, 0, 0, 1, 0, 0, 0)
        self.assertLess(dist(_local((49, 0, 81.1), top), (.049, -.0811, 0)), 1e-12)
        self.assertLess(dist(_local((49, 0, 81.1), None), (.049, 0, .0811)), 1e-12)
        with self.assertRaisesRegex(RuntimeError, "datum"):
            _local((49, 3, 81.1), top)

    def test_wrong_or_faulty_bodies_cannot_pass(self):
        body = NS(Check3=None, GetMassProperties=lambda density: [0, 0, 0, 1000e-9])
        doc = NS(GetBodies2=lambda kind, visible: [] if kind else [body])
        self.assertAlmostEqual(validate_body(doc, "Motor_case", 1000), 1000)
        with self.assertRaisesRegex(RuntimeError, "volume"):
            validate_body(doc, "Motor_case", 1200)
        body.Check3 = NS(Count=1)
        with self.assertRaisesRegex(RuntimeError, "fault"):
            validate_body(doc, "Motor_case", 1000)
        doc.GetBodies2 = lambda kind, visible: [body, body]
        with self.assertRaisesRegex(RuntimeError, "one solid"):
            validate_body(doc, "Motor_case", 1000)

    def test_assembly_rejects_unresolved_moved_or_floating_parts(self):
        paths = [Path(name+".SLDPRT") for name, _ in PARTS]
        components = [NS(GetPathName=lambda p=path: str(p), IsFixed=lambda: True,
                         Transform2=NS(ArrayData=list(sw._IDENTITY))) for path in paths]
        doc = NS(GetComponents=lambda top: components)
        sw._check_components(doc, paths, fixed=True)
        components[1].Transform2.ArrayData[9] = .001
        with self.assertRaisesRegex(RuntimeError, "datum"):
            sw._check_components(doc, paths, fixed=True)
        components[1].Transform2.ArrayData[9] = 0.
        components[1].IsFixed = lambda: False
        with self.assertRaisesRegex(RuntimeError, "fixed"):
            sw._check_components(doc, paths, fixed=True)
        components.pop()
        with self.assertRaisesRegex(RuntimeError, "eight"):
            sw._check_components(doc, paths, fixed=True)

    def test_switching_documents_or_existing_destination_blocks_save_and_close(self):
        doc = NS(GetTitle=lambda: "Part1", GetPathName=lambda: "", SaveAs3=Mock())
        app = NS(ActiveDoc=NS(GetTitle=lambda: "My work"), CloseDoc=Mock())
        with TemporaryDirectory() as td:
            path = Path(td)/"part.SLDPRT"
            with self.assertRaisesRegex(RuntimeError, "active"):
                sw._save_new(app, doc, path, close=True)
            app.ActiveDoc = doc
            path.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                sw._save_new(app, doc, path, close=True)
            self.assertEqual(path.read_bytes(), b"existing")
        doc.SaveAs3.assert_not_called()
        app.CloseDoc.assert_not_called()

    def test_legacy_design_does_not_contact_solidworks(self):
        with TemporaryDirectory() as td, patch.object(sw, "_session") as session:
            with self.assertRaisesRegex(ValueError, "parametric EDF"):
                sw.export_native(NS(fixture=drawing()), td)
            session.assert_not_called()
            self.assertEqual(list(Path(td).iterdir()), [])

    def test_failed_part_preserves_snapshot_and_never_claims_verification(self):
        parts = tuple(NS(name=name) for name, _ in PARTS)
        with TemporaryDirectory() as td, patch.object(sw, "_template"), patch.object(sw, "_new"), \
                patch.object(sw, "PartWriter", side_effect=RuntimeError("Rejected sketch")), \
                patch.object(sw, "_save_new") as save:
            with self.assertRaisesRegex(RuntimeError, "Rejected sketch"):
                sw._write(None, Path(td), sample(), parts, [1.]*8, lambda text: None)
            folder, = Path(td).iterdir()
            self.assertEqual((folder/"design.json").read_bytes(), sample().to_bytes())
            self.assertIn("Rejected sketch", (folder/"export.log").read_text(encoding="utf-8"))
            self.assertFalse((folder/"verified.json").exists())
            save.assert_not_called()

    def test_repeat_exports_create_separate_packages_and_record_feature_checks(self):
        parts = tuple(NS(name=name) for name, _ in PARTS)
        assembly = NS(fixture=sample(), part_ids=tuple(p.name for p in parts),
                      shapes=[NS(Volume=lambda: 1.) for _ in parts])
        app = NS(RevisionNumber=lambda: "35.0")
        writer = NS(names=["Revolve"], build=lambda part, volume, progress: volume)
        with TemporaryDirectory() as td, patch.object(sw, "_session", return_value=nullcontext(app)), \
                patch.object(sw, "_template"), patch.object(sw, "plan", return_value=parts), \
                patch.object(sw, "_new"), patch.object(sw, "PartWriter", return_value=writer), \
                patch.object(sw, "_insert_parts"), patch.object(sw, "_check_components"), \
                patch.object(sw, "_save_new", side_effect=lambda app, doc, path, **kw: path.touch(exist_ok=False)):
            a, b = (sw.export_native(assembly, td) for _ in range(2))
            self.assertNotEqual(a.parent, b.parent)
            for target in (a, b):
                self.assertEqual(len(list(target.parent.glob("*.SLDPRT"))), 8)
                self.assertTrue(target.is_file())
                report = json.loads((target.parent/"verified.json").read_text(encoding="utf-8"))
                self.assertEqual(report["assembly"], target.name)
                self.assertEqual(tuple(report["parts"]), assembly.part_ids)
                self.assertEqual(report["revision"], sample().revision)


@unittest.skipUnless(find_spec("cadquery"), "CadQuery required")
class NativeUI(unittest.TestCase):
    def test_toolbar_commits_valid_edits_once_and_handles_failure(self):
        import tkinter as tk
        from willow_cad.desktop import FixtureEditor
        from willow_cad.editor_state import EditorState
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Desktop display unavailable")
        self.addCleanup(root.destroy)
        self.addCleanup(root.update_idletasks)
        root.withdraw()
        editor = FixtureEditor(root, EditorState())
        here = get_ident()
        release = Event()
        self.addCleanup(release.set)
        seen = []

        def write(assembly, folder, progress):
            seen.append((get_ident(), assembly.fixture, folder))
            progress("Testing part")
            release.wait(5)
            raise RuntimeError("SolidWorks is busy")

        with patch("willow_cad.desktop.filedialog.askdirectory", return_value="output") as dialog, \
                patch("willow_cad.desktop.export_native", side_effect=write) as export, \
                patch("willow_cad.desktop.messagebox.showerror") as error:
            editor.vars["shroud_length_um"].set("bad")
            editor.native_button.invoke()
            dialog.assert_not_called()
            editor.vars["shroud_length_um"].set("83.125")
            editor.native_button.invoke()
            self.assertTrue(editor.native_button.instate(["disabled"]))
            editor.send_to_solidworks()
            dialog.assert_called_once()
            editor.close()
            self.assertTrue(root.winfo_exists())
            release.set()
            deadline = time.monotonic()+10
            while editor.native_job and time.monotonic() < deadline:
                root.update()
                time.sleep(.02)
            export.assert_called_once()
            error.assert_called_once()
            thread, design, folder = seen[0]
            self.assertNotEqual(thread, here)
            self.assertEqual(folder, Path("output"))
            self.assertEqual(design.shroud_length_um, 83125)
            self.assertTrue(editor.native_button.instate(["!disabled"]))
            self.assertTrue(editor.dirty())
