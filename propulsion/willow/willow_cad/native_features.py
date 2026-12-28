"""Native feature inputs in model millimeters, independent of the Windows COM session.

Reuse the Powerfun construction sketches and pre-boolean tools. Neither a STEP
file nor any tessellated preview geometry is involved in this representation.
"""

from dataclasses import dataclass
from math import cos, dist, radians, sin

from . import powerfun as pf
from .cad import backend


Point = tuple[float, float, float]


@dataclass(frozen=True)
class Curve:
    kind: str
    points: tuple[Point, ...]


Profile = tuple[Curve, ...]


@dataclass(frozen=True)
class Revolve:
    name: str
    profile: Profile
    merge: bool = True
    cut: bool = False


@dataclass(frozen=True)
class Extrude:
    name: str
    profiles: tuple[Profile, ...]
    axis: str
    start: float
    end: float
    cut: bool


@dataclass(frozen=True)
class RadialLoft:
    name: str
    sections: tuple[Profile, ...]
    instances: int


@dataclass(frozen=True)
class Part:
    name: str
    features: tuple[Revolve | Extrude | RadialLoft, ...]


def _curve(edge):
    a, b = edge.startPoint().toTuple(), edge.endPoint().toTuple()
    if edge.geomType() == "LINE":
        return Curve("line", (a, b))
    if edge.geomType() != "CIRCLE":
        raise ValueError(f"Unsupported native sketch edge {edge.geomType()}")
    if edge.IsClosed():
        return Curve("circle", (edge.arcCenter().toTuple(), a))
    return Curve("arc", (a, edge.positionAt(.5).toTuple(), b))


def _outline(wire):
    if not wire.IsClosed():
        raise ValueError("Native sketch has an open wire")
    return tuple(_curve(edge) for edge in wire)


def _turn(name, profile, **options):
    return Revolve(name, _outline(profile.val()), **options)


def _prisms(cq, name, tools, axis="Z", *, cut=True):
    """Use the actual rounded 2D profiles of the tools, including vent fillets."""
    def extent(tool, direction):
        face = cq.Workplane(obj=tool).faces(direction + axis).val()
        return face, getattr(face.Center(), axis.lower())

    profiles = []
    for tool in (solid for group in tools for solid in group.Solids()):
        face, low = extent(tool, "<")
        _, high = extent(tool, ">")
        if profiles and (abs(start-low) > 1e-6 or abs(end-high) > 1e-6):
            raise ValueError(f"Inconsistent limits in {name}")
        start, end = low, high
        profiles.append(_outline(face.outerWire()))
    return Extrude(name, tuple(profiles), axis, start, end, cut)


def _vane(section, parameters):
    # Opposite faces of the original mid-plane extrusion, turned ten degrees.
    c, s = cos(radians(10)), sin(radians(10))
    half = parameters.stator_thickness_um / 2000
    sections = []
    for y in (-half, half):
        pts = [(x*c-y*s, x*s+y*c, z) for x, z in section]
        sections.append(tuple(Curve("line", (a, b)) for a, b in zip(pts, pts[1:]+pts[:1])))
    return RadialLoft("Stator vane", tuple(sections), parameters.stator_count)


def _blade(sections, count):
    """Extend the buried root and oversize tip onto planes for a solid loft.

    The two intermediate spline sections are unchanged. Intersect corresponding
    span lines with each end plane, then trim the patterned tips by revolution.
    """
    profiles = []
    for i, sides in enumerate(sections):
        if i in (0, len(sections)-1):
            adjacent = sections[1 if i == 0 else -2]
            mid = sides[0][len(sides[0])//2]
            normal = type(mid)(mid.x, mid.y, 0).normalized()
            depth = (min if i == 0 else max)(p.dot(normal) for p in sides[0])

            def extend(point, neighbor):
                vector = point - neighbor
                projection = vector.dot(normal)
                if abs(projection) < 1e-8:
                    raise ValueError("Blade sweep does not admit a planar native loft end.")
                return point + vector * ((depth - point.dot(normal)) / projection)

            sides = [[extend(a, b) for a, b in zip(edge, other, strict=True)]
                     for edge, other in zip(sides, adjacent, strict=True)]
        upper, lower = (tuple(p.toTuple() for p in edge) for edge in sides)
        profiles.append((Curve("spline", upper), Curve("line", (upper[-1], lower[0])),
                         Curve("spline", lower), Curve("line", (lower[-1], upper[0]))))
    return RadialLoft("Blade", tuple(profiles), count)


def _housing(cq, d):
    station = d.p.rail_center_um / 1000
    wall, barrel, sleeve, section, holes, port = pf._housing_features(cq, d, station)
    seat, back, face = d.motor_od / 2 + .3, max(0, d.face-34), d.face
    carrier = pf._profile(cq, [(seat, back), (sleeve, back), (sleeve, face+2.4),
                               (8.5, face+2.4), (8.5, face), (seat, face)])
    rail, slots = pf._mount_features(cq, d, barrel, station)

    def pair(tools):
        return [*tools, *(tool.rotate((0, 0, 0), (0, 0, 1), 180) for tool in tools)]

    return (_turn("Housing bands", wall),
            _prisms(cq, "Cable opening", [port], "X"),
            _turn("Motor carrier", carrier, merge=False),
            _prisms(cq, "Carrier mounting holes", holes),
            _vane(section, d.p),
            _prisms(cq, "Mounting rails", pair([rail]), "X", cut=False),
            _prisms(cq, "Rail slots", pair(slots), "X"))


def _rotor(cq, d):
    hub, sections = pf._impeller_features(cq, d)
    blade = _blade(sections, d.p.blade_count)
    pts = [p for section in blade.sections for curve in section for p in curve.points]
    inside = d.rotor_r
    outside = max(dist(p[:2], (0, 0)) for p in pts) + 5
    back, front = min(p[2] for p in pts) - 5, max(p[2] for p in pts) + 5
    trim = pf._profile(cq, [(inside, back), (outside, back), (outside, front), (inside, front)])
    return (_turn("Impeller hub", hub), blade, _turn("Rotor tip diameter", trim, cut=True))


def plan(fixture):
    if fixture.parameters is None:
        raise ValueError("Native export needs a parametric EDF. Enable component parameters or start a new design.")
    cq, d = backend(), fixture.layout()
    d.validate()
    case, bell, shaft = pf._motor_features(cq, d)
    spinner, screw, recess = pf._nose_features(cq, d)

    def motor(name, elements):
        profile, holes, vents = elements
        return (_turn(name, profile), _prisms(cq, "Mounting holes", holes),
                _prisms(cq, "Vent windows", vents))

    features = (_housing(cq, d), (_turn("Inlet bellmouth", pf._inlet_profile(cq, d)),),
                motor("Motor casing", case), motor("Rear bell", bell), (_turn("Stepped shaft", shaft),),
                _rotor(cq, d), (_turn("Spinner cap", spinner),),
                (_turn("Screw head", screw), _prisms(cq, "Cross recess", [recess])))
    return tuple(Part(name, ops) for (name, _), ops in zip(pf.PARTS, features, strict=True))
