"""Build and export the named solids of a WILLOW fit-check assembly."""

from dataclasses import dataclass
from hashlib import sha256
from math import cos, isclose, isfinite, radians, sin
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from .publish import publish
from . import FitEnvelope, powerfun

# Increment if any dimension-to-solid rule, part ID or datum changes.
_RULES = "willow-nonflight-fit-fixture-v1"
PART_IDS = ("Shroud_mockup", "Motor_envelope_dummy", "Datum_block")
EDF_PART_IDS = ("Shroud_envelope", "Motor_envelope", "Rotor_placeholder")
_EDF_RULES = "willow-powerfun-fit-envelope-v1"
MOUNT_REFERENCE_MM = (0.0, 0.0, 0.0)


def backend():
    try:
        import cadquery as cq
    except ImportError as exc:
        raise RuntimeError("Install the WILLOW CAD requirements before opening the editor or exporting.") from exc
    if cq.__version__ != "2.8.0":
        raise RuntimeError(f"WILLOW requires CadQuery 2.8.0. This runtime has {cq.__version__}.")
    return cq


def geometry_key(fixture: FitEnvelope) -> str:
    """Identify authored geometry inputs, not exported byte or solid equivalence."""
    payload = [_RULES, fixture.shroud_outer_diameter_um, fixture.shroud_length_um,
               fixture.motor_envelope_diameter_um]
    if fixture.reference is not None:
        payload[0] = fixture.geometry_revision or _EDF_RULES
        payload.extend([fixture.reference.rotor_diameter_um, fixture.reference.blades])
    if fixture.parameters is not None:
        from .parameters import PROFILE_KEYS, has_profile
        values = fixture.values()
        if not has_profile(fixture.parameters):
            for key in PROFILE_KEYS:
                del values[key]
        payload.extend(sorted(values.items()))
        if fixture.installation.names():
            from dataclasses import asdict
            payload.append(asdict(fixture.installation))
    return "sha256:" + sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def _bounds(shape):
    # A preview may have tessellated the source. Ignore mesh padding on both sides.
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape.wrapped, box, False, False)
    return box.Get()


def _solid_metrics(shape):
    """Measure each leaf separately. Do not silently drop stray faces or wires."""
    if shape.isNull() or not shape.isValid():
        raise ValueError("invalid geometry")
    if shape.ShapeType() in ("Compound", "CompSolid"):
        metrics = [m for child in shape for m in _solid_metrics(child)]
        if not metrics:
            raise ValueError("empty component")
        return metrics
    if shape.ShapeType() != "Solid":
        raise ValueError("expected only solids")
    shells = shape.Shells()
    if not shells or not all(s.Closed() for s in shells):
        raise ValueError("open shell")
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape.wrapped, props, 1e-8, True)
    volume = props.Mass()
    coordinates = (*_bounds(shape), *props.CentreOfMass().Coord())
    if not all(map(isfinite, (volume, *coordinates))) or volume <= 0:
        raise ValueError("invalid solid measurements")
    return [(len(shells), volume, coordinates)]


def _compare_solids(original, reopened):
    expected, actual = _solid_metrics(original), _solid_metrics(reopened)
    if len(actual) != len(expected):
        raise ValueError(f"expected {len(expected)} solids, found {len(actual)}")
    # STEP readers can reorder solids in a compound. Match each exactly once.
    for shells, volume, coords in expected:
        for i, (count, measured, points) in enumerate(actual):
            if (count == shells and isclose(volume, measured, rel_tol=1e-6)
                    and all(abs(a-b) <= 0.001 for a, b in zip(coords, points, strict=True))):
                actual.pop(i)
                break
        else:
            raise ValueError("shell count, volume, bounds or centroid changed")


def _verify_step(cq, path, root, expected):
    """Verify the staged transfer, including its units and named placements."""
    label = root
    try:
        # Check every length declaration before the importer converts units to mm.
        with path.open("rb") as stream:
            units = 0
            for line in stream:
                if b"LENGTH_UNIT(" in line:
                    if not re.search(rb"SI_UNIT\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)", line):
                        raise ValueError("expected millimetres in every STEP length context")
                    units += 1
            if not units:
                raise ValueError("STEP has no length units")
        records = list(cq.Assembly.importStep(str(path)))
        names = {f"{root}/{key}": shape for key, shape in expected.items()}
        if len(records) != len(names) or {name for _, name, _, _ in records} != set(names):
            raise ValueError("missing, duplicate or unexpected component names")
        for shape, label, location, _ in records:
            _compare_solids(names[label], shape.moved(location))
    except Exception as exc:
        raise RuntimeError(f"STEP verification failed for {label}: {exc}") from exc


