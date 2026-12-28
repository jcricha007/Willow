from dataclasses import replace
from importlib.util import find_spec
import unittest

from willow_cad import sample, FitEnvelope
from willow_cad.mass import Assignment, materials, properties


class MassTests(unittest.TestCase):
    def test_invalid_or_duplicate_inputs(self):
        for bad in (True, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                Assignment("Impeller", bad)
        pin = Assignment("Impeller", 10)
        with self.assertRaises(ValueError):
            replace(sample(), assignments=(pin, pin))

    @unittest.skipUnless(find_spec("skyfall") and find_spec("cadquery"), "suite CAD required")
    def test_real_catalog_pin_and_offline_reopen(self):
        from willow_cad.editor_state import EditorState
        from willow_cad.cad import geometry_key
        state = EditorState()
        original = state.fixture
        card = next(iter(materials()[0].values()))
        pin = Assignment.from_card("Impeller", card)
        state.apply_fixture(replace(original, assignments=(pin,)))
        rows, missing, result = properties(state.assembly)
        self.assertIsNone(result)
        self.assertEqual(len(missing), 7)
        self.assertAlmostEqual(rows["Impeller"][0], state.assembly.shapes[5].Volume()*pin.density/1e6)
        self.assertEqual(geometry_key(original), geometry_key(state.fixture))
        self.assertNotEqual(original.revision, state.fixture.revision)
        self.assertEqual(FitEnvelope.from_bytes(state.fixture.to_bytes()), state.fixture)
        state.history()
        self.assertEqual(state.fixture, original)

    @unittest.skipUnless(find_spec("cadquery"), "CAD required")
    def test_uniform_blocks_and_parallel_axis(self):
        from willow_cad.cad import backend
        from types import SimpleNamespace
        cq = backend()
        a = cq.Workplane().box(2, 4, 6).val()
        data = SimpleNamespace(assignments=(Assignment("Impeller", 48), Assignment("Motor_case", 48)))
        assembly = SimpleNamespace(fixture=data, shapes=(a, a.translate((10,0,0))),
                                   part_ids=("Impeller", "Motor_case"))
        mass, center, tensor, rotor = properties(assembly)[2]
        self.assertEqual(mass, 96)
        self.assertAlmostEqual(center[0], 5)
        self.assertAlmostEqual(tensor[2,2], 2*(80+48*25))
        self.assertAlmostEqual(rotor, 80)
