import unittest
from test_performance import RAW, record
from willow_cad.trace import HEADER, validate_trace

DATA = (",".join(HEADER)+"\n1,50,9,210,5,21\n3,50,11,225,6.5,23\n5,100,30,600,14,24\n").encode()


def compare(raw=DATA, source=RAW, thermal=None):
    return validate_trace(record(), source, raw, [(50,3),(100,2)], unit="Synthetic",
                          instrument="Test", condition="static", usable_pct=90,
                          resistance_mohm=15, thermal=thermal)


class Trace(unittest.TestCase):
    def test_irregular_intervals(self):
        report = compare()
        self.assertAlmostEqual(report["measured"]["charge_mah"], 91/3.6)
        self.assertAlmostEqual(report["measured_minus_model"]["energy_wh"], 0)
        self.assertEqual(report["measured_minus_model"]["impulse_ns"], 0)
        self.assertNotIn("pack_c", report["intervals_by_hold"][0]["measured_minus_model"])
        self.assertEqual(report["peak_recorded_pack_c"], 24)

    def test_thermal(self):
        report = compare(thermal=(20, 300, 1, 45))
        self.assertAlmostEqual(report["intervals_by_hold"][-1]["measured_minus_model"]["pack_c"],
                               24-report["prediction"]["holds"][-1]["pack_c"])

    def test_bad_trace(self):
        for bad in (DATA.replace(b"3,50", b"3,55"), DATA.replace(b"3,50", b"1,50"),
                    DATA.replace(b"5,100", b"6,100"), DATA.replace(b",24", b",nan"),
                    DATA.split(b"5,100")[0], DATA+b"6,100,1,1,1,20\n", RAW):
            with self.assertRaises(ValueError):
                compare(bad)
        with self.assertRaises(ValueError):
            compare(source=RAW+b"\n")
