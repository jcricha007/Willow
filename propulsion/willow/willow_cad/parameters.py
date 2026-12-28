"""Driving dimensions and assembly relationships for the Powerfun-derived EDF."""

from dataclasses import dataclass, field, fields
from decimal import Decimal
from math import pi, sin
import re


HOUSING = "Housing & inlet"
ROTOR = "Impeller"
STATOR = "Stator"
MOTOR = "Motor & shaft"
SPINNER = "Spinner"
MOUNTS = "Mounting rails"
GROUP_PARTS = {
    HOUSING: ("Shroud_and_stator", "Inlet_ring"),
    ROTOR: ("Impeller",),
    STATOR: ("Shroud_and_stator",),
    MOTOR: ("Motor_case", "Motor_end_bell", "Motor_shaft"),
    SPINNER: ("Spinner", "Spinner_screw"),
    MOUNTS: ("Shroud_and_stator",),
}


@dataclass(frozen=True, slots=True)
class Control:
    key: str
    group: str
    label: str
    unit: str
    baseline: int
    low: int
    high: int

    def check(self, value):
        if type(value) is not int or not self.low <= value <= self.high:
            suffix = f" {self.unit}" if self.unit else ""
            raise ValueError(f"{self.label} must be {self.display(self.low)} to {self.display(self.high)}{suffix}.")

    def display(self, value):
        return f"{value / 1000:.3f}".rstrip("0").rstrip(".") if self.unit else str(value)

    def parse(self, text):
        text = text.strip()
        pattern = r"-?[0-9]{1,4}(?:\.[0-9]{1,3})?" if self.unit else r"[0-9]{1,3}"
        if not re.fullmatch(pattern, text):
            detail = "a number with up to three decimal places" if self.unit else "a whole number"
            raise ValueError(f"{self.label} requires {detail}.")
        value = int(Decimal(text) * (1000 if self.unit else 1))
        self.check(value)
        return value


def driver(value, group, label, low, high, unit="mm"):
    return field(default=value, metadata=dict(group=group, label=label, unit=unit, low=low, high=high))


@dataclass(frozen=True, slots=True)
class EdfParameters:
    lip_overhang_um: int = driver(7000, HOUSING, "Lip radial overhang", 2500, 30000)
    rotor_diameter_um: int = driver(90200, ROTOR, "Rotor tip diameter", 12000, 800000)
    blade_count: int = driver(12, ROTOR, "Blade count", 4, 32, "")
    hub_build_um: int = driver(2700, ROTOR, "Hub radial build over motor", 600, 50000)
    blade_sweep_mdeg: int = driver(17500, ROTOR, "Root-to-tip sweep", -45000, 65000, "°")
    blade_chord_um: int = driver(15700, ROTOR, "Axial blade chord", 3000, 60000)
    tip_clearance_um: int = driver(500, HOUSING, "Radial tip clearance", 50, 10000)
    stator_count: int = driver(8, STATOR, "Vane count", 3, 24, "")
    stator_thickness_um: int = driver(1240, STATOR, "Vane thickness", 300, 8000)
    motor_body_length_um: int = driver(59000, MOTOR, "Shoulder to front face", 23000, 250000)
    motor_face_setback_um: int = driver(48600, MOTOR, "Front face behind inlet", 24000, 200000)
    shaft_extension_um: int = driver(21700, MOTOR, "Front face to shaft tip", 16000, 80000)
    shaft_diameter_um: int = driver(6000, MOTOR, "Shaft diameter", 2500, 9000)
    bolt_circle_um: int = driver(25000, MOTOR, "Front bolt circle", 20000, 70000)
    spinner_projection_um: int = driver(5300, SPINNER, "Tip ahead of inlet", 0, 40000)
    rail_center_um: int = driver(34300, MOUNTS, "Rail center from outlet", 9000, 800000)
    rail_length_um: int = driver(42300, MOUNTS, "Rail length", 10000, 300000)
    rail_overhang_um: int = driver(8100, MOUNTS, "Rail radial overhang", 3000, 60000)
    slot_row_offset_um: int = driver(3000, MOUNTS, "Slot row above housing", 1000, 50000)
    slots_per_rail: int = driver(3, MOUNTS, "Slots per rail", 1, 9, "")
    slot_pitch_um: int = driver(11000, MOUNTS, "Slot pitch", 1000, 80000)
    slot_width_um: int = driver(3500, MOUNTS, "Slot width", 600, 18000)
    slot_length_um: int = driver(5800, MOUNTS, "Slot length", 1000, 30000)
    blade_camber_um: int = driver(0, ROTOR, "Mid-chord camber", -900, 900)
    blade_thickness_um: int = driver(1340, ROTOR, "Mid-chord thickness", 450, 2500)
    tip_twist_mdeg: int = driver(0, ROTOR, "Tip twist adjustment", -8000, 8000, "°")
    tip_chord_pct: int = driver(86000, ROTOR, "Tip chord / root", 60000, 95000, "%")
    tip_rake_um: int = driver(-2400, ROTOR, "Axial tip rake", -3500, 500)
    root_fillet_um: int = driver(0, ROTOR, "Blade root fillet", 0, 600)
    vane_sweep_um: int = driver(0, STATOR, "Outer vane axial shift", -1300, 3500)
    vane_stagger_mdeg: int = driver(0, STATOR, "Vane stagger", -12000, 12000, "°")
    vane_clock_mdeg: int = driver(10000, STATOR, "Pattern rotation", 0, 360000, "°")
    barrel_fill_pct: int = driver(60000, HOUSING, "Barrel / band thickness", 40000, 95000, "%")
    lip_round_um: int = driver(750, HOUSING, "Lip edge radius", 450, 1200)
    vent_angle_mdeg: int = driver(28000, MOTOR, "Front vent half angle", 18000, 32000, "°")
    shaft_step_um: int = driver(500, MOTOR, "Shaft relief depth", 100, 900)
    nose_control_um: int = driver(8000, SPINNER, "Profile control height", 6000, 9900)
    rail_corner_um: int = driver(2000, MOUNTS, "Outer corner radius", 500, 2800)

    def __post_init__(self):
        for f in fields(self):
            CONTROLS[f.name].check(getattr(self, f.name))


