"""Optional acceptance against a separate, trusted standalone HELIX checkout."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys


def check(root, bridge):
    sys.path[:0] = [str(root / p) for p in (
        "software/prism/src", "software/skyfall", "software/owned-process/src")]
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "propulsion/willow"))
    from willow_cad import sample
    from willow_cad.hardware import Library
    from willow_cad.mass import Assignment
    from willow_cad.workspace import Workspace
    from prism.integrated import model, willow_stack
    from prism.persistence import encode_document
    from helix import portable

    def call(*args):
        completed = subprocess.run([bridge, *args], capture_output=True, timeout=150, check=True)
        return json.loads(completed.stdout) if completed.stdout else None

    with TemporaryDirectory() as td:
        folder = Path(td)
        edf = sample()
        edf = replace(edf, assignments=tuple(Assignment(part, grams=10) for part in edf.part_names()))
        first = Workspace(edf, Library())
        first.save(folder / "initial.willow")
        first.export_design(folder / "edf.json", helix=True)
        engine = willow_stack.read_stack(folder / "edf.json")
        aircraft = willow_stack.select_stack(model.new_project(verify_external_inputs=False),
                                             engine, verify_external_inputs=False)
        assert aircraft["propulsion"]["willow_revision"] == edf.revision
        assert aircraft["propulsion"]["weight_g"] == 80
        assert aircraft["propulsion"]["static_thrust_n"] is None
        native = encode_document(aircraft).encode()
        airplane = folder / "Aircraft.helix"
        airplane.write_bytes(native)
        base = folder / "Aircraft.valinor"
        portable.write_project(airplane, base)
        info = call("list", base)
        aircraft_row, = info["documents"]
        assert not aircraft_row["willow"]
        paired = folder / "Paired.valinor"
        together = call("add", base, info["token"], folder / "initial.willow", paired)
        assert together["documents"][0] == aircraft_row
        doc = together["documents"][1]["id"]
        second = replace(first, design=replace(edf, label="Revision B"))
        second.save(folder / "second.willow")
        revised = folder / "Edited.valinor"
        result = call("revise", paired, together["token"], doc, folder / "second.willow", revised)
        assert result["documents"][0] == aircraft_row and result["documents"][1]["id"] == doc
        recovered = folder / "Recovered.helix"
        portable.extract(revised, recovered, document=aircraft_row["id"])
        assert recovered.read_bytes() == native
        reopened = model.load_project_document(json.loads(recovered.read_bytes()), source_path=recovered,
                                               verify_external_inputs=False)
        assert reopened["propulsion"]["willow_revision"] == edf.revision
        call("extract", revised, doc, folder / "old.willow", result["history"][-1]["id"])
        assert (folder / "old.willow").read_bytes() == first.encode()
        print("HELIX installed an 8-part EDF with 80 g synthetic mass. The aircraft and old EDF survived revision.")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
