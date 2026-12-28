"""Measured EDF electrical input and thrust. Never infer a curve from CAD."""
import csv
from hashlib import sha256
from io import StringIO
from math import isfinite
import re

from . import FitEnvelope
from .hardware import label

PARTS = {
    "motor": (("kv", "Speed constant (rpm/V)"), ("limit_a", "Continuous current (A)")),
    "esc": (("limit_a", "Continuous current (A)"), ("max_v", "Maximum voltage (V)")),
    "battery": (("cells", "Series cells"), ("mah", "Capacity (mAh)"), ("c_rate", "Continuous C rating")),
}
HEADER = ("throttle_pct", "voltage_v", "current_a", "thrust_n", "rpm")
SPEED = "airspeed_m_s"
MAX_BYTES = 2 * 1024**2
MAX_ROWS = 10000
METRICS = {"thrust": "Thrust (N)", "power": "Input power (W)", "specific": "Thrust per input (N/kW)",
           "efficiency": "Propulsive efficiency (%)", "rpm": "Motor speed (rpm)"}


def numeric(value, maximum=1e8):
    if type(value) not in (float, int) or not 0 <= value <= maximum or not isfinite(value):
        raise ValueError("Use finite nonnegative measurements within the instrument range.")
    return value


def validate_part(row):
    kind = row["kind"]
    if kind not in PARTS or set(row) != {"kind", *(key for key, _ in PARTS[kind])}:
        raise ValueError("Missing or unsupported component property.")
    for key, _ in PARTS[kind]:
        if numeric(row[key]) == 0:
            raise ValueError("Enter a positive component rating.")
    if kind == "battery" and (type(row["cells"]) is not int or row["cells"] > 100):
        raise ValueError("Enter the series cell count as a whole number from 1 to 100.")


def validate_curve(points):
    if not isinstance(points, list) or not 2 <= len(points) <= MAX_ROWS:
        raise ValueError("Use 2 to 10000 distinct throttle samples.")
    last = -1
    for row in points:
        if not isinstance(row, list) or len(row) != 6:
            raise ValueError("Incomplete bench sample.")
        t, volts, amps, thrust, rpm, speed = map(numeric, row)
        if not last < t <= 100:
            raise ValueError("Use unique, increasing throttle values from 0 to 100 percent.")
        if speed != points[0][5]:
            raise ValueError("Each curve must use one airspeed. Import different speeds separately.")
        if (not volts or not amps) and (thrust or rpm):
            raise ValueError("A powered sample requires measured voltage and current.")
        if speed and thrust*speed > volts*amps + 1e-8:
            raise ValueError("Useful power exceeds electrical input. Check the units and net thrust.")
        last = t


def parse_csv(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("Choose a bench CSV up to 2 MiB.")
    reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = tuple(field.strip() for field in next(reader, ()))
    if header not in (HEADER, (*HEADER, SPEED)):
        raise ValueError("Expected CSV header " + ",".join(HEADER) + " and optional ," + SPEED)
    points = []
    for values in reader:
        if not values:
            continue
        try:
            if len(values) != len(header) or len(points) >= MAX_ROWS:
                raise ValueError("Incomplete row or too many readings.")
            row = [float(v) for v in values]
            points.append(row if len(row) == 6 else row + [0.])
        except ValueError as exc:
            raise ValueError(f"Invalid reading at line {reader.line_num}. {exc}") from exc
    points.sort(key=lambda row: row[0])
    validate_curve(points)
    return points


def run_record(design, library, selected, raw, condition):
    parts = {}
    for kind in PARTS:
        if selected.get(kind) not in library.items or library.items[selected[kind]]["kind"] != kind:
            raise ValueError(f"Select a {kind} before importing measurements.")
        parts[kind] = {"name": selected[kind], "ratings": dict(library.items[selected[kind]])}
    return {"kind":"bench", "design":design.to_bytes().decode(), "hardware":parts,
            "condition":label(condition), "source_sha256":sha256(raw).hexdigest(), "points":parse_csv(raw)}


def validate_run(row):
    if set(row) != {"kind", "design", "hardware", "condition", "source_sha256", "points"}:
        raise ValueError("Incomplete bench record.")
    if (not isinstance(row["hardware"], dict) or set(row["hardware"]) != set(PARTS)
            or not isinstance(row["design"], str) or not isinstance(row["source_sha256"], str)
            or not re.fullmatch("[0-9a-f]{64}", row["source_sha256"])):
        raise ValueError("Invalid bench inputs.")
    FitEnvelope.from_bytes(row["design"].encode())
    label(row["condition"])
    for kind, item in row["hardware"].items():
        if (not isinstance(item, dict) or set(item) != {"name","ratings"}
                or not isinstance(item["ratings"], dict) or item["ratings"].get("kind") != kind):
            raise ValueError("Incomplete hardware snapshot.")
        label(item["name"])
        validate_part(item["ratings"])
    validate_curve(row["points"])


def metrics(point):
    _, volts, amps, thrust, rpm, speed = point
    power = volts * amps
    return dict(thrust=thrust, rpm=rpm, power=power,
                specific=1000*thrust/power if power else None,
                efficiency=100*thrust*speed/power if power and speed else None)


def summary(run):
    design = FitEnvelope.from_bytes(run["design"].encode())
    parts = run["hardware"]
    motor, esc, battery = (parts[k]["ratings"] for k in PARTS)
    peak_i = max(p[2] for p in run["points"])
    peak_v = max(p[1] for p in run["points"])
    peak_p = max(metrics(p)["power"] for p in run["points"])
    warnings = [k for k, limit in (("motor current", motor["limit_a"]),
                ("ESC current", esc["limit_a"]), ("battery current", battery["mah"]*battery["c_rate"]/1000))
                if peak_i > limit]
    if peak_v > esc["max_v"]:
        warnings.append("ESC voltage")
    return (f"{design.label} [{design.revision[7:17]}]  /  {run['condition']}  /  {run['points'][0][5]:g} m/s\n"
            + "  /  ".join(parts[k]["name"] for k in PARTS)
            + f"  /  {motor['kv']:g} KV  /  {battery['cells']}S  {battery['mah']:g} mAh\n"
            + f"Peak {peak_i:g} A, {peak_v:g} V, {peak_p:g} W. CSV {run['source_sha256'][:12]}"
            + ("\nAbove entered ratings: " + ", ".join(warnings) if warnings else ""))
