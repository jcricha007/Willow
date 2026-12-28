"""Powerfun PF-EDF-AM02 exterior, reconstructed from the two product drawings.

Dimensions are millimeters. The rear housing rim is Z=0 and the intake is +Z.
The measured stations and the reconstructed details are listed in the README.
"""

from math import cos, hypot, pi, radians, sin, tan

from .parameters import BASELINE, CONTROLS, MOUNTS, Layout


# Stable names and sRGB appearances for the STEP assembly.
PARTS = (
    ("Shroud_and_stator", (59, 63, 66)),
    ("Inlet_ring", (64, 68, 70)),
    ("Motor_case", (43, 45, 48)),
    ("Motor_end_bell", (179, 57, 151)),
    ("Motor_shaft", (175, 179, 184)),
    ("Impeller", (62, 65, 68)),
    ("Spinner", (48, 52, 55)),
    ("Spinner_screw", (195, 198, 201)),
)

def _profile(cq, points):
    """Keep the original radial sketch available to both CAD writers."""
    return cq.Workplane("XZ").polyline(points).close()


def _turn(cq, points):
    return _profile(cq, points).revolve().val()


def _cylinder(cq, radius, start, end):
    return cq.Solid.makeCylinder(radius, end - start, cq.Vector(0, 0, start))


def _station_ring(cq, inner, outer, z0, z1):
    return _turn(cq, [(inner, z0), (outer, z0), (outer, z1), (inner, z1)])


def _radial_copies(shape, number):
    return [shape.rotate((0, 0, 0), (0, 0, 1), i * 360 / number) for i in range(number)]


def _mount_features(cq, layout, barrel, station):
    p = layout.p
    radius = layout.outer / 2
    # Side elevation looks along X. The opposite flanges share a row of radial obrounds.
    half_length = p.rail_length_um / 2000
    z0, z1 = station - half_length, station + half_length
    tip = radius + p.rail_overhang_um / 1000
    sketch = cq.Workplane("YZ", origin=(-1.25, 0, 0))
    corner = p.rail_corner_um / 1000
    rail = (sketch.moveTo(barrel - 0.55, z0).lineTo(tip - corner, z0)
            .radiusArc((tip, z0 + corner), -corner).lineTo(tip, z1 - corner)
            .radiusArc((tip - corner, z1), -corner).lineTo(barrel - 0.55, z1)
            .close().extrude(2.5).val())
    row = radius + p.slot_row_offset_um / 1000
    centers = [(row, station + (i - (p.slots_per_rail - 1) / 2) * p.slot_pitch_um / 1000)
               for i in range(p.slots_per_rail)]
    slots = (cq.Workplane("YZ", origin=(-2, 0, 0)).pushPoints(centers)
             .slot2D(p.slot_length_um / 1000, p.slot_width_um / 1000).extrude(4, combine=False).vals())
    return rail, slots


def _mounts(cq, layout, barrel, station):
    rail, slots = _mount_features(cq, layout, barrel, station)
    rail = rail.cut(*slots)
    return rail, rail.rotate((0, 0, 0), (0, 0, 1), 180)


def _housing_features(cq, layout, station):
    p = layout.p
    bore, length, mount_face = layout.bore, layout.length, layout.face
    motor_radius = layout.motor_od / 2
    radius = layout.outer / 2
    barrel = bore + p.barrel_fill_pct / 100000 * (radius - bore)
    rim_start = length - 16
    profile = [(bore, 0), (radius, 0), (radius, 5.1), (barrel, 5.5),
               (barrel, station - 2.8), (radius, station - 2.45),
               (radius, station + 2.45), (barrel, station + 2.8),
               (barrel, rim_start), (bore, rim_start)]
    # The rear stator vanes carry the motor. Their thickness and axial chord
    # follow the catalog photograph. The shaft passes through the front boss.
    sleeve_r = motor_radius + 2.25
    # Stator supports meet the outer housing, with a modest aft sweep.
    section = [(sleeve_r-0.6, max(0, mount_face-31)), (bore+0.55, max(0, mount_face-30)),
               (bore+0.55, mount_face-8), (sleeve_r-0.6, mount_face-6)]
    # Four through-holes in the front plate align with the motor face.
    holes = _bolt_holes(cq, 4, p.bolt_circle_um / 2000, 1.65, mount_face - .1, mount_face + 2.5, 0)
    # Oval lead exit in the barrel beside the central reinforcing band.
    exit_z = station - 9.8
    port = (cq.Workplane("YZ", origin=(bore-1, 0, 0)).center(0, exit_z)
            .slot2D(12.8, 5.6, angle=90).extrude(radius - bore + 2).val())
    return _profile(cq, profile), barrel, sleeve_r, section, holes, port