BODY_CONTROLS = (
    Control("shroud_outer_diameter_um", HOUSING, "Housing outer diameter", "mm", 98000, 1000, 1000000),
    Control("shroud_length_um", HOUSING, "Housing length", "mm", 81100, 1000, 1000000),
    Control("motor_envelope_diameter_um", MOTOR, "Motor body diameter", "mm", 35200, 1000, 1000000),
)
CONTROLS = {c.key: c for c in BODY_CONTROLS}
for f in fields(EdfParameters):
    CONTROLS[f.name] = Control(key=f.name, baseline=f.default, **f.metadata)
BASELINE = EdfParameters()
# Keep the original 23 component fields byte-identical in schema 4.
PROFILE_KEYS = frozenset(f.name for f in fields(EdfParameters)[23:])


def has_profile(p):
    return any(getattr(p, k) != getattr(BASELINE, k) for k in PROFILE_KEYS)


@dataclass(frozen=True, slots=True)
class Layout:
    outer: float
    length: float
    motor_od: float
    p: EdfParameters

    @property
    def rotor_r(self):
        return self.p.rotor_diameter_um / 2000

    @property
    def bore(self):
        return self.rotor_r + self.p.tip_clearance_um / 1000

    @property
    def lip_r(self):
        return self.outer / 2 + self.p.lip_overhang_um / 1000

    @property
    def hub(self):
        return self.motor_od / 2 + self.p.hub_build_um / 1000

    @property
    def face(self):
        return self.length - self.p.motor_face_setback_um / 1000

    @property
    def motor_datum(self):
        return self.face - self.p.motor_body_length_um / 1000

    @property
    def hub_front(self):
        return self.length - 15.8

    @property
    def hub_rear(self):
        return self.hub_front - self.p.blade_chord_um / 1000 - 5.0

    @property
    def total_length(self):
        return self.length + self.p.spinner_projection_um / 1000 - min(0, self.motor_datum - 3.5)

    def validate(self):
        p = self.p
        if p.vane_sweep_um and self.face < 30 - p.vane_sweep_um / 1000:
            raise ValueError("The shifted stator would extend past the outlet.")
        if p.rail_corner_um * 2 >= p.rail_length_um or p.rail_corner_um >= p.rail_overhang_um:
            raise ValueError("Rail corners must fit within the mounting flange.")
        if p.root_fillet_um and p.root_fillet_um < 50:
            raise ValueError("Use zero or at least 0.05 mm for the blade root fillet.")
        if self.outer < 2 * self.bore + 1:
            raise ValueError("Shroud OD must enclose the rotor, its tip clearance and the housing wall.")
        if self.hub + 1 >= self.rotor_r or self.motor_od / 2 + 2.8 >= self.bore:
            raise ValueError("Rotor diameter must leave space outside the hub and motor support.")
        vane_spacing = (self.motor_od + 4.5) * sin(pi / p.stator_count)
        if p.stator_thickness_um / 1000 >= vane_spacing:
            raise ValueError("Reduce vane thickness or count to leave space between the stator vanes.")
        if p.bolt_circle_um / 2000 - 1.65 <= 8.5:
            raise ValueError("The front bolt circle must clear the center opening in the stator plate.")
        bolt_r = p.bolt_circle_um / 2000
        face_r = self.motor_od / 2 - 2.6
        # The tapped holes extend 4.4 mm into the 11 mm long tapered nose.
        hole_bottom_r = face_r + 2.6 * 4.4 / 11
        if self.motor_od < 33 or bolt_r >= face_r or bolt_r + 1.5 >= hole_bottom_r:
            raise ValueError("The motor face must contain its four mounting holes and vents.")
        if not 9 < self.face < self.length - 18.4 or self.hub_rear <= self.face + 2.4:
            raise ValueError("Motor face and impeller must fit ahead of the outlet with room for the stator plate.")
        shaft_tip = self.face + p.shaft_extension_um / 1000
        if not self.hub_rear < shaft_tip < self.hub_front or shaft_tip - 15.7 >= self.hub_rear:
            raise ValueError("The shaft tip must enter the impeller hub and the motor boss must clear its rear face.")
        rail_start = (p.rail_center_um - p.rail_length_um / 2) / 1000
        rail_end = (p.rail_center_um + p.rail_length_um / 2) / 1000
        if rail_start <= 0.5 or rail_end > self.length - 17.5 or p.rail_center_um < 16500:
            raise ValueError("The rails and lead exit must fit between the housing outlet and the inlet ring.")
        if p.slot_length_um <= p.slot_width_um:
            raise ValueError("Slot length must exceed slot width for an obround hole.")
        pattern = (p.slots_per_rail - 1) * p.slot_pitch_um + p.slot_width_um
        if pattern + 1000 > p.rail_length_um or (p.slots_per_rail > 1 and p.slot_pitch_um <= p.slot_width_um):
            raise ValueError("Slot pitch, width and count must leave material between slots and at both rail ends.")
        if (2 * p.slot_row_offset_um < p.slot_length_um or
                2 * (p.rail_overhang_um - p.slot_row_offset_um) < p.slot_length_um + 500):
            raise ValueError("The full slot length must fit between the housing and the outside of the rail.")
