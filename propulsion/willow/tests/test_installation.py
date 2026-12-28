from dataclasses import replace
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from willow_cad import FitEnvelope, sample
from willow_cad.installation import Equipment, Duct, Installation, configure
from willow_cad.hardware import Library
from willow_cad.mass import Assignment


def package():
    library = Library().add("M", dict(kind="motor", kv=1450, limit_a=55)).add(
        "E", dict(kind="esc", limit_a=60, max_v=25.2)).add(
        "B", dict(kind="battery", cells=6, mah=4000, c_rate=10))
    equipment = Equipment.select(library, ["M", "E", "B"], 25200,
                                 (20000, 28000, 60000, 67000, 0, 30000),
                                 (35000, 45000, 110000, -78000, 0, 25000))
    return Installation(equipment, Duct(65000, 108000, 1400),
                        Duct(35000, 86000, 1500), Duct(95000, 77000, 1200))


class InstallationTests(unittest.TestCase):
    def test_offline_hardware_and_limits(self):
        p = package()
        design = configure(sample(), p)
        self.assertEqual(FitEnvelope.from_bytes(design.to_bytes()), design)
        self.assertIn("40 A", p.equipment.summary())
        self.assertIn("WARNING", replace(p.equipment, pack_mv=26000).summary())
        bad = json.loads(design.to_bytes())
        bad["installation"]["equipment"]["cells"] = True
        with self.assertRaises(ValueError):
            FitEnvelope.from_bytes(json.dumps(bad).encode())
        with self.assertRaises(ValueError):
            configure(sample(), replace(p, exhaust=Duct(50000, 32000, 1200)))
        assigned = replace(design, assignments=(Assignment("ESC", 44), Assignment("Impeller", 12)))
        self.assertEqual(configure(assigned, Installation()).assignments, (Assignment("Impeller", 12),))

    @unittest.skipUnless(find_spec("cadquery"), "CAD required")
    def test_stack_edits_export_and_collision_rollback(self):
        from willow_cad.editor_state import EditorState
        state = EditorState()
        original = state.assembly
        p = package()
        state.apply_fixture(configure(state.fixture, p))
        self.assertEqual(len(state.preview), 13)
        self.assertIs(original.shapes[0], state.assembly.shapes[0])
        from willow_cad.cad import _bounds
        self.assertAlmostEqual(_bounds(state.assembly.shapes[-1])[2], -130, places=5)
        self.assertAlmostEqual(_bounds(state.assembly.shapes[-3])[5], 146.1, places=5)
        with TemporaryDirectory() as tmp:
            state.assembly.export_step(Path(tmp)/"installed.step")
            state.assembly.export_step(Path(tmp)/"tube.step", part="Thrust_tube")
        good = state.assembly
        hit = replace(p.equipment, esc_box=p.equipment.battery_box)
        with self.assertRaisesRegex(ValueError, "overlap"):
            state.apply_fixture(configure(state.fixture, replace(p, equipment=hit)))
        self.assertIs(state.assembly, good)
        state.history()
        self.assertEqual(state.fixture, sample())
        state.history(redo=True)
        self.assertEqual(len(state.preview), 13)
