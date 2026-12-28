import unittest
from test_installation import package
from willow_cad import drawing, sample
from willow_cad.installation import configure
from willow_cad.passage import passage


class Passage(unittest.TestCase):
    def test_ducts_and_revision(self):
        fixture = configure(sample(), package())
        data = passage(fixture)
        self.assertEqual(data["revision"], fixture.revision)
        self.assertAlmostEqual(data["stations_m"][0][0], .1461)
        self.assertAlmostEqual(data["stations_m"][-1][1], .0385)
        self.assertEqual(data["rotor_z_m"][0], fixture.layout().hub_rear/1000)
        self.assertEqual(len(passage(sample())["stations_m"]), 4)

    def test_no_legacy_guess(self):
        with self.assertRaises(ValueError):
            passage(drawing())
