"""Manufacturer reference points and traceable, user-supplied inspections."""
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from . import FitEnvelope, sample
from .hardware import label
from .performance import check_source, identity, operating_point
from .publish import publish

# Cell count, measured current, published watts, thrust, unit and mass without ring.
MODELS = {
    "2W20": (4, 55.5, 822, 1.35, "kp", 155),
    "2W22": (4, 45.5, 673, 11.8, "N", 164),
    "2W23": (5, 60, None, 1.56, "kp", 167),
}
SHROUD = dict(bore_mm=69, housing_od_mm=72, housing_without_ring_mm=60, blades=9)
RING_MM = 16  # WILLOW's parametric housing split. No manufacturer length is inferred.


def reference(model):
    cells, current, watts, thrust, unit, mass = MODELS[model]
    url = (f"https://shop.wemotec.com/Mini-Fan-evo-ducted-fan-unit-HET{model}"
           "-completely-assembled-precision-balanced-and-harmonically-tuned")
    return dict(sku=f"MFE {model}", manufacturer="WeMoTec", url=url, reviewed="2026-12-18",
                shroud=SHROUD.copy(), mass_without_ring_g=mass, cells=cells,
                voltage_v=3.7*cells, current_a=current, published_w=watts,
                published_thrust=thrust, thrust_unit=unit,
                thrust_n=thrust*9.80665 if unit == "kp" else thrust,
                conditions="Constant 3.7 V/cell, 21 C, 50 m ASL, standard pressure, 6 mm radius inlet lip")


def study(model):
    data = reference(model)
    base = sample()
    return base.with_values(f"WeMoTec {data['sku']} - fit study",
                            dict(base.values(), blade_count=9, rotor_diameter_um=68000,
                                 tip_clearance_um=500, shroud_outer_diameter_um=72000,
                                 shroud_length_um=(60+RING_MM)*1000))


def dimensions(fixture):
    if not fixture.geometry_revision or not fixture.parameters:
        raise ValueError("Use the parametric EDF for a dimensional inspection.")
    p = fixture.parameters
    return dict(bore_mm=(p.rotor_diameter_um+2*p.tip_clearance_um)/1000,
                housing_od_mm=fixture.shroud_outer_diameter_um/1000,
                housing_without_ring_mm=fixture.shroud_length_um/1000-RING_MM,
                blades=p.blade_count, rotor_od_mm=p.rotor_diameter_um/1000,
                shaft_od_mm=p.shaft_diameter_um/1000, bolt_circle_mm=p.bolt_circle_um/1000,
                motor_od_mm=fixture.motor_envelope_diameter_um/1000)


def supplier_deltas(fixture):
    actual = dimensions(fixture)
    return {k: round(actual[k]-v, 6) for k, v in SHROUD.items()}


def compare_supplier(model, run, raw, throttle, *, confirmed):
    ref = reference(model)
    if confirmed is not True:
        raise ValueError("Confirm the tested unit, motor and setup match the published reference.")
    check_source(run, raw)
    revision = identity(run)
    design = FitEnvelope.from_bytes(run["design"].encode())
    if any(design.label == study(other).label for other in MODELS if other != model):
        raise ValueError("The saved study identifies a different motor combination.")
    if any(supplier_deltas(design).values()) or run["hardware"]["battery"]["ratings"]["cells"] != ref["cells"]:
        raise ValueError("Check housing, blade count and battery cell count against the supplier.")
    point, exact = operating_point(run, throttle)
    if not exact or point[5]:
        raise ValueError("Choose a recorded static sample.")
    _, volts, amps, thrust, rpm, _ = point
    observed = dict(voltage_v=volts, current_a=amps, thrust_n=thrust)
    delta = {key: value-ref[key] for key, value in observed.items()}
    if ref["published_w"] is not None:
        delta["power_w"] = volts*amps-ref["published_w"]
    return dict(kind="supplier_comparison", schema_version=1, reference=ref,
                design_revision=revision, csv_sha256=run["source_sha256"],
                condition=run["condition"], hardware=run["hardware"], confirmed_setup=True,
                sample=dict(observed, rpm=rpm, throttle_pct=throttle, power_w=volts*amps),
                observed_minus_supplier=delta, scope="One user-selected static point. No qualification.")


HEADER = ["revision", "feature", "nominal", "measured", "tolerance", "instrument"]


def write_sheet(path, fixture):
    path = Path(path)
    with TemporaryDirectory(dir=path.parent) as folder:
        stage = Path(folder)/"inspection.csv"
        with stage.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(HEADER)
            for feature, nominal in dimensions(fixture).items():
                writer.writerow([fixture.revision, feature, nominal, "", "", ""])
        publish(stage, path, overwrite=False)


def _reading(value):
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("Enter numeric measurements and tolerances.") from exc
    if not result.is_finite() or not 0 <= result <= 100000 or result.as_tuple().exponent < -6:
        raise ValueError("Use finite, nonnegative readings with at most six decimal places.")
    return result


def inspect_sheet(fixture, raw, unit_id, measured_on):
    """Compare to nominal CAD using the inspector's absolute bilateral tolerances."""
    if len(raw) > 65536:
        raise ValueError("Choose an inspection sheet up to 64 KiB.")
    nominal = dimensions(fixture)
    reader = csv.reader(StringIO(raw.decode("utf-8-sig")), strict=True)
    results = {}
    seen = set()
    try:
        if next(reader, None) != HEADER:
            raise ValueError("Use the WILLOW inspection sheet headings.")
        for revision, feature, target, observed, tolerance, instrument in reader:
            if revision != fixture.revision or feature not in nominal or feature in seen:
                raise ValueError("Stale design, duplicate or unknown inspection feature.")
            seen.add(feature)
            goal = Decimal(str(nominal[feature]))
            if _reading(target) != goal:
                raise ValueError("The inspection nominal differs from the design.")
            if not (observed or tolerance or instrument):
                continue
            measured, limit = _reading(observed), _reading(tolerance)
            if not measured or (feature == "blades" and (measured % 1 or limit)):
                raise ValueError("Use positive dimensions and an exact whole blade count with zero tolerance.")
            delta = measured - goal
            results[feature] = dict(nominal=float(goal), measured=float(measured), tolerance=float(limit),
                                    instrument=label(instrument), deviation=float(delta), within=abs(delta) <= limit)
    except csv.Error as exc:
        raise ValueError("Malformed inspection CSV.") from exc
    if not results:
        raise ValueError("Complete at least one measurement.")
    clearance = None
    if "bore_mm" in results and "rotor_od_mm" in results:
        bore, rotor = results["bore_mm"], results["rotor_od_mm"]
        clearance = round((bore["measured"]-rotor["measured"])/2, 7)
    return dict(kind="dimensional_inspection", schema_version=1, design_revision=fixture.revision,
                unit_id=label(unit_id), measured_on=date.fromisoformat(measured_on).isoformat(),
                csv_sha256=sha256(raw).hexdigest(), readings=results,
                concentric_radial_gap_mm=clearance,
                unmeasured=sorted(nominal.keys()-results.keys()),
                outside_tolerance=[k for k, row in results.items() if not row["within"]])
