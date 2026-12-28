from copy import deepcopy
from math import exp
import unittest

from willow_cad import sample
from willow_cad.bench import run_record
from willow_cad.hardware import Library
from willow_cad.performance import assess, check_source, compare, operating_point

RAW = b"throttle_pct,voltage_v,current_a,thrust_n,rpm\n0,24,0,0,0\n50,22,10,6,11000\n100,20,30,14,22000\n"


def record(raw=RAW):
    lib = Library().add("M",dict(kind="motor", kv=1400, limit_a=25)).add(
        "E",dict(kind="esc", limit_a=50, max_v=25.2)).add(
        "B",dict(kind="battery", cells=6, mah=1000, c_rate=20))
    return run_record(sample(), lib, dict(motor="M",esc="E",battery="B"), raw, "synthetic static")


class Performance(unittest.TestCase):
    def test_interpolate_and_integrate(self):
        run = record()
        check_source(run, RAW)
        row, measured = operating_point(run, 75)
        self.assertFalse(measured)
        self.assertEqual(row, [75,21,20,10,16500,0])
        report = assess(run, [(50,36),(100,36)], usable_pct=50, resistance_mohm=20,
                        thermal=(20,100,2,48))
        self.assertAlmostEqual(report["energy_wh"], 8.2)
        self.assertAlmostEqual(report["charge_mah"], 400)
        self.assertAlmostEqual(report["repeated_endurance_s"], 108)
        self.assertEqual(report["minimum_margin_a"], dict(motor=-5,esc=20,battery=-10))
        self.assertAlmostEqual(report["holds"][0]["pack_c"], 20+4*(1-exp(-36/200)))
        self.assertAlmostEqual(report["holds"][1]["pack_drop_v"], .6)
        self.assertIsNone(report["holds"][0]["efficiency_pct"])
        self.assertIsNone(assess(run, [(0,10)], usable_pct=90)["repeated_endurance_s"])
        self.assertAlmostEqual(assess(run, [(50,36),(0,10)], usable_pct=10)["repeated_endurance_s"],36)

    def test_outside_domain_and_tampering(self):
        run = record(RAW.replace(b"0,24,",b"15,24,"))
        for throttle in (0, 101, True, float("nan")):
            with self.assertRaises(ValueError):
                operating_point(run, throttle)
        with self.assertRaises(ValueError):
            assess(run, [(75,-1)], usable_pct=100)
        with self.assertRaises(ValueError):
            check_source(run, RAW)
        run = record()
        run["points"][2][3] += 1
        with self.assertRaises(ValueError):
            check_source(run, RAW)

    def test_distinct_repeat(self):
        baseline = record()
        repeat = record(RAW.replace(b"10,6", b"10,7"))
        self.assertAlmostEqual(compare(baseline, repeat)["rmse"]["thrust_n"], (1/3)**.5)
        stale = deepcopy(repeat)
        stale["hardware"]["motor"]["ratings"]["kv"] = 1200
        for bad in (stale,baseline):
            with self.assertRaises(ValueError):
                compare(baseline, bad)