@dataclass(frozen=True)
class FitAssembly:
    fixture: FitEnvelope
    shapes: tuple

    @property
    def part_ids(self):
        if self.fixture.geometry_revision:
            return self.fixture.part_names()
        return EDF_PART_IDS if self.fixture.reference else PART_IDS

    def triangles(self, previous=None):
        """Read display triangles from the same B-reps the STEP writer receives."""
        tolerances = (0.08, 0.16) if self.fixture.geometry_revision else (0.15, 0.2)
        for index, (name, solid) in enumerate(zip(self.part_ids, self.shapes, strict=True)):
            if previous is not None and index < len(previous[0].shapes) and solid is previous[0].shapes[index]:
                yield previous[1][index]
                continue
            vertices, triangles = solid.tessellate(*tolerances)
            xyz = tuple(vertex.toTuple() for vertex in vertices)
            yield name, xyz, tuple(triangles)

    def export_step(self, path: Path, *, part=None, overwrite=False):
        """Export the assembly or one named part at the original assembly datum."""
        if part is not None and part not in self.part_ids:
            raise ValueError("Unknown STEP part. Choose one of " + ", ".join(self.part_ids))
        if part is not None and len(self.shapes[self.part_ids.index(part)].Solids()) != 1:
            raise ValueError("Individual STEP export requires one solid. Export the whole supplier study instead.")
        path = Path(path)
        if path.suffix.lower() not in {".step", ".stp"}:
            raise ValueError("Choose a .step or .stp destination")
        if os.path.lexists(path) and (not overwrite or not path.is_file() or path.is_symlink()):
            raise FileExistsError(f"Cannot replace {path}")
        cq = backend()
        ref = self.fixture.reference
        name = f"{ref.brand}_{ref.model}_fit" if ref else "Willow_fit_fixture"
        if self.fixture.parameters and (self.fixture.modified_parameters or self.fixture.file_stem() != ref.model):
            name = self.fixture.file_stem()
        root = name if part is None else f"WILLOW_{part}"
        assembly = cq.Assembly(name=root)
        expected = {}
        colors = dict(powerfun.PARTS) if self.fixture.geometry_revision else {}
        for name, shape in zip(self.part_ids, self.shapes, strict=True):
            if part is not None and name != part:
                continue
            rgb = colors.get(name)
            color = cq.Color(*(channel/255 for channel in rgb)) if rgb else None
            assembly.add(shape, name=name, color=color)
            expected[name] = shape
        with TemporaryDirectory(prefix=".willow-export-", dir=path.parent) as stage:
            export = Path(stage) / "assembly.step"
            assembly.export(str(export), "STEP", mode="default", unit="MM")
            if not export.is_file() or not export.stat().st_size:
                raise RuntimeError("The STEP writer did not produce a file")
            _verify_step(cq, export, root, expected)
            publish(export, path, overwrite=overwrite)


def bore_radius_mm(ref):
    """Display allowance for the nominal rotor, shared with the preview."""
    return ref.rotor_diameter_um / 2000 + 0.5