def _shroud(cq, layout, station):
    p, mount_face = layout.p, layout.face
    outline, barrel, sleeve_r, section, holes, port = _housing_features(cq, layout, station)
    casing = outline.revolve().val()
    sleeve = _station_ring(cq, layout.motor_od / 2 + .30, sleeve_r, max(0, mount_face - 34.0), mount_face)
    plate = _station_ring(cq, 8.5, sleeve_r, mount_face, mount_face + 2.4)
    support = cq.Workplane("XZ").polyline(section).close().extrude(p.stator_thickness_um / 2000, both=True).val()
    if p.vane_sweep_um or p.vane_stagger_mdeg:
        # Loft two radial end sections. Stagger is measured about mid-chord.
        def vane_end(a, b, shift):
            x, z0 = a
            z1 = b[1]
            half = p.stator_thickness_um / 2000
            lean = (z1-z0)/2 * tan(radians(p.vane_stagger_mdeg/1000))
            return cq.Wire.makePolygon([cq.Vector(x, y, z + shift) for y, z in (
                (-lean-half, z0), (-lean+half, z0), (lean+half, z1), (lean-half, z1))], close=True)
        support = cq.Solid.makeLoft([vane_end(section[0], section[3], 0),
                                     vane_end(section[1], section[2], p.vane_sweep_um / 1000)], ruled=True)
    supports = _radial_copies(support.rotate((0,0,0), (0,0,1), p.vane_clock_mdeg/1000), p.stator_count)
    plate = plate.cut(*holes)
    rails = _mounts(cq, layout, barrel, station)
    return casing.cut(port).fuse(sleeve, plate, *supports, *rails).clean()


def _inlet_profile(cq, layout):
    # Revolved bellmouth, separate at the seam visible on the side elevation.
    r, lip = layout.outer / 2, layout.lip_r
    length, bore = layout.length, layout.bore
    edge = layout.p.lip_round_um / 1000
    return (cq.Workplane("XZ").moveTo(bore, length-16)
            .lineTo(r, length-16).lineTo(r, length-10.2)
            .threePointArc((r+1.7*(lip-r)/7, length-4.8), (lip-edge, length-2*edge))
            .threePointArc((lip, length-edge), (lip-edge, length))
            .threePointArc((bore+2.7, length-3.8), (bore, length-12.9))
            .close())


def _bolt_holes(cq, count, pitch_radius, radius, z0, z1, angle):
    tool = _cylinder(cq, radius, z0, z1).translate((pitch_radius, 0, 0))
    return _radial_copies(tool.rotate((0,0,0), (0,0,1), angle), count)


def _vents(cq, count, inner, outer, half_angle, z0, z1, phase):
    def xy(r, deg):
        a = radians(deg)
        return (r*cos(a), r*sin(a))

    half = half_angle
    vent = (cq.Workplane("XY").workplane(offset=z0).moveTo(*xy(inner, -half))
            .lineTo(*xy(outer, -half)).threePointArc(xy(outer, 0), xy(outer, half))
            .lineTo(*xy(inner, half)).threePointArc(xy(inner, 0), xy(inner, -half))
            .close().extrude(z1-z0))
    vent = vent.edges("|Z").fillet(min(1.3, (outer-inner)/3)).val()
    return _radial_copies(vent.rotate((0,0,0), (0,0,1), phase), count)


def _motor_features(cq, layout):
    p = layout.p
    r, datum = layout.motor_od / 2, layout.motor_datum
    # datum is the shoulder at the origin of both the 59.0 and 80.7 callouts.
    face = layout.face
    tip = face + p.shaft_extension_um / 1000
    shaft_r = p.shaft_diameter_um / 2000
    # The drawn 35.2 mm case tapers to a 30.0 mm front mounting face.
    bell = _profile(cq, [(shaft_r, datum), (5.5, datum), (5.5, datum+2.8),
                      (r-5.7, datum+2.8), (r, datum+9.1), (r, datum+10.4),
                      (shaft_r, datum+10.4)])
    # The rear three-hole PCD is scaled from the end view (unlabeled).
    bell_holes = _bolt_holes(cq, 3, 7.0, 1.25, datum+2.4, datum+10.5, 90)
    bell_vents = _vents(cq, 3, r*.52, r*.87, 47, datum+2.4, datum+10.6, 30)
    case = _profile(cq, [(shaft_r, datum+10.4), (r, datum+10.4), (r, face-11),
                      (r-2.6, face), (6.0, face), (6.0, tip-15.7),
                      (shaft_r+.12, tip-15.7), (shaft_r+.12, face),
                      (shaft_r, face)])
    case_holes = _bolt_holes(cq, 4, p.bolt_circle_um / 2000, 1.5, face-4.4, face+.1, 0)
    case_vents = _vents(cq, 4, 8.9, 14.9, p.vent_angle_mdeg/1000, face-4.4, face+.1, 45)
    relief = shaft_r - p.shaft_step_um / 1000
    shaft = _profile(cq, [(0, datum-3.5), (shaft_r-.35, datum-3.5),
                       (shaft_r, datum-3.1), (shaft_r, tip-14.2), (relief, tip-14.2),
                       (relief, tip-9.2), (shaft_r, tip-9.2), (shaft_r, tip-.35),
                       (shaft_r-.35, tip), (0, tip)])
    return (case, case_holes, case_vents), (bell, bell_holes, bell_vents), shaft


