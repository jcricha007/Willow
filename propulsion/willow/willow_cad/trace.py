"""Independent duty-cycle validation against logger interval averages."""
import csv
from hashlib import sha256
from io import StringIO
from math import isclose, isfinite

from .bench import MAX_BYTES, numeric
from .hardware import label
from .performance import assess, check_source

HEADER = ["end_s", "throttle_pct", "mean_current_a", "mean_power_w", "mean_thrust_n", "end_pack_c"]


def validate_trace(run, source, raw, schedule, *, unit, instrument, condition, **settings):
    """Each row covers the interval after the previous end time, starting at zero."""
    check_source(run, source)
    prediction = assess(run, schedule, **settings)
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("Choose a trace CSV up to 2 MiB.")
    reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    try:
        if next(reader, None) != HEADER:
            raise ValueError("Expected interval CSV headings " + ",".join(HEADER))
        intervals = []
        for row in reader:
            if len(intervals) >= 10000 or len(row) != len(HEADER):
                raise ValueError("Expected at most 10000 complete interval rows.")
            intervals.append(tuple(map(float, row)))
    except csv.Error as exc:
        raise ValueError("Invalid logger CSV.") from exc
    start = end = 0.
    cursor = 0
    results = []
    for hold in prediction["holds"]:
        end += hold["seconds"]
        charge = energy = impulse = 0.
        count = 0
        while cursor < len(intervals):
            t, throttle, current, power, thrust, temp = intervals[cursor]
            if not isfinite(t) or t <= start or not -273.15 < temp < 1000:
                raise ValueError("Check trace times and pack temperatures.")
            if throttle != hold["throttle_pct"] or (t > end and not isclose(t, end, abs_tol=1e-8, rel_tol=0)):
                raise ValueError("Split logger intervals at hold boundaries and check throttle.")
            dt = t-start
            charge += numeric(current)*dt/3.6
            energy += numeric(power)*dt/3600
            impulse += numeric(thrust)*dt
            start = t
            cursor += 1
            count += 1
            if isclose(t, end, abs_tol=1e-8, rel_tol=0):
                break
        if not count or not isclose(start, end, abs_tol=1e-8, rel_tol=0):
            raise ValueError("Incomplete trace. Supply an interval ending at each hold boundary.")
        observed = dict(charge_mah=charge, energy_wh=energy, impulse_ns=impulse, pack_c=temp)
        deviations = {k: v-hold[k] for k,v in observed.items() if k in hold}
        results.append(dict(end_s=end, intervals=count, measured=observed, measured_minus_model=deviations))
    if cursor != len(intervals):
        raise ValueError("Unexpected measurements beyond the cycle.")
    totals = {k: sum(row["measured"][k] for row in results) for k in ("charge_mah","energy_wh","impulse_ns")}
    deltas = {k: sum(row["measured_minus_model"][k] for row in results) for k in totals}
    return dict(format="willow-cycle-validation-v1", unit=label(unit), instrument=label(instrument),
                test_condition=label(condition), trace_sha256=sha256(raw).hexdigest(),
                prediction=prediction, intervals_by_hold=results, measured=totals,
                measured_minus_model=deltas, peak_recorded_pack_c=max(row[-1] for row in intervals))
