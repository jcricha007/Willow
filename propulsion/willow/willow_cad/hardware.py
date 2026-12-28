"""Portable WILLOW hardware. Geometry is inline, never a saved file reference."""
from base64 import b64decode, b64encode
from dataclasses import replace
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from . import FitEnvelope, _unique_keys, sample
from .powerfun import PARTS
from .publish import publish

STEP_LIMIT = 64 * 1024**2
LIBRARY_LIMIT = 192 * 1024**2
SLOTS = tuple(name for name, _ in PARTS)
PRESETS = {
    "Powerfun PF-EDF-AM02": ({}, "Drawing reconstruction. See WILLOW drawing reference."),
    "WeMoTec Mini Fan evo": (
        dict(blade_count=9, rotor_diameter_um=68000, tip_clearance_um=500,
             shroud_outer_diameter_um=75000),
        "https://shop.wemotec.com/Mini-Fan-evo-9-blades"),
    "WeMoTec Midi Fan evo": (
        dict(blade_count=11, rotor_diameter_um=87500, tip_clearance_um=750,
             shroud_outer_diameter_um=96000),
        "https://shop.wemotec.com/Rotor-Midi-Fan-evo-11-blades"),
}


def preset(name):
    base = sample()
    overrides, _ = PRESETS[name]
    if not overrides:
        return base
    return base.with_values(name + " - fit study", dict(base.values(), **overrides))


def label(text):
    if type(text) is not str or not text.strip() or not text.isprintable() or len(text) > 80:
        raise ValueError("Use a printable hardware name of 1 to 80 characters.")
    return text.strip()


def bounded(path, limit):
    path = Path(path)
    if not path.is_file():
        raise ValueError("Choose a regular file.")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError(f"Choose a nonempty file up to {limit // 1024**2} MiB.")
    return data


def read_shape(data):
    """Read neutral solids with native STEP unit conversion. No project paths."""
    from .cad import backend
    cq = backend()
    if not data.lstrip().startswith(b"ISO-10303-21;"):
        raise ValueError("Select a STEP Part 21 model.")
    with TemporaryDirectory(prefix="willow-read-") as folder:
        path = Path(folder) / "component.step"
        path.write_bytes(data)
        solids = cq.importers.importStep(str(path)).solids().vals()
    if not 1 <= len(solids) <= 128 or not all(s.isValid() and s.Volume() > 0 for s in solids):
        raise ValueError("Expected 1 to 128 valid solid bodies in this STEP.")
    shape = cq.Compound.makeCompound(solids)
    box = shape.BoundingBox()
    if not all(math.isfinite(d) and 0 < d <= 10000 for d in (box.xlen, box.ylen, box.zlen)):
        raise ValueError("Check the STEP dimensions and units.")
    return shape


def component(path, slot):
    if slot not in SLOTS:
        raise ValueError("Choose the WILLOW part to substitute.")
    raw = bounded(path, STEP_LIMIT)
    shape = read_shape(raw)
    box = shape.BoundingBox()
    return {"kind": "step", "slot": slot, "sha256": sha256(raw).hexdigest(),
            "step": b64encode(raw).decode("ascii"),
            "size_mm": [box.xlen, box.ylen, box.zlen]}


def step_bytes(row):
    if not isinstance(row.get("step"), str):
        raise ValueError("Missing embedded STEP.")
    data = b64decode(row["step"], validate=True)
    if not 0 < len(data) <= STEP_LIMIT or sha256(data).hexdigest() != row.get("sha256"):
        raise ValueError("Supplier STEP identity changed or missing.")
    return data


def _vector(values, limit, units):
    if (not isinstance(values, (tuple, list)) or len(values) != 3 or
            any(type(v) not in (float, int) or abs(v) > limit or not math.isfinite(v) for v in values)):
        raise ValueError(f"Enter three finite XYZ values within ±{limit} {units}.")
    return list(values)


def substitute(assembly, row, offsets=(0., 0., 0.), rotations=(0., 0., 0.)):
    """Rotate around fixed X, Y and Z axes through the supplier origin, then translate."""
    if assembly.fixture.parameters is None or assembly.part_ids[:len(SLOTS)] != SLOTS:
        raise ValueError("Use a parametric WILLOW design for component substitution.")
    offsets = _vector(offsets, 10000, "mm")
    rotations = _vector(rotations, 180, "degrees")
    shape = read_shape(step_bytes(row))
    for axis, angle in zip(((1, 0, 0), (0, 1, 0), (0, 0, 1)), rotations):
        if angle:
            shape = shape.rotate((0, 0, 0), axis, angle)
    shape = shape.translate(tuple(offsets))
    shapes = list(assembly.shapes)
    shapes[SLOTS.index(row["slot"])] = shape
    return replace(assembly, shapes=tuple(shapes))


