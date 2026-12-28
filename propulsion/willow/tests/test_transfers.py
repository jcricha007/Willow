from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from willow_cad import sample
from willow_cad.installation import configure, Installation, Duct
from willow_cad.transfers import export_component, operating_map
from test_performance import RAW, record

MOVING = b"throttle_pct,voltage_v,current_a,thrust_n,rpm,airspeed_m_s\n0,24,0,0,0,10\n50,22,10,4,11000,10\n"
ARGS = dict(throttle=50, altitude_m=100, reduction_pct=10, installed_net=True)


class Transfers(unittest.TestCase):
    def test_map(self):
        data = operating_map([record(MOVING), record()], [RAW, MOVING], **ARGS)
        self.assertEqual(data["speeds_m_s"], [0, 10])
        self.assertEqual(data["net_thrust_n"], [[6, 4]])
        self.assertEqual(data["thrust_reduction_fraction"], .1)
        self.assertIn(sha256(RAW).hexdigest(), data["source"])

    def test_refusals(self):
        for changes in (dict(installed_net=False), dict(throttle=75), dict(altitude_m=-1),
                        dict(reduction_pct=100)):
            with self.assertRaises(ValueError):
                operating_map([record()], [RAW], **(ARGS | changes))
        with self.assertRaises(ValueError):
            operating_map([record()], [MOVING], **ARGS)
        with self.assertRaises(ValueError):
            operating_map([record(), record()], [RAW, RAW], **ARGS)
        other = record(MOVING)
        other["hardware"]["motor"]["name"] = "Other"
        with self.assertRaises(ValueError):
            operating_map([other, record()], [MOVING, RAW], **ARGS)

    @unittest.skipUnless(find_spec("cadquery"), "CAD required")
    def test_duct_datum_and_bundle(self):
        from willow_cad.cad import build
        fixture = configure(sample(), Installation(exhaust=Duct(35000, 86000, 1500)))
        assembly = build(fixture)
        with TemporaryDirectory() as directory:
            path = Path(directory)/"bundle"
            info = export_component(assembly, "Exhaust", path, .8)
            self.assertEqual(info["ports"]["outlet"], dict(z_m=-.035, bore_m=.086))
            self.assertEqual(info["ports"]["inlet"]["z_m"], 0)
            self.assertEqual((path/"design.json").read_bytes(), fixture.to_bytes())
            self.assertEqual(json.loads((path/"anvil.json").read_bytes())["mesh_size_m"], .0008)
            for name, digest in info["sha256"].items():
                self.assertEqual(sha256((path/name).read_bytes()).hexdigest(), digest)
            with self.assertRaises(FileExistsError):
                export_component(assembly, "Exhaust", path, .8)
