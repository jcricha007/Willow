"""Independently replay the native feature inputs through OCCT without SolidWorks."""
from importlib.util import find_spec
from math import dist
import unittest

from willow_cad import sample, drawing, synthetic
from willow_cad.cad import backend, build
from willow_cad.native_features import Extrude, Revolve, RadialLoft, plan


def _wire(cq, profile):
    edges = []
    for curve in profile:
        points = [cq.Vector(*p) for p in curve.points]
        if curve.kind == "line":
            edge = cq.Edge.makeLine(*points)
        elif curve.kind == "arc":
            edge = cq.Edge.makeThreePointArc(*points)
        elif curve.kind == "circle":
            edge = cq.Edge.makeCircle(dist(*curve.points), points[0])
        else:
            edge = cq.Edge.makeSpline(points)
        edges.append(edge)
    return cq.Wire.assembleEdges(edges)


def replay(part):
    cq = backend()
    shape = None
    for op in part.features:
        if isinstance(op, Revolve):
            solids = [cq.Solid.revolve(_wire(cq, op.profile), [], 360, (0, 0, 0), (0, 0, 1))]
        elif isinstance(op, Extrude):
            delta = op.end - op.start
            direction = (0, 0, delta) if op.axis == "Z" else (delta, 0, 0)
            solids = [cq.Solid.extrudeLinear(_wire(cq, profile), [], direction) for profile in op.profiles]
        elif isinstance(op, RadialLoft):
            seed = cq.Solid.makeLoft([_wire(cq, profile) for profile in op.sections], ruled=False)
            solids = [seed.rotate((0, 0, 0), (0, 0, 1), 360*i/op.instances)
                      for i in range(op.instances)]
        else:
            raise AssertionError(op)
        if shape is None:
            shape, = solids
        elif isinstance(op, RadialLoft) or not op.cut:
            shape = shape.fuse(*solids)
        else:
            shape = shape.cut(*solids)
    return shape.clean()


class NativeFeatures(unittest.TestCase):
    def test_no_silent_upgrade(self):
        for fixture in (synthetic(), drawing()):
            with self.assertRaisesRegex(ValueError, "parametric EDF"):
                plan(fixture)

    @unittest.skipUnless(find_spec("cadquery"), "CadQuery required")
    def test_replay_baseline_and_variant(self):
        base = sample()
        other = base.with_values("Variant", {**base.values(), "shroud_length_um": 83125,
            "blade_count": 10, "stator_count": 7, "slot_length_um": 5000, "motor_body_length_um": 62000,
            "lip_overhang_um": 8200, "shaft_diameter_um": 7000, "spinner_projection_um": 6400})
        for fixture in (base, other):
            reference = build(fixture)
            parts = plan(fixture)
            self.assertEqual(tuple(p.name for p in parts), reference.part_ids)
            self.assertEqual(parts[0].features[4].instances, fixture.parameters.stator_count)
            self.assertEqual(parts[5].features[1].instances, fixture.parameters.blade_count)
            self.assertEqual(len(parts[0].features[-1].profiles), 2*fixture.parameters.slots_per_rail)
            for part, expected in zip(parts, reference.shapes, strict=True):
                with self.subTest(design=fixture.label, part=part.name):
                    actual = replay(part)
                    self.assertTrue(actual.isValid())
                    self.assertEqual(len(actual.Solids()), 1)
                    self.assertAlmostEqual(actual.Volume()/expected.Volume(), 1,
                                           delta=.001 if part.name == "Impeller" else 2e-6)
                    for attr in ("xmin", "ymin", "zmin", "xmax", "ymax", "zmax"):
                        self.assertAlmostEqual(getattr(actual.BoundingBox(), attr),
                                               getattr(expected.BoundingBox(), attr), delta=.005)
                    self.assertEqual(len(actual.Faces()), len(expected.Faces()))