def _pair_fit(body, other):
    """Classify one pair of solids. Surface contact alone removes no material."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.TopTools import TopTools_ListOfShape
    from cadquery import Shape

    args, tools = TopTools_ListOfShape(), TopTools_ListOfShape()
    args.Append(body.wrapped)
    tools.Append(other.wrapped)
    operation = BRepAlgoAPI_Common()
    operation.SetNonDestructive(True)
    operation.SetArguments(args)
    operation.SetTools(tools)
    operation.Build()
    if not operation.IsDone():
        raise ValueError("Intersection failed.")
    common = Shape.cast(operation.Shape())
    if common.isNull() or not common.isValid():
        raise ValueError("Invalid intersection.")
    volumes = [s.Volume(1e-8) for s in common.Solids()]
    if any(not math.isfinite(v) or v <= 0 for v in volumes):
        raise ValueError("Invalid overlap volume.")
    if volumes:
        return "Overlap", math.fsum(volumes)
    gap = body.distance(other)
    if not math.isfinite(gap) or gap < 0:
        raise ValueError("Invalid separation.")
    return ("Contact" if gap <= 1e-6 else "Separated"), 0.0


def supplier_fit(assembly, slot):
    """Report each supplier solid against retained parts, without double-counting totals."""
    if slot not in SLOTS or assembly.part_ids[:len(SLOTS)] != SLOTS:
        raise ValueError("Choose a supplier slot in the parametric assembly.")
    bodies = assembly.shapes[SLOTS.index(slot)].Solids()
    if not bodies:
        raise ValueError("Supplier component has no solid bodies.")
    rows = []
    for index, body in enumerate(bodies, 1):
        for name, other in zip(assembly.part_ids, assembly.shapes, strict=True):
            if name == slot:
                continue
            try:
                status, volume = _pair_fit(body, other)
            except Exception as exc:
                raise RuntimeError(f"Fit check incomplete for {slot} body {index} and {name}: {exc}") from exc
            rows.append((index, name, status, volume))
    return rows


def study_record(design, library, supplier, offsets, rotations):
    part = library.items.get(supplier, {})
    if part.get("kind") != "step" or design.parameters is None:
        raise ValueError("Choose a supplier STEP and a parametric EDF first.")
    return dict(kind="study", supplier=supplier, sha256=part["sha256"], slot=part["slot"],
                design=design.to_bytes().decode(), revision=design.revision,
                translation_mm=_vector(offsets, 10000, "mm"),
                rotation_deg=_vector(rotations, 180, "degrees"))


def _study_design(row, items):
    if (set(row) != {"kind", "supplier", "sha256", "slot", "design", "revision",
                     "translation_mm", "rotation_deg"} or not isinstance(row["design"], str)
            or not isinstance(row["supplier"], str)):
        raise ValueError("Incomplete supplier study.")
    part = items.get(row["supplier"])
    if (not isinstance(part, dict) or part.get("kind") != "step" or
            part.get("sha256") != row["sha256"] or part.get("slot") != row["slot"]):
        raise ValueError(f"Keep the original STEP '{row['supplier']}' while a saved study uses it.")
    design = FitEnvelope.from_bytes(row["design"].encode())
    if design.parameters is None or design.revision != row["revision"]:
        raise ValueError("The saved EDF revision does not match the supplier study.")
    _vector(row["translation_mm"], 10000, "mm")
    _vector(row["rotation_deg"], 180, "degrees")
    return design


def reopen_study(library, name):
    """Rebuild only on explicit preview. Never change the active design or installed EDF."""
    from .cad import build
    row = library.items[name]
    design = _study_design(row, library.items)
    return substitute(build(design), library.items[row["supplier"]],
                      row["translation_mm"], row["rotation_deg"])


def validate_item(row):
    if not isinstance(row, dict):
        raise ValueError("Invalid hardware entry.")
    if row.get("kind") in ("motor", "esc", "battery", "bench"):
        from .bench import validate_run, validate_part
        if row["kind"] == "bench":
            validate_run(row)
        else:
            validate_part(row)
        return
    if row.get("kind") == "edf" and set(row) == {"kind", "design"} and type(row["design"]) is str:
        FitEnvelope.from_bytes(row["design"].encode())
    elif row.get("kind") == "step" and set(row) == {"kind", "slot", "sha256", "step", "size_mm"}:
        step_bytes(row)
        dims = row["size_mm"]
        if (row["slot"] not in SLOTS or not isinstance(dims, list) or len(dims) != 3
                or not all(type(v) in (float, int) and 0 < v <= 10000 for v in dims)):
            raise ValueError("Invalid STEP slot or dimensions.")
    else:
        raise ValueError("Unsupported hardware record.")


class Library:
    """An immutable serialized revision lets Save detect edits without re-reading STEP."""
    def __init__(self, items=None):
        items = {} if items is None else items
        if not isinstance(items, dict) or len(items) > 500:
            raise ValueError("Expected at most 500 hardware entries.")
        for name, row in items.items():
            if label(name) != name or name in PRESETS:
                raise ValueError("Use a unique name for a custom record.")
            if isinstance(row, dict) and row.get("kind") == "study":
                _study_design(row, items)
            else:
                validate_item(row)
        version = 2 if any(r["kind"] == "study" for r in items.values()) else 1
        self.payload = json.dumps({"version": version, "items": items}, ensure_ascii=False,
                                  allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
        if len(self.payload) > LIBRARY_LIMIT:
            raise ValueError("Hardware library exceeds 192 MiB.")
        self.items = items

    @classmethod
    def read(cls, payload):
        if not isinstance(payload, bytes) or len(payload) > LIBRARY_LIMIT:
            raise ValueError("Invalid WILLOW library size.")
        data = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique_keys)
        if (not isinstance(data, dict) or set(data) != {"version", "items"}
                or type(data["version"]) is not int or data["version"] not in (1, 2)
                or not isinstance(data["items"], dict)):
            raise ValueError("Unsupported WILLOW library version.")
        if data["version"] == 1 and any(isinstance(r, dict) and r.get("kind") == "study"
                                        for r in data["items"].values()):
            raise ValueError("Supplier studies require library version 2.")
        return cls(data["items"])

    def add(self, name, row):
        name = label(name)
        if name in self.items or name in PRESETS:
            raise ValueError("That name is in use. Choose a new revision name.")
        return Library({**self.items, name: row})

    def save(self, path, *, overwrite=False):
        path = Path(path)
        with TemporaryDirectory(dir=path.parent, prefix=".willow-library-") as folder:
            stage = Path(folder) / "library"
            stage.write_bytes(self.payload)
            publish(stage, path, overwrite=overwrite)
