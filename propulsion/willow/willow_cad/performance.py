"""Bounded electrical and thrust estimates anchored to a single measured run."""
from bisect import bisect_left
from hashlib import sha256
import json
from math import exp, isfinite, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory

from . import FitEnvelope
from .bench import metrics, numeric, parse_csv, validate_curve, validate_run
from .publish import publish


def check_source(run, raw):
    """Verify both the original bytes and the samples used in the analysis."""
    validate_run(run)
    if sha256(raw).hexdigest() != run["source_sha256"] or parse_csv(raw) != run["points"]:
        raise ValueError("Original CSV digest or samples disagree with the saved run.")


def identity(run):
    validate_run(run)
    design = FitEnvelope.from_bytes(run["design"].encode())
    package = design.installation.equipment
    if package:
        for name, ratings in package.records():
            if run["hardware"][ratings["kind"]] != dict(name=name, ratings=ratings):
                raise ValueError("Bench hardware differs from the installed package. Check the test setup.")
    return design.revision


def _sample(points, throttle):
    numeric(throttle, 100)
    if not points[0][0] <= throttle <= points[-1][0]:
        raise ValueError("Throttle outside measured range. Extrapolation is disabled.")
    i = bisect_left(points, throttle, key=lambda row: row[0])
    if points[i][0] == throttle:
        return list(points[i]), True
    a, b = points[i-1], points[i]
    t = (throttle-a[0])/(b[0]-a[0])
    row = [throttle, *(x+(y-x)*t for x, y in zip(a[1:], b[1:]))]
    validate_curve([a, row, b])
    return row, False


def operating_point(run, throttle):
    identity(run)
    return _sample(run["points"], throttle)


def assess(run, schedule, *, usable_pct, resistance_mohm=None, thermal=None):
    """A sequence of steady (throttle percent, seconds) holds, repeated for endurance."""
    revision = identity(run)
    if not numeric(usable_pct, 100) or not 1 <= len(schedule) <= 500:
        raise ValueError("Supply 1–500 holds and a usable capacity above zero.")
    resistance = None if resistance_mohm is None else numeric(resistance_mohm, 10000)/1000
    if thermal is not None:
        ambient, capacitance, cooling, limit = thermal
        if (resistance is None or not numeric(capacitance) or not numeric(cooling)
                or not -273.15 < ambient < limit < 1000):
            raise ValueError("Supply resistance, positive J/K and K/W, and a limit above ambient.")
        temperature = ambient
    parts = {kind: entry["ratings"] for kind, entry in run["hardware"].items()}
    battery = parts["battery"]
    capacity = battery["mah"] * usable_pct / 100
    limits = {"motor": parts["motor"]["limit_a"], "esc": parts["esc"]["limit_a"],
              "battery": battery["mah"]*battery["c_rate"]/1000}
    holds = []
    for throttle, seconds in schedule:
        if not numeric(seconds, 86400):
            raise ValueError("Each hold needs positive seconds.")
        point, exact = _sample(run["points"], throttle)
        _, v, current, thrust, rpm, speed = point
        values = metrics(point)
        holds.append(dict(throttle_pct=throttle, seconds=seconds, measured_node=exact,
                          terminal_v=v, current_a=current, thrust_n=thrust, rpm=rpm,
                          input_w=values["power"], efficiency_pct=values["efficiency"],
                          thrust_n_kw=values["specific"], charge_mah=current*seconds/3.6,
                          energy_wh=v*current*seconds/3600, impulse_ns=thrust*seconds,
                          margin_a={k: limit-current for k, limit in limits.items()},
                          esc_margin_v=parts["esc"]["max_v"]-v,
                          pack_drop_v=None if resistance is None else current*resistance,
                          pack_loss_w=None if resistance is None else current**2*resistance))
        if thermal is not None:
            equilibrium = ambient + holds[-1]["pack_loss_w"]*cooling
            temperature = equilibrium + (temperature-equilibrium)*exp(-seconds/(capacitance*cooling))
            holds[-1].update(pack_c=temperature, thermal_margin_c=limit-temperature)
    def total(key):
        return sum(h[key] for h in holds)
    charge, seconds = total("charge_mah"), total("seconds")
    # Include the final partial cycle in time to capacity depletion.
    endurance = None
    if charge:
        cycles, remaining = divmod(capacity, charge)
        if not isfinite(cycles):
            raise ValueError("Current too small to estimate endurance.")
        if not remaining:
            cycles, remaining = cycles-1, charge
        endurance = cycles * seconds
        for hold in holds:
            if remaining <= 0:
                break
            if hold["charge_mah"] >= remaining:
                endurance += remaining*3.6/hold["current_a"]
                break
            endurance += hold["seconds"]
            remaining -= hold["charge_mah"]
    return dict(format="willow-performance-v1", revision=revision, hardware=run["hardware"],
                condition=run["condition"], source_sha256=run["source_sha256"], airspeed_m_s=speed,
                resistance_mohm=resistance_mohm, thermal=thermal, usable_pct=usable_pct, holds=holds,
                duration_s=seconds, energy_wh=total("energy_wh"), charge_mah=charge,
                available_mah=capacity, remaining_mah=capacity-charge,
                mean_power_w=total("energy_wh")*3600/seconds,
                mean_thrust_n=total("impulse_ns")/seconds, repeated_endurance_s=endurance,
                minimum_margin_a={k:min(h["margin_a"][k] for h in holds) for k in limits},
                minimum_esc_margin_v=min(h["esc_margin_v"] for h in holds))


def compare(reference, repeat):
    """Independent check on a second curve. Include only common throttle coverage."""
    if (identity(reference) != identity(repeat) or reference["hardware"] != repeat["hardware"]
            or reference["points"][0][-1] != repeat["points"][0][-1]):
        raise ValueError("Use the same design, hardware ratings and test airspeed.")
    if reference["source_sha256"] == repeat["source_sha256"] or reference["points"] == repeat["points"]:
        raise ValueError("Select a distinct repeat measurement.")
    points = reference["points"]
    errors = []
    for row in repeat["points"]:
        if points[0][0] <= row[0] <= points[-1][0]:
            estimate, _ = _sample(points, row[0])
            errors.append([estimate[i]-row[i] for i in range(1,5)] +
                          [metrics(estimate)["power"]-metrics(row)["power"]])
    if len(errors) < 2:
        raise ValueError("Need at least two repeat samples in the reference range.")
    keys = ("voltage_v", "current_a", "thrust_n", "rpm", "input_w")
    return dict(source_sha256=repeat["source_sha256"], condition=repeat["condition"],
                count=len(errors), excluded=len(repeat["points"])-len(errors),
                rmse={key:sqrt(sum(x*x for x in col)/len(errors)) for key,col in zip(keys, zip(*errors))})


def write_report(path, data):
    path = Path(path)
    with TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder)/"analysis.json"
        staged.write_text(json.dumps(data, allow_nan=False, indent=2)+"\n", encoding="utf-8")
        publish(staged, path, overwrite=False)
