"""Portable packaging inputs. Positions and lengths are integer micrometers."""
from dataclasses import dataclass
from math import hypot


@dataclass(frozen=True)
class Equipment:
    motor: str
    esc: str
    battery: str
    kv: float
    motor_a: float
    esc_a: float
    max_v: float
    cells: int
    mah: float
    c_rate: float
    pack_mv: int
    esc_box: tuple
    battery_box: tuple

    def __post_init__(self):
        from .bench import validate_part
        from .hardware import label
        for name, record in self.records():
            if label(name) != name:
                raise ValueError("Unexpected spaces in hardware name.")
            validate_part(record)
        if type(self.pack_mv) is not int or not 0 < self.pack_mv <= 1000000:
            raise ValueError("Specify the maximum pack voltage.")
        for box in (self.esc_box, self.battery_box):
            if (type(box) is not tuple or len(box) != 6 or any(type(x) is not int or abs(x) > 1000000 for x in box)
                    or min(box[:3]) < 100):
                raise ValueError("Enter three positive box sizes and an XYZ center in mm.")

    @classmethod
    def select(cls, library, names, voltage, esc_box, battery_box):
        motor, esc, battery = (library.items[n] for n in names)
        if [r["kind"] for r in (motor, esc, battery)] != ["motor", "esc", "battery"]:
            raise ValueError("Select a motor, ESC and battery from Bench.")
        return cls(*names, motor["kv"], motor["limit_a"], esc["limit_a"], esc["max_v"],
                   battery["cells"], battery["mah"], battery["c_rate"], voltage, esc_box, battery_box)

    def records(self):
        return ((self.motor, dict(kind="motor", kv=self.kv, limit_a=self.motor_a)),
                (self.esc, dict(kind="esc", limit_a=self.esc_a, max_v=self.max_v)),
                (self.battery, dict(kind="battery", cells=self.cells, mah=self.mah, c_rate=self.c_rate)))

    def summary(self):
        battery_a = self.mah * self.c_rate / 1000
        warning = "  WARNING: pack exceeds ESC voltage rating" if self.pack_mv > self.max_v*1000 else ""
        return (f"{self.kv:g} rpm/V   {self.cells}S   {self.mah:g} mAh   "
                f"Lowest continuous rating {min(self.motor_a, self.esc_a, battery_a):g} A{warning}")


@dataclass(frozen=True)
class Duct:
    length: int
    diameter: int
    wall: int

    def __post_init__(self):
        if (any(type(x) is not int for x in (self.length, self.diameter, self.wall))
                or not 1000 <= self.length <= 1000000 or not 1000 <= self.diameter <= 1000000
                or not 100 <= self.wall <= 50000):
            raise ValueError("Use 1–1000 mm length and ID, 0.1–50 mm radial wall.")


@dataclass(frozen=True)
class Installation:
    equipment: Equipment | None = None
    intake: Duct | None = None
    exhaust: Duct | None = None
    tube: Duct | None = None

    def __post_init__(self):
        if self.equipment is not None and type(self.equipment) is not Equipment:
            raise ValueError("Invalid equipment.")
        if any(d is not None and type(d) is not Duct for d in (self.intake, self.exhaust, self.tube)):
            raise ValueError("Invalid duct.")

    def names(self):
        return tuple(n for n, part in (("ESC", self.equipment), ("Battery", self.equipment),
                                      ("Intake", self.intake), ("Exhaust", self.exhaust),
                                      ("Thrust_tube", self.tube)) if part)

    @classmethod
    def read(cls, data):
        if not isinstance(data, dict) or data.keys() != cls.__dataclass_fields__.keys():
            raise ValueError("Invalid installation record.")
        try:
            items = {}
            for key, row in data.items():
                if row is None:
                    continue
                if key == "equipment":
                    for box in ("esc_box", "battery_box"):
                        if not isinstance(row[box], list):
                            raise ValueError("Expected package dimensions.")
                        row[box] = tuple(row[box])
                    items[key] = Equipment(**row)
                else:
                    items[key] = Duct(**row)
            return cls(**items)
        except (KeyError, TypeError) as exc:
            raise ValueError("Invalid installation fields.") from exc

    def boxes(self):
        if self.equipment:
            for box in (self.equipment.esc_box, self.equipment.battery_box):
                yield tuple(v/1000 for v in box)

    def sections(self, layout):
        # Start and end Z, inner radii and radial wall. Z=0 stays the EDF outlet.
        z, r = 0., layout.bore
        if self.intake:
            d = self.intake
            yield (layout.length, layout.length+d.length/1000,
                   layout.lip_r-layout.p.lip_round_um/1000, d.diameter/2000, d.wall/1000)
        for d in (self.exhaust, self.tube):
            if d:
                end, radius = z-d.length/1000, d.diameter/2000
                if min(radius, r) <= layout.motor_od/2 + .5:
                    raise ValueError("The exhaust and thrust tube must clear the motor envelope.")
                yield (z, end, r, radius, d.wall/1000)
                z, r = end, radius

    def envelope(self, layout):
        # Stay centered on the existing fan datum as packages are added.
        center = layout.length + layout.p.spinner_projection_um/1000 - layout.total_length/2
        half = layout.total_length/2
        radius = max(layout.lip_r, hypot(layout.outer/2 + layout.p.rail_overhang_um/1000, 1.25))
        for w, h, depth, x, y, z in self.boxes():
            radius = max(radius, hypot(abs(x)+w/2, abs(y)+h/2))
            half = max(half, abs(z-center)+depth/2)
        for start, end, a, b, wall in self.sections(layout):
            radius = max(radius, max(a, b)+wall)
            half = max(half, abs(start-center), abs(end-center))
        return 2*radius, 2*half

    def solids(self, cq, layout):
        for w, h, depth, x, y, z in self.boxes():
            yield cq.Solid.makeBox(w, h, depth, cq.Vector(x-w/2, y-h/2, z-depth/2))
        for start, end, a, b, wall in self.sections(layout):
            yield (cq.Workplane("XZ").polyline([(a, start), (a+wall, start), (b+wall, end), (b, end)])
                   .close().revolve().val())


def configure(fixture, installation):
    """Remove only assignments whose components are explicitly removed or replaced."""
    from dataclasses import replace
    from .powerfun import PARTS
    names = {name for name, _ in PARTS} | set(installation.names())
    old, new = fixture.installation.equipment, installation.equipment
    if old and new:
        for before, after, parts in zip(old.records(), new.records(),
                                        (("Motor_case","Motor_end_bell","Motor_shaft"), ("ESC",), ("Battery",))):
            if before != after:
                names.difference_update(parts)
    return replace(fixture, installation=installation, assignments=tuple(
        p for p in fixture.assignments if p.part in names))
