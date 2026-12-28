"""File transfers with explicit installed-thrust basis and SI boundaries."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .bench import numeric
from .performance import check_source, identity, operating_point


def operating_map(runs, sources, *, throttle, altitude_m, reduction_pct, installed_net):
    if installed_net is not True:
        raise ValueError("Confirm installed net thrust per engine at one common altitude.")
    if not 1 <= len(runs) <= 16 or len(sources) != len(runs):
        raise ValueError("Select 1-16 runs and one original CSV per run.")
    by_digest = {sha256(raw).hexdigest(): raw for raw in sources}
    revision = identity(runs[0])
    nodes = {}
    for run in runs:
        if identity(run) != revision or run["hardware"] != runs[0]["hardware"]:
            raise ValueError("Each run must use the same EDF revision and hardware.")
        check_source(run, by_digest.get(run["source_sha256"], b""))
        point, exact = operating_point(run, throttle)
        speed = point[5]
        if not exact or speed in nodes:
            raise ValueError("Use one recorded throttle shared by all runs and distinct true airspeeds.")
        nodes[speed] = (point[3], run["source_sha256"], run["condition"])
    speeds = sorted(nodes)
    source = (f"WILLOW {revision}. Confirmed installed net per engine. Electric, zero liquid fuel. "
              "Check battery endurance separately. CSV SHA256 and conditions in speed order: " +
              " | ".join(f"{nodes[v][1]} {nodes[v][2]}" for v in speeds))
    if len(source) > 2000:
        raise ValueError("Too much source text for REDPOINT. Select fewer runs.")
    if numeric(reduction_pct, 100) == 100:
        raise ValueError("Use a thrust reduction below 100%.")
    return dict(schema_version=1, name="WILLOW " + revision[7:19], source=source,
                power_setting=f"{throttle}% throttle", basis="per_engine_installed_net",
                altitudes_m=[numeric(altitude_m, 20000)], speeds_m_s=speeds,
                net_thrust_n=[[nodes[v][0] for v in speeds]], fuel_flow_kg_s=[[0.0]*len(nodes)],
                thrust_reduction_fraction=reduction_pct / 100)


def _digest(path):
    with path.open("rb") as stream:
        h = sha256()
        for block in iter(lambda: stream.read(1024*1024), b""):
            h.update(block)
        return h.hexdigest()


def _ports(fixture, part):
    stack = fixture.installation
    keys = [k for k in stack.names() if k in ("Intake", "Exhaust", "Thrust_tube")]
    if part not in keys:
        return {}
    z0, z1, r0, r1, _ = list(stack.sections(fixture.layout()))[keys.index(part)]
    # Positive Z points forward. Air moves toward the rear.
    inlet, outlet = sorted(((z0, r0), (z1, r1)), reverse=True)
    return {key: dict(z_m=z/1000, bore_m=2*r/1000)
            for key, (z, r) in (("inlet", inlet), ("outlet", outlet))}


def _json(path, data):
    path.write_text(json.dumps(data, allow_nan=False, indent=2)+"\n", encoding="utf-8")


def export_component(assembly, part, destination, mesh_mm):
    """Stage one STEP obstacle and ANVIL recipe at the untransformed assembly datum."""
    size = numeric(mesh_mm, 100000)/1000
    if size < 1e-6:
        raise ValueError("Mesh size must be at least 0.001 mm.")
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError("Choose a new transfer folder.")
    fixture = assembly.fixture
    if part not in assembly.part_ids:
        raise ValueError("Select an existing component.")
    with TemporaryDirectory(dir=destination.parent) as folder:
        root = Path(folder)/"transfer"
        root.mkdir()
        step = root/"component.step"
        assembly.export_step(step, part=part)
        (root/"design.json").write_bytes(fixture.to_bytes())
        _json(root/"anvil.json", dict(schema_version="1.0", shape="step",
                                      mesh_size_m=size, step_units="mm"))
        info = dict(schema_version=1, component=part, design_revision=fixture.revision,
                    units="mm", flow_axis="-Z", ports=_ports(fixture, part),
                    whisper="External flow around one solid. No internal flow domain or fan forcing.",
                    anvil="Import component.step with anvil.json. Assign materials, loads and supports.",
                    sha256={p.name:_digest(p) for p in root.iterdir()})
        _json(root/"transfer.json", info)
        root.rename(destination)
    return info