def _edf_envelopes(cq, ref, outer, length, motor_od):
    """Three inert proxies. Z=0 is the rear face, +Z looks into the intake."""
    radius = ref.rotor_diameter_um / 2000
    # Visual allowances and flat silhouettes only. No supplier blade profiles.
    bore = bore_radius_mm(ref)
    if outer / 2 < bore + 0.5:
        raise ValueError("Shroud OD must be at least 92 mm for the 90 mm rotor reference.")
    if not 8 <= motor_od <= 80:
        raise ValueError("Use a motor envelope OD of 8 to 80 mm for this reference.")
    if length < 51:
        raise ValueError("This mock-up needs at least 51 mm for the motor and rotor placeholders.")
    sleeve = (cq.Workplane("XY").circle(outer / 2).circle(bore).extrude(length)
              .edges(">Z").fillet(min(1.4, (outer / 2 - bore) * 0.4)).val())
    motor_length = 41  # D3541 envelope estimate, see README.
    motor = cq.Solid.makeCylinder(motor_od / 2, motor_length)
    hub_radius = motor_od / 2 + 1
    hub = (cq.Workplane("XY").workplane(offset=motor_length).circle(hub_radius)
           .extrude(length - motor_length - 1).edges(">Z").fillet(min(hub_radius * 0.7, 5)).val())

    # A repeated flat fan glyph makes the nominal rotor span and count visible.
    def point(r, degrees):
        return r * cos(radians(degrees)), r * sin(radians(degrees))

    root = hub_radius - 1
    vane = (cq.Workplane("XY").workplane(offset=length - 9)
            .moveTo(*point(root, 0)).lineTo(*point(radius, 10))
            .threePointArc(point(radius, 20), point(radius, 30))
            .lineTo(*point(root, 17)).close().extrude(2).val())
    rotor = hub.fuse(*(vane.rotate((0, 0, 0), (0, 0, 1), i * 360 / ref.blades)
                       for i in range(ref.blades)))
    return sleeve, motor, rotor


def build(fixture: FitEnvelope, previous=None) -> FitAssembly:
    """Build the saved geometry revision about the fixed rear housing plane at Z = 0."""
    outer, length, dummy = (
        value / 1000 for value in (
            fixture.shroud_outer_diameter_um, fixture.shroud_length_um,
            fixture.motor_envelope_diameter_um
        )
    )
    # Legacy JSON supports wider values; the solid generator has a tighter envelope.
    if not all(1 <= value <= 1000 for value in (outer, length, dummy)) or outer - dummy < 1:
        raise ValueError("Mock-up CAD needs dimensions from 1 to 1,000 mm and a diameter difference of at least 1 mm.")
    cq = backend()
    reuse = (previous is not None and fixture.parameters is not None and
             previous.fixture.geometry_revision == fixture.geometry_revision)
    if fixture.geometry_revision:
        changed = None
        if reuse:
            old = previous.fixture.values()
            changed = {k for k, v in fixture.values().items() if old[k] != v}
        shapes = powerfun.build_parts(cq, outer, length, dummy, fixture.parameters,
                                      previous=previous.shapes[:len(powerfun.PARTS)] if reuse else (), changed=changed)
        shapes += tuple(fixture.installation.solids(cq, fixture.layout()))
    elif fixture.reference is not None:
        shapes = _edf_envelopes(cq, fixture.reference, outer, length, dummy)
    else:
        # The sleeve and dummy extend above the fixed datum. The support ends at it.
        sleeve = (cq.Workplane("XY").circle(outer / 2).circle((outer + dummy) / 4)
                  .extrude(length).val())
        envelope = cq.Solid.makeCylinder(dummy / 2, dummy / 2)
        support = cq.Solid.makeBox(outer, outer, 5, cq.Vector(-outer / 2, -outer / 2, -5))
        shapes = (sleeve, envelope, support)
    assembly = FitAssembly(fixture, shapes)
    for index, (name, shape) in enumerate(zip(assembly.part_ids, shapes, strict=True)):
        if reuse and index < len(previous.shapes) and shape is previous.shapes[index]:
            continue
        if not shape.isValid() or len(shape.Solids()) != 1 or shape.Volume() <= 0:
            raise RuntimeError(f"The CAD kernel could not build a valid solid for {name}.")
    if fixture.installation.names():
        # Only new package pairs. Tangency at a joint is allowed.
        for index in range(len(powerfun.PARTS), len(shapes)):
            for other in range(index):
                a, b = _bounds(shapes[index]), _bounds(shapes[other])
                if any(a[i] >= b[i+3]-1e-7 or b[i] >= a[i+3]-1e-7 for i in range(3)):
                    continue
                common = shapes[index].intersect(shapes[other])
                if not common.isValid() or sum(s.Volume() for s in common.Solids()) > 1e-5:
                    raise ValueError(f"Check overlap between {assembly.part_ids[index]} and {assembly.part_ids[other]}.")
    return assembly
