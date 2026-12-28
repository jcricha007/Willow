"""Versioned, non-flight packaging fixture for the WILLOW CAD workbench."""

from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import re
from .mass import Assignment
from .installation import Installation

from .parameters import BASELINE, BODY_CONTROLS, CONTROLS, EdfParameters, Layout, PROFILE_KEYS, has_profile

_MAX_PROJECT_BYTES = 8192
_MODEL_FIELDS = (
    "shroud_outer_diameter_um",
    "shroud_length_um",
    "motor_envelope_diameter_um",
)
_DOCUMENT_FIELDS = frozenset(("schema_version", "kind", "label", *_MODEL_FIELDS))
_KIND = "willow_fit_envelope"


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate WILLOW project field")
        result[key] = value
    return result


@dataclass(frozen=True, slots=True)
class EdfReference:
    """Immutable catalog identity, separate from a user's editable dimensions."""

    brand: str
    model: str
    asin: str
    rotor_diameter_um: int
    blades: int
    motor_kv: int
    cells: int

    @property
    def title(self):
        return f"{self.brand} {self.rotor_diameter_um / 1000:.0f} mm EDF"

    @property
    def description(self):
        return f"{self.blades} blades · {self.motor_kv} KV · {self.cells}S"


# Freeze this record for v2 projects. See README for the dimensional sources.
POWERFUN_V2 = EdfReference("Powerfun", "PF-EDF-AM02", "B07MVV5L5N", 90_000, 12, 1450, 6)

POWERFUN = replace(POWERFUN_V2, rotor_diameter_um=90_200)
POWERFUN_DRAWING = "PF-EDF-AM02-drawing-1"
POWERFUN_PARAMETRIC = "PF-EDF-AM02-parametric-1"