def _motor(cq, layout):
    case, bell, shaft = _motor_features(cq, layout)

    def machine(features):
        profile, holes, vents = features
        return profile.revolve().val().cut(*holes, *vents).clean()

    return machine(case), machine(bell), shaft.revolve().val()


def _impeller_features(cq, layout):
    p = layout.p
    hub, radius_tip = layout.hub, layout.rotor_r
    shaft_bore = p.shaft_diameter_um / 2000 + 0.18
    # At each span station the visible blade edges are placed from the intake
    # elevation. The two drawings do not dimension the surface between edges.
    root_z, base_z = layout.hub_rear, layout.hub_front
    hub_body = _profile(cq, [(shaft_bore, root_z), (hub-.6, root_z), (hub, root_z+.7),
                          (hub, base_z), (shaft_bore, base_z)])
    span = radius_tip - hub
    stations = ((hub-.85, -10, 32, 0.0, 1.00),
                (hub+0.38*span, -4, 30, -.6, .93),
                (hub+0.72*span, 2.5, 27.5, -1.6, .90),
                (radius_tip+1, 7.5, 25, -2.4, .86))
    sections = []
    for radius, leading, width, offset, axial_scale in stations:
        fraction = (radius - stations[0][0]) / (stations[-1][0] - stations[0][0])
        leading += fraction * (p.blade_sweep_mdeg / 1000 - 17.5)
        width *= 12 / p.blade_count
        offset += fraction * (p.tip_rake_um / 1000 + 2.4)
        axial_scale += fraction * (p.tip_chord_pct / 100000 - .86)
        twist = radians(fraction * p.tip_twist_mdeg / 1000)
        arc, chord = radius * radians(width), p.blade_chord_um / 1000 * axial_scale

        def section_point(t, side):
            angle = radians(leading + width*t) + (t-.5)*(arc*(cos(twist)-1) + chord*sin(twist))/radius
            z = base_z - 1.3 + offset - chord*t + (t-.5)*(arc*sin(twist) + chord*(1-cos(twist)))
            z += 4*t*(1-t)*p.blade_camber_um / 1000
            half_thickness = 0.12 + (p.blade_thickness_um/2000 - .12) * sin(t * pi)
            return cq.Vector(radius * cos(angle), radius * sin(angle), z + side * half_thickness)

        # Both sides of a cylindrical blade section, in wire traversal order.
        samples = (0, 0.25, 0.5, 0.75, 1)
        upper = [section_point(t, 1) for t in samples]
        lower = [section_point(t, -1) for t in reversed(samples)]
        sections.append((upper, lower))
    return hub_body, sections


def _impeller(cq, layout):
    hub_profile, sections = _impeller_features(cq, layout)
    hub_body = hub_profile.revolve().val()
    root_z, base_z = layout.hub_rear, layout.hub_front
    radius_tip, p = layout.rotor_r, layout.p
    wires = []
    for upper, lower in sections:
        wires.append(cq.Wire.assembleEdges([
            cq.Edge.makeSpline(upper), cq.Edge.makeLine(upper[-1], lower[0]),
            cq.Edge.makeSpline(lower), cq.Edge.makeLine(lower[-1], upper[0]),
        ]))
    blade = cq.Solid.makeLoft(wires, ruled=False)
    # Trim the tip to the dimensioned cylindrical diameter.
    limits = blade.BoundingBox()
    if limits.zmax > base_z + .001 or limits.zmin < root_z - 3:
        raise ValueError("Adjust blade rake, chord or twist to keep blades inside the rotor envelope.")
    blade = blade.intersect(_cylinder(cq, radius_tip, root_z-3, base_z+2))
    rotor = hub_body.fuse(*_radial_copies(blade, p.blade_count)).clean()
    if p.root_fillet_um:
        solid, = rotor.Solids()
        # Blend the two long flanks only. The thin end caps are 0.24 mm wide.
        roots = [e for e in solid.Edges() if e.geomType() == "BSPLINE" and e.Length() > .4 and
                 all(abs(hypot(v.x, v.y)-layout.hub) < .001 for v in e.sample(5)[0])]
        if len(roots) < p.blade_count * 2:
            raise ValueError("Unable to identify each blade root for rounding.")
        rotor = solid.fillet(p.root_fillet_um/1000, roots)
    return rotor


