"""Testable editor state and atomic project saves for WILLOW."""

from collections import OrderedDict, deque
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from pathlib import Path
import os
import re
from tempfile import TemporaryDirectory

from .publish import publish
from . import FitEnvelope, _MAX_PROJECT_BYTES, sample
from .cad import build, geometry_key


def read_project(path: Path) -> FitEnvelope:
    if not path.is_file():
        raise ValueError("Choose a regular WILLOW project file")
    with path.open("rb") as source:
        return FitEnvelope.from_bytes(source.read(_MAX_PROJECT_BYTES + 1))


def to_um(text: str) -> int:
    if not re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,3})?", text.strip()):
        raise ValueError("Enter millimeters with up to three decimal places, such as 53.125.")
    try:
        value = int(Decimal(text.strip()) * 1000)
    except InvalidOperation as exc:
        raise ValueError("Enter a millimeter value") from exc
    return value


def build_preview(fixture, previous=None):
    """Build all display data before publishing a new design to the editor."""
    if previous and (fixture.parameters is None or fixture.geometry_revision != previous[0].fixture.geometry_revision):
        previous = None
    assembly = build(fixture, previous[0] if previous else None)
    return assembly, tuple(assembly.triangles(previous))


class EditorState:
    def __init__(self, fixture=None):
        self.assembly, self.preview = build_preview(sample() if fixture is None else fixture)
        self.initial_revision = self.fixture.revision
        self.saved_revision = None
        self.path = None
        self.past = deque(maxlen=64)
        self.future = deque(maxlen=64)
        self._recent = OrderedDict()

    @property
    def fixture(self):
        return self.assembly.fixture

    def cached(self, candidate):
        key = geometry_key(candidate)
        if key == geometry_key(self.fixture):
            return replace(self.assembly, fixture=candidate), self.preview
        if key in self._recent:
            assembly, preview = self._recent[key]
            return replace(assembly, fixture=candidate), preview
        return None

    def commit(self, built, *, remember=True):
        assembly, preview = built
        if assembly.fixture == self.fixture:
            return
        if remember:
            self.past.append(self.fixture)
            self.future.clear()
        if assembly.shapes is not self.assembly.shapes:
            self._recent.pop(geometry_key(assembly.fixture), None)
            key = geometry_key(self.fixture)
            self._recent[key] = self.assembly, self.preview
            self._recent.move_to_end(key)
            if len(self._recent) > 2:
                self._recent.popitem(last=False)
        self.assembly, self.preview = assembly, preview

    def apply_fixture(self, candidate):
        self.commit(self.cached(candidate) or build_preview(candidate, (self.assembly, self.preview)))

    def apply(self, *, label, outer, length, dummy):
        self.apply_fixture(replace(self.fixture, label=label, shroud_outer_diameter_um=to_um(outer),
                                   shroud_length_um=to_um(length), motor_envelope_diameter_um=to_um(dummy)))

    def history(self, *, redo=False):
        source, destination = (self.future, self.past) if redo else (self.past, self.future)
        if not source:
            return False
        target = source[-1]
        built = self.cached(target) or build_preview(target)
        destination.append(self.fixture)
        source.pop()
        self.commit(built, remember=False)
        return True

    def open(self, path: Path):
        fixture = read_project(path)
        built = self.cached(fixture) or build_preview(fixture)
        self.assembly, self.preview = built
        self.path, self.saved_revision = path, fixture.revision
        self.initial_revision = fixture.revision
        self.past.clear()
        self.future.clear()
        self._recent.clear()

    def save(self, path: Path, *, overwrite=False):
        if path.suffix.lower() != ".json":
            raise ValueError("Choose a WILLOW .json project file")
        if os.path.lexists(path) and (not overwrite or not path.is_file() or path.is_symlink()):
            raise FileExistsError(f"Cannot replace {path}")
        if self.saved_revision is not None and path == self.path:
            if not path.is_file() or read_project(path).revision != self.saved_revision:
                raise ValueError("The project on disk changed. Use Save As to preserve both versions.")
        with TemporaryDirectory(prefix=".willow-save-", dir=path.parent) as stage:
            pending = Path(stage) / "project.json"
            pending.write_bytes(self.fixture.to_bytes())
            publish(pending, path, overwrite=overwrite)
        self.path = path
        self.saved_revision = self.fixture.revision
