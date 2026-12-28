"""Presentation choices must never change the EDF design or its export data."""
from importlib.util import find_spec
from pathlib import Path
import unittest
from unittest.mock import patch


@unittest.skipUnless(find_spec("tkinter"), "Tk required")
class BrandingTests(unittest.TestCase):
    def test_primary_text_and_actions_have_clear_contrast(self):
        from willow_cad.branding import DARK, LIGHT, HUNTER, WHITE

        def luminance(color):
            channels = [n/255 for n in bytes.fromhex(color[1:])]
            linear = [c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4 for c in channels]
            return sum(v*w for v, w in zip(linear, (.2126, .7152, .0722)))

        for p in (DARK, LIGHT):
            for ink, paper in ((p.text, p.panel), (p.secondary, p.panel), (p.accent, p.canvas),
                               (p.on_accent, p.accent), (WHITE, HUNTER), (WHITE, p.band)):
                lo, hi = sorted((luminance(ink), luminance(paper)))
                self.assertGreaterEqual((hi + .05)/(lo + .05), 4.5, (ink, paper))

    def window(self):
        import tkinter as tk
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        self.addCleanup(root.update_idletasks)
        return root

    def test_missing_logo_keeps_text_available(self):
        from willow_cad import branding
        root = self.window()
        self.assertIsNotNone(branding.load_mark(root))
        with patch.object(branding, "LOGO", Path(__file__).with_name("missing.png")):
            self.assertIsNone(branding.load_mark(root))

    @unittest.skipUnless(find_spec("cadquery"), "CadQuery required")
    def test_switch_preserves_draft_camera_selection_and_mesh_at_high_dpi(self):
        from tkinter import ttk
        from willow_cad.branding import DARK, LIGHT, HUNTER
        from willow_cad.desktop import FixtureEditor
        from willow_cad.editor_state import EditorState
        from willow_cad.parameters import ROTOR

        root = self.window()
        root.tk.call("tk", "scaling", 2)
        editor = FixtureEditor(root, EditorState())
        root.geometry("900x570")
        editor.select(ROTOR)
        editor.mode.set("Wireframe")
        editor.isolate_button.invoke()
        editor.zoom_view(True)
        root.update()
        self.assertIsNotNone(editor.logo)
        self.assertEqual(editor.theme, LIGHT)
        self.assertEqual(editor.canvas["background"], "#FFFFFF")
        study_buttons = [item for item in editor.file_button.master.winfo_children()
                         if isinstance(item, ttk.Button) and item.cget("text") in ("Hardware", "Bench")]
        self.assertEqual(len(study_buttons), 2)
        for button in (*study_buttons, *editor.theme_buttons.values(), editor.native_button,
                       editor.isolate_button, editor.view_box, editor.file_button):
            self.assertTrue(button.winfo_ismapped())
            self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
        actor = editor.viewport.actors["Impeller"][0]
        mesh = editor.state.preview
        initial = editor.state.fixture.to_bytes()
        editor.vars["blade_count"].set("unfinished")
        generation = editor.generation
        for mode, p in (("Dark", DARK), ("Light", LIGHT)):
            editor.theme_buttons[mode].invoke()
            root.update_idletasks()
            self.assertEqual(editor.theme, p)
            self.assertEqual(editor.canvas["background"], p.canvas)
            self.assertEqual(editor.form["background"], p.panel)
            self.assertEqual(ttk.Style(root).lookup("Treeview", "background", ("selected",)), HUNTER)
            self.assertIs(editor.state.preview, mesh)
            self.assertIs(editor.viewport.actors["Impeller"][0], actor)
            wire = 1. if p == DARK else 0.
            self.assertEqual(actor.GetProperty().GetDiffuseColor(), (wire,) * 3)
            self.assertEqual(editor.group, ROTOR)
            self.assertTrue(editor.isolate.get())
            self.assertAlmostEqual(editor.zoom, 1.12)
            self.assertEqual(editor.generation, generation)
            self.assertEqual(editor.vars["blade_count"].get(), "unfinished")
            self.assertEqual(editor.state.fixture.to_bytes(), initial)
            self.assertFalse(editor.state.past)
        root.geometry("1350x820")
        root.update()
        self.assertEqual(editor.native_button.master.grid_info()['row'], 0)

    @unittest.skipUnless(find_spec("cadquery"), "CadQuery required")
    def test_shaded_parts_and_selection_stay_monochrome(self):
        from willow_cad.branding import DARK, LIGHT
        from willow_cad.editor_state import EditorState
        from willow_cad.viewport import Viewport

        preview = EditorState().preview
        viewport = Viewport()
        self.addCleanup(viewport.close)
        for theme in (LIGHT, DARK):
            viewport.set_theme(theme)
            pixels = viewport.rgb(preview, 360, 280, .8, .3, 1., selected=("Impeller",))
            self.assertEqual(bytes(pixels[0, 0]), bytes.fromhex(theme.canvas[1:]))
            for part, (actor, edges, _) in viewport.actors.items():
                color = actor.GetProperty().GetDiffuseColor()
                self.assertEqual(len(set(color)), 1, part)
                self.assertTrue(color[0] < .2 if theme == LIGHT else color[0] > .9, part)
                self.assertEqual(len(set(edges.GetProperty().GetColor())), 1, part)
                self.assertEqual(edges.GetProperty().GetLineWidth() > 1, part == "Impeller")
