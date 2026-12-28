"""Immutable mass inputs. Reading a saved design requires no catalog or CAD."""
from dataclasses import dataclass
from math import isfinite
import re


@dataclass(frozen=True)
class Assignment:
    part: str
    grams: float = 0.
    density: float = 0.
    material: str = ""
    revision: int = 0
    digest: str = ""

    def __post_init__(self):
        if not isinstance(self.part, str) or not self.part:
            raise ValueError("Invalid component.")
        for value in (self.grams, self.density):
            if type(value) not in (float, int) or not 0 <= value <= 1e7 or not isfinite(value):
                raise ValueError("Use finite positive densities and masses.")
        if not (self.density or self.grams):
            raise ValueError("Select a density or supply a component mass.")
        if type(self.revision) is not int or not all(type(v) is str for v in (self.material, self.digest)):
            raise ValueError("Invalid material identity.")
        if self.density:
            if (not 0 < self.revision <= 2**31-1 or not 0 < len(self.material) <= 120
                    or not self.material.isprintable() or not re.fullmatch("sha256:[0-9a-f]{64}", self.digest)):
                raise ValueError("Missing FOUNDRY revision or digest.")
        elif self.revision or self.material or self.digest:
            raise ValueError("A material needs a recorded density.")

    @classmethod
    def from_card(cls, part, card, grams=0.):
        doc = card.document
        value = doc["properties"].get("density", {})
        if (doc["family"] == "fluid" or value.get("unit") not in ("kg/m3", "kg/m³")
                or value.get("basis") in (None, "synthetic_demo", "user_estimate") or not value.get("source")):
            raise ValueError("Select a sourced solid density in kg/m³.")
        return cls(part, grams, value["value"], card.ref.material_id, card.ref.revision, card.ref.digest)


def materials():
    from skyfall.foundry_volumes import load_volumes
    from skyfall.foundry_library import personal_cards, personal_root
    library, errors = personal_cards(personal_root())
    for volume in load_volumes():
        library = library.merge(volume.cards)
    options = {}
    for card in library.search():
        try:
            pin = Assignment.from_card("preview", card)
        except ValueError:
            continue
        name = f"{card.document['label']} / {pin.material} r{pin.revision} / {pin.density:g} kg/m³"
        options[name] = card
    return options, errors


def properties(assembly):
    """Grams, mm, g mm². A mass override scales a uniform body at its CAD centroid."""
    import numpy as np
    from .cad import backend
    cq = backend()
    pins = {pin.part: pin for pin in assembly.fixture.assignments}
    rows, missing = {}, []
    rotor = 0.
    for name, solid in zip(assembly.part_ids, assembly.shapes, strict=True):
        pin = pins.get(name)
        if pin is None:
            missing.append(name)
            continue
        volume = solid.Volume()
        grams = pin.grams or pin.density * volume / 1e6
        center = np.array(cq.Shape.centerOfMass(solid).toTuple())
        inertia = np.array(cq.Shape.matrixOfInertia(solid)) * (grams / volume)
        rows[name] = (grams, center, inertia)
        if name in ("Impeller", "Motor_shaft", "Spinner", "Spinner_screw"):
            rotor += inertia[2, 2] + grams * (center[0]**2 + center[1]**2)
    if missing:
        return rows, missing, None
    total = sum(m for m, _, _ in rows.values())
    center = sum(m*c for m, c, _ in rows.values()) / total
    tensor = np.zeros((3, 3))
    for mass, c, local in rows.values():
        delta = c-center
        tensor += local + mass * ((delta @ delta)*np.eye(3) - np.outer(delta, delta))
    return rows, [], (total, center, tensor, rotor)