@dataclass(frozen=True, slots=True)
class FitEnvelope:
    """Immutable fixture data. Integer micrometers avoid unit/rounding drift."""

    label: str
    shroud_outer_diameter_um: int
    shroud_length_um: int
    motor_envelope_diameter_um: int
    reference: EdfReference | None = None
    geometry_revision: str | None = None
    parameters: EdfParameters | None = None
    assignments: tuple[Assignment, ...] = ()
    installation: Installation = Installation()

    def __post_init__(self):
        if type(self.installation) is not Installation or (self.installation.names() and not self.parameters):
            raise ValueError("Installation requires a parametric design.")
        if type(self.assignments) is not tuple or any(type(a) is not Assignment for a in self.assignments):
            raise ValueError("Invalid mass inputs.")
        if self.assignments:
            names = [a.part for a in self.assignments]
            if (self.parameters is None or len(names) != len(set(names))
                    or not set(names) <= set(self.part_names())):
                raise ValueError("Expected one mass assignment per named EDF component.")
        if (self.geometry_revision, self.reference) not in (
                (None, None), (None, POWERFUN_V2), (POWERFUN_DRAWING, POWERFUN),
                (POWERFUN_PARAMETRIC, POWERFUN)):
            raise ValueError("Unknown WILLOW EDF reference")
        if ((self.geometry_revision == POWERFUN_PARAMETRIC) != (self.parameters is not None)
                or (self.parameters is not None and type(self.parameters) is not EdfParameters)):
            raise ValueError("Invalid WILLOW parameter record for this revision")
        if (type(self.label) is not str or not self.label.strip() or len(self.label) > 80
                or not self.label.isprintable()):
            raise ValueError("Use a printable WILLOW label of 1 to 80 characters")
        for field in _MODEL_FIELDS:
            value = getattr(self, field)
            if type(value) is not int or not 1 <= value <= 10_000_000:
                raise ValueError(f"{field} must be a positive, bounded integer in micrometers")
        if self.motor_envelope_diameter_um >= self.shroud_outer_diameter_um:
            raise ValueError("The motor envelope must be narrower than the outer shroud")
        if self.parameters is not None:
            for control in BODY_CONTROLS:
                control.check(getattr(self, control.key))
            self.layout().validate()
            if self.installation.names():
                self.installation.envelope(self.layout())
            if (self.assignments or self.installation.names()) and len(self.to_bytes()) > _MAX_PROJECT_BYTES:
                raise ValueError("WILLOW design exceeds 8 KiB.")

    def part_names(self):
        from .powerfun import PARTS
        return tuple(name for name, _ in PARTS) + self.installation.names()

    def values(self):
        values = {key: getattr(self, key) for key in _MODEL_FIELDS}
        if self.parameters is not None:
            values.update(asdict(self.parameters))
        return values

    @property
    def modified_parameters(self):
        return tuple(k for k, v in self.values().items() if v != CONTROLS[k].baseline) if self.parameters else ()

    def file_stem(self):
        if self.reference and self.label == drawing().label:
            return self.reference.model + ("-variant" if self.modified_parameters else "")
        name = re.sub(r"[^\w-]+", "_", self.label, flags=re.ASCII).strip("_-") or "EDF"
        return f"WILLOW_{name}"

    def with_values(self, label, values):
        if values.keys() != self.values().keys():
            raise ValueError("Incomplete WILLOW parameter set")
        body = {key: values[key] for key in _MODEL_FIELDS}
        parameters = self.parameters
        if parameters is not None:
            parameters = EdfParameters(**{k: v for k, v in values.items() if k not in body})
        return replace(self, label=label, parameters=parameters, **body)

    def layout(self):
        return Layout(*(getattr(self, key) / 1000 for key in _MODEL_FIELDS), self.parameters or BASELINE)

    def enable_parameters(self):
        if self.geometry_revision != POWERFUN_DRAWING:
            raise ValueError("Open a saved Powerfun drawing to enable its component parameters.")
        # Schema 3 fitted the rail automatically on a shortened housing.
        center = min(BASELINE.rail_center_um, self.shroud_length_um - 17500 - BASELINE.rail_length_um // 2)
        return replace(self, geometry_revision=POWERFUN_PARAMETRIC,
                       parameters=replace(BASELINE, rail_center_um=center))

    def to_bytes(self) -> bytes:
        document = {"schema_version": 1, "kind": _KIND, "label": self.label}
        if self.reference is not None:
            document.update(schema_version=2, reference=asdict(self.reference))
        if self.geometry_revision:
            document.update(schema_version=3, geometry_revision=self.geometry_revision)
        if self.parameters is not None:
            record = asdict(self.parameters)
            if has_profile(self.parameters):
                document.update(schema_version=5, parameters=record)
            else:
                document.update(schema_version=4, parameters={k: v for k, v in record.items() if k not in PROFILE_KEYS})
        document.update((field, getattr(self, field)) for field in _MODEL_FIELDS)
        if self.assignments:
            document["assignments"] = [asdict(a) for a in self.assignments]
        if self.installation.names():
            document["installation"] = asdict(self.installation)
        return (json.dumps(document, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")) + "\n").encode("utf-8")

    @property
    def revision(self) -> str:
        return "sha256:" + sha256(self.to_bytes()).hexdigest()

    @classmethod
    def from_bytes(cls, payload: bytes):
        if type(payload) is not bytes or len(payload) > _MAX_PROJECT_BYTES:
            raise ValueError("Expected WILLOW JSON bytes within the 8 KiB limit")
        try:
            document = json.loads(payload.decode("utf-8-sig"), object_pairs_hook=_unique_keys)
        except (UnicodeError, RecursionError) as exc:
            raise ValueError("Invalid WILLOW project JSON") from exc
        if not isinstance(document, dict):
            raise ValueError("Expected a WILLOW project object")
        version = document.get("schema_version")
        if type(version) is not int or version not in (1, 2, 3, 4, 5) or document.get("kind") != _KIND:
            raise ValueError("Unsupported WILLOW project kind or schema")
        expected = _DOCUMENT_FIELDS if version == 1 else _DOCUMENT_FIELDS | {"reference"}
        parameters = None
        assignments = ()
        installation = Installation()
        if version >= 4 and "installation" in document:
            expected = expected | {"installation"}
            installation = Installation.read(document["installation"])
        if version >= 4 and "assignments" in document:
            expected = expected | {"assignments"}
            rows = document["assignments"]
            if not isinstance(rows, list) or not rows or any(
                    type(r) is not dict or r.keys() != Assignment.__dataclass_fields__.keys() for r in rows):
                raise ValueError("Invalid component mass assignments.")
            assignments = tuple(Assignment(**r) for r in rows)
        if version >= 4:
            expected = expected | {"parameters"}
            record = document.get("parameters")
            keys = set(asdict(BASELINE))
            if version == 4:
                keys -= PROFILE_KEYS
            if not isinstance(record, dict) or record.keys() != keys:
                raise ValueError("Missing or unexpected WILLOW design parameters")
            parameters = EdfParameters(**record)
        if version >= 3:
            expected = expected | {"geometry_revision"}
            if document.get("geometry_revision") != (POWERFUN_PARAMETRIC if version >= 4 else POWERFUN_DRAWING):
                raise ValueError("Unknown WILLOW geometry revision")
        if document.keys() != expected:
            raise ValueError("Missing or unexpected fields in WILLOW project")
        reference = None
        if version >= 2:
            reference = POWERFUN if version >= 3 else POWERFUN_V2
            record = document["reference"]
            # Enforce integer units even where JSON floats would compare equal.
            if (not isinstance(record, dict) or record != asdict(reference)
                    or any(type(v) not in (str, int) for v in record.values())):
                raise ValueError("Unknown or modified EDF reference")
        return cls(label=document["label"], reference=reference, parameters=parameters, assignments=assignments,
                   geometry_revision=document.get("geometry_revision"), installation=installation,
                   **{key: document[key] for key in _MODEL_FIELDS})


def drawing() -> FitEnvelope:
    """Archived schema 3 drawing model."""
    return FitEnvelope(f"{POWERFUN.title} · {POWERFUN.motor_kv} KV {POWERFUN.cells}S",
                       *(c.baseline for c in BODY_CONTROLS), POWERFUN, POWERFUN_DRAWING)


def sample() -> FitEnvelope:
    """New parametric design based on the measured Powerfun drawing."""
    return replace(drawing(), geometry_revision=POWERFUN_PARAMETRIC, parameters=BASELINE)


def synthetic() -> FitEnvelope:
    """Original v1 acceptance fixture, retained for reproducible comparisons."""
    return FitEnvelope("Synthetic fit-check envelope", 90_000, 50_000, 25_000)
