"""Manual cross-runtime smoke test. See README for the four invocations."""
import json
from pathlib import Path
import sys


def check(mode, folder):
    step = folder/"component.step"
    if mode == "generate":
        from test_transfers import ARGS, MOVING, RAW, record
        from willow_cad import sample
        from willow_cad.cad import build
        from willow_cad.performance import write_report
        from willow_cad.transfers import operating_map, export_component

        export_component(build(sample()), "Motor_shaft", folder, 1)
        write_report(folder/"map.json", operating_map([record(MOVING), record()], [RAW, MOVING], **ARGS))
    elif mode == "whisper":
        from whisper.workbench.cfd_mesh3d import step_reference_length

        length = step_reference_length(step, read_config_files=False)
        assert abs(length-.0842) < 1e-6, length
        print("STEP reference length in metres", length)
    elif mode == "anvil":
        from anvil.solids import SolidGeometry
        from anvil.solid_meshing import mesh_solid

        data = json.loads((folder/"transfer.json").read_bytes())
        recipe = SolidGeometry.model_validate_json((folder/"anvil.json").read_bytes())
        output = mesh_solid(recipe, folder/"runs", step_file=step,
                            expected_cad_sha256=data["sha256"][step.name])
        elements = json.loads((output/"mesh.json").read_bytes())["tetrahedra"]
        assert elements
        print("Tetrahedra", len(elements))
    elif mode == "redpoint":
        from redpoint.engineering.propulsion_operating import validate_map, evaluate_map

        data = json.loads((folder/"map.json").read_bytes())
        validate_map(data)
        q = evaluate_map(data, 100, 5, 2)["quantities"]
        assert q["installed_operating_thrust"]["value"] == 10
        assert q["lower_operating_thrust"]["value"] == 9
        assert evaluate_map(data, 100, 11, 2)["status"] == "outside_declared_map"
        print("Twin-engine interpolation and bounds passed")
    else:
        raise ValueError("Choose generate, whisper, anvil or redpoint.")


if __name__ == "__main__":
    check(sys.argv[1], Path(sys.argv[2]).resolve())
