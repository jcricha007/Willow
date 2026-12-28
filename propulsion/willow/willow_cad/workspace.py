"""A portable EDF and its separate hardware library, with no external paths."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from . import FitEnvelope, _MAX_PROJECT_BYTES
from .hardware import Library, LIBRARY_LIMIT, bounded
from .publish import publish

MAGIC = b"WILLOW/1\n"
LIMIT = 193 * 1024**2
FORMAT = "willow-workspace/1"


def digest(raw):
    return sha256(raw).hexdigest()


@dataclass(frozen=True)
class Workspace:
    design: FitEnvelope
    library: Library

    def encode(self):
        # Keep the two native JSON streams independent and avoid base64 of
        # already encoded supplier parts. The last 32 bytes cover the header too.
        design = self.design.to_bytes()
        if not 0 < len(design) <= _MAX_PROJECT_BYTES:
            raise ValueError("EDF exceeds the 8 KiB design limit.")
        payload = MAGIC + len(design).to_bytes(4, "little") + design + self.library.payload
        return payload + sha256(payload).digest()

    @classmethod
    def decode(cls, raw):
        if type(raw) is not bytes or len(raw) > LIMIT or not raw.startswith(MAGIC):
            raise ValueError("Expected a WILLOW v1 workspace.")
        offset = len(MAGIC) + 4
        size = int.from_bytes(raw[len(MAGIC):offset], "little")
        end = offset + size
        if not (0 < size <= _MAX_PROJECT_BYTES and 0 < len(raw) - end - 32 <= LIBRARY_LIMIT):
            raise ValueError("Invalid WILLOW workspace lengths.")
        if sha256(memoryview(raw)[:-32]).digest() != raw[-32:]:
            raise ValueError("WILLOW workspace checksum mismatch.")
        try:
            return cls(FitEnvelope.from_bytes(raw[offset:end]), Library.read(raw[end:-32]))
        except (RecursionError, TypeError, KeyError, OverflowError) as exc:
            raise ValueError("Malformed WILLOW workspace.") from exc

    @classmethod
    def read(cls, path):
        return cls.decode(bounded(path, LIMIT))

    def summary(self, raw):
        design = self.design
        p = design.parameters
        return dict(format=FORMAT, sha256=digest(raw), label=design.label, revision=design.revision,
                    rotor_mm=p.rotor_diameter_um / 1000 if p else None,
                    blades=p.blade_count if p else None,
                    diameter_mm=design.shroud_outer_diameter_um / 1000,
                    length_mm=design.shroud_length_um / 1000,
                    components=list(design.part_names()) if p else [],
                    mass_assignments=len(design.assignments),
                    hardware=dict(Counter(row["kind"] for row in self.library.items.values())))

    def save(self, path):
        path = Path(path)
        if path.suffix.lower() != ".willow":
            raise ValueError("Choose a new .willow filename.")
        write_new(path, self.encode())

    def export_design(self, path, *, helix=False):
        if helix and not self.design.parameters:
            raise ValueError("Enable parametric controls before exporting to HELIX.")
        if Path(path).suffix.lower() != ".json":
            raise ValueError("Choose a new .json filename.")
        write_new(Path(path), self.design.to_bytes())


def write_new(path, raw):
    with TemporaryDirectory(dir=path.parent, prefix=".willow-") as folder:
        staged = Path(folder) / "snapshot"
        staged.write_bytes(raw)
        publish(staged, path, overwrite=False)
