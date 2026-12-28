import csv
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from willow_cad import FitEnvelope, sample
from willow_cad.commercial import (MODELS, compare_supplier, inspect_sheet, reference, study,
                                   supplier_deltas, write_sheet)
from test_performance import RAW, record


class Commercial(unittest.TestCase):
    def test_supplier_records(self):
        self.assertAlmostEqual(reference("2W20")["thrust_n"], 13.2389775)
        self.assertEqual(reference("2W22")["thrust_n"], 11.8)
        self.assertIsNone(reference("2W23")["published_w"])
        self.assertTrue(any(supplier_deltas(sample()).values()))
        for key in MODELS:
            fixture = study(key)
            self.assertEqual(FitEnvelope.from_bytes(fixture.to_bytes()), fixture)
            self.assertFalse(any(supplier_deltas(fixture).values()))

    @unittest.skipUnless(find_spec("cadquery"), "CAD required")
    def test_supplier_solid(self):
        from willow_cad.cad import build
        # All three variants share geometry.
        assembly = build(study("2W22"))
        self.assertEqual(len(assembly.shapes), 8)
        self.assertTrue(all(s.isValid() and s.Volume()>0 for s in assembly.shapes))

    def test_point(self):
        run = record()
        run["design"] = study("2W20").to_bytes().decode()
        run["hardware"]["battery"]["ratings"]["cells"] = 4
        data = compare_supplier("2W20", run, RAW, 100, confirmed=True)
        self.assertAlmostEqual(data["observed_minus_supplier"]["thrust_n"], 14-1.35*9.80665)
        self.assertEqual(data["observed_minus_supplier"]["power_w"], -222)
        for key, throttle, confirmed in (("2W23",100,True), ("2W22",100,True),
                                         ("2W20",100,False), ("2W20",75,True)):
            with self.assertRaises(ValueError):
                compare_supplier(key, run, RAW, throttle, confirmed=confirmed)
        with self.assertRaises(ValueError):
            compare_supplier("2W20", run, RAW+b"\n", 100, confirmed=True)

    def test_inspection(self):
        fixture = study("2W20")
        with TemporaryDirectory() as folder:
            path = Path(folder)/"sheet.csv"
            write_sheet(path, fixture)
            with path.open(newline="") as stream:
                rows = list(csv.reader(stream))
        def sheet():
            return ("\n".join(",".join(row) for row in rows)+"\n").encode()
        def read(design=fixture):
            return inspect_sheet(design, sheet(), "unit 4", "2026-12-18")
        with self.assertRaises(ValueError):
            read()
        rows[1][3:] = ["69.1", "0.1", "gauge 1"]
        rows[2][3:] = ["71.89", "0.1", "gauge 2"]
        report = read()
        self.assertEqual(report["csv_sha256"], sha256(sheet()).hexdigest())
        self.assertEqual(report["outside_tolerance"], ["housing_od_mm"])
        self.assertEqual(len(report["unmeasured"]), 6)
        self.assertIsNone(report["concentric_radial_gap_mm"])
        rows[5][3:] = ["69.2", "0.2", "caliper"]
        self.assertEqual(read()["concentric_radial_gap_mm"], -.05)
        with self.assertRaises(ValueError):
            read(sample())
        rows.append(rows[1])
        with self.assertRaises(ValueError):
            read()
        rows.pop()
        for field, value in ((2,"70"), (3,"NaN"), (4,"-0.2"), (5,"")):
            prev = rows[1][field]
            rows[1][field] = value
            with self.assertRaises(ValueError):
                read()
            rows[1][field] = prev
