from dataclasses import replace

import pytest

from willow_cad import FitEnvelope, sample, drawing, synthetic
from willow_cad.__main__ import main
from willow_cad.hardware import Library, component, study_record
from willow_cad.installation import Installation, Duct, configure
from willow_cad.mass import Assignment
from willow_cad.workspace import Workspace, MAGIC, digest
from test_performance import record


def test_package_with_duct_mass_library_and_bench(tmp_path):
    base = configure(sample(), Installation(exhaust=Duct(35000, 86000, 1500)))
    design = replace(base, assignments=(Assignment("Impeller", grams=12),))
    lib = Library().add("My EDF", {"kind": "edf", "design": design.to_bytes().decode()})
    lib = lib.add("Static", record())
    source, hardware = tmp_path / "design.json", tmp_path / "parts.willowlib"
    source.write_bytes(design.to_bytes())
    hardware.write_bytes(lib.payload)
    saved = tmp_path / "Twin study.willow"
    assert main(["pack", saved.as_posix(), "--design", str(source), "--library", str(hardware)]) == 0
    source.unlink()
    hardware.unlink()
    w = Workspace.read(saved)
    assert w.design == design and w.library.payload == lib.payload
    info = w.summary(saved.read_bytes())
    assert info["sha256"] == digest(saved.read_bytes())
    assert info["hardware"] == {"bench": 1, "edf": 1}
    assert info["mass_assignments"] == 1 and len(info["components"]) == 9
    assert main(["helix", str(saved), str(source)]) == 0
    assert main(["library", str(saved), str(hardware)]) == 0
    assert FitEnvelope.from_bytes(source.read_bytes()).revision == design.revision
    assert hardware.read_bytes() == lib.payload
    assert main(["design", str(saved), str(source)]) == 2
    assert main(["pack", str(saved)]) == 2
    assert Workspace.read(saved).design == design


def test_supplier_study_does_not_require_original_step(tmp_path):
    cq = pytest.importorskip("cadquery")
    step = tmp_path / "motor.step"
    cq.exporters.export(cq.Workplane().box(3, 5, 7), str(step))
    library = Library().add("Motor", component(step, "Motor_case"))
    study = study_record(sample(), library, "Motor", (0, 0, 7), (5, 0, 0))
    workspace = Workspace(sample(), library.add("Fit", study))
    data = workspace.encode()
    step.unlink()
    restored = Workspace.decode(data)
    assert restored.library.payload == workspace.library.payload
    assert restored.library.items["Fit"]["revision"] == restored.design.revision


@pytest.mark.parametrize("design", [drawing(), synthetic(), sample()])
def test_format_and_legacy(tmp_path, design):
    w = Workspace(design, Library())
    data = w.encode()
    assert Workspace.decode(data).encode() == data
    assert w.summary(data)["revision"] == design.revision
    for bad in [data[:-1], data + b"x", MAGIC + b"\xff"*4 + data[13:], b"X" + data[1:],
                data[:-1] + bytes([data[-1] ^ 1])]:
        with pytest.raises(ValueError):
            Workspace.decode(bad)
    if design.parameters is None:
        with pytest.raises(ValueError):
            w.export_design(tmp_path / "legacy.json", helix=True)


def test_inner_validation_even_with_fresh_checksum():
    from hashlib import sha256
    raw = Workspace(sample(), Library()).encode()
    for key in (b'"schema_version":4', b'"version":1'):
        assert key in raw
        bad = raw[:-32].replace(key, key[:-1]+b"9", 1)
        with pytest.raises(ValueError):
            Workspace.decode(bad + sha256(bad).digest())