def _nose_features(cq, layout):
    base, hub = layout.hub_front, layout.hub
    tip = layout.length + layout.p.spinner_projection_um / 1000
    spinner = (cq.Workplane("XZ").moveTo(0,base).lineTo(hub,base)
               .threePointArc((hub*.72, base+layout.p.nose_control_um/1000), (5.5, tip-3.1))
               .lineTo(4.65, tip-2.4).lineTo(0,tip-2.4).close())
    screw = _profile(cq, [(0, tip-2.4), (4.4, tip-2.4), (4.4, tip-.95),
                       (3.6,tip), (0,tip)])
    a = cq.Solid.makeBox(4.4, 1.15, 1.15, cq.Vector(-2.2,-.575,tip-1))
    b = cq.Solid.makeBox(1.15, 4.4, 1.15, cq.Vector(-.575,-2.2,tip-1))
    return spinner, screw, a.fuse(b).clean()


def _nose(cq, layout):
    spinner, screw, recess = _nose_features(cq, layout)
    return spinner.revolve().val(), screw.revolve().val().cut(recess).clean()


# A changed shared dimension rebuilds each part that consumes it.
_SHROUD = {"shroud_outer_diameter_um", "shroud_length_um", "motor_envelope_diameter_um",
           "rotor_diameter_um", "tip_clearance_um", "stator_count", "stator_thickness_um",
           "motor_face_setback_um", "bolt_circle_um"} | {k for k, c in CONTROLS.items() if c.group == MOUNTS}
_INLET = {"shroud_outer_diameter_um", "shroud_length_um", "rotor_diameter_um", "tip_clearance_um", "lip_overhang_um"}
_MOTOR = {"motor_envelope_diameter_um", "shroud_length_um", "motor_face_setback_um", "motor_body_length_um",
          "shaft_extension_um", "shaft_diameter_um", "bolt_circle_um"}
_ROTOR = {"shroud_length_um", "motor_envelope_diameter_um", "hub_build_um", "rotor_diameter_um",
          "blade_count", "blade_sweep_mdeg", "blade_chord_um", "shaft_diameter_um"}
_NOSE = {"motor_envelope_diameter_um", "hub_build_um", "shroud_length_um", "spinner_projection_um"}
_SHROUD.update(("vane_sweep_um", "vane_stagger_mdeg", "vane_clock_mdeg", "barrel_fill_pct"))
_INLET.add("lip_round_um")
_MOTOR.update(("vent_angle_mdeg", "shaft_step_um"))
_ROTOR.update(("blade_camber_um", "blade_thickness_um", "tip_twist_mdeg", "tip_chord_pct",
               "tip_rake_um", "root_fillet_um"))
_NOSE.add("nose_control_um")


def build_parts(cq, outer, length, motor_od, parameters=None, *, previous=(), changed=None):
    layout = Layout(outer, length, motor_od, parameters or BASELINE)
    station = layout.p.rail_center_um / 1000
    if parameters is None:
        # Keep the original dimension limits and rail placement of schema 3.
        if outer < 2 * layout.bore + 1 or not 33 <= motor_od <= 80 or length < 61:
            raise ValueError("Drawing model requires shroud OD at least 92.2, length at least 61 and motor OD 33 to 80 mm.")
        station = min(station, length - 17.5 - BASELINE.rail_length_um / 2000)
    else:
        layout.validate()
    parts = list(previous) if previous else [None] * len(PARTS)
    if changed is None or changed & _SHROUD:
        parts[0] = _shroud(cq, layout, station)
    if changed is None or changed & _INLET:
        parts[1] = _inlet_profile(cq, layout).revolve().val()
    if changed is None or changed & _MOTOR:
        parts[2:5] = _motor(cq, layout)
    if changed is None or changed & _ROTOR:
        parts[5] = _impeller(cq, layout)
    if changed is None or changed & _NOSE:
        parts[6:] = _nose(cq, layout)
    return tuple(parts)
