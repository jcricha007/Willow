import unittest
from importlib.util import find_spec


@unittest.skipUnless(find_spec("cadquery") and find_spec("tkinter"), "CAD desktop required")
class Inspection(unittest.TestCase):
    def test_clip_explode_measure_reset(self):
        from willow_cad.editor_state import EditorState
        from willow_cad.inspection import View, measure
        from willow_cad.viewport import Viewport
        state = EditorState()
        raw = state.fixture.to_bytes()
        v = Viewport()
        self.addCleanup(v.close)
        args = (state.preview, 340, 300, .6, .4, 1.)
        original = v.rgb(*args)
        hidden = "Spinner"
        view = View((hidden,), "Y", 1., True, 35.)
        result = v.rgb(*args, inspection=view)
        self.assertFalse((result == original).all())
        self.assertFalse(v.actors[hidden][0].GetVisibility())
        for actor, edge, _ in v.actors.values():
            self.assertEqual(actor.GetPosition(), edge.GetPosition())
            self.assertNotEqual(actor.GetPosition()[2], 0)
            if v.window is not None:
                self.assertEqual(actor.GetMapper().GetNumberOfClippingPlanes(), 1)
        # Hold visibility and explosion fixed to isolate the effect of the plane.
        unclipped = v.rgb(*args, inspection=View((hidden,), gap=35.))
        self.assertTrue((unclipped != result).any())
        size, volume, gap = measure(state.assembly, "Motor_shaft", "Spinner")
        self.assertAlmostEqual(size[0], 6., places=3)
        self.assertGreater(volume, 0)
        self.assertAlmostEqual(gap, 11.1, places=3)
        restored = v.rgb(*args)
        for actor, edge, _ in v.actors.values():
            self.assertTrue(actor.GetVisibility())
            self.assertEqual(actor.GetPosition()[2], 0)
            if v.window is not None:
                self.assertEqual(actor.GetMapper().GetNumberOfClippingPlanes(), 0)
        self.assertLess(abs(original.astype(float) - restored).mean(), .2)
        self.assertEqual(state.fixture.to_bytes(), raw)
