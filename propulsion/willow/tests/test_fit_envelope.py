from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import sys
import unittest

from willow_cad import FitEnvelope, POWERFUN_V2, drawing, sample, synthetic


class TestFitEnvelope(unittest.TestCase):
    def test_default_reference(self):
        preset = sample()
        record = json.loads(preset.to_bytes())
        self.assertEqual(record["schema_version"], 4)
        self.assertEqual(record["geometry_revision"], "PF-EDF-AM02-parametric-1")
        self.assertEqual(record["reference"], {
            "asin": "B07MVV5L5N", "brand": "Powerfun", "model": "PF-EDF-AM02",
            "rotor_diameter_um": 90_200, "blades": 12, "motor_kv": 1450, "cells": 6,
        })
        self.assertEqual(preset.shroud_outer_diameter_um, 98_000)
        self.assertEqual(preset.shroud_length_um, 81_100)
        self.assertEqual(preset.motor_envelope_diameter_um, 35_200)

    def test_rejects_damaged_references(self):
        doc = json.loads(sample().to_bytes())
        for changed in ({"asin": "unknown"}, {"blades": 12.0}, {"cells": 8}, {"extra": 1}):
            bad = dict(doc, reference={**doc["reference"], **changed})
            with self.assertRaises(ValueError):
                FitEnvelope.from_bytes(json.dumps(bad).encode())
        for bad in (dict(doc, schema_version=1), dict(doc, schema_version=2), dict(doc, reference=None),
                    dict(doc, geometry_revision="unknown"),
                    {k: v for k, v in doc.items() if k != "geometry_revision"},
                    {k: v for k, v in doc.items() if k != "reference"}):
            with self.assertRaises(ValueError):
                FitEnvelope.from_bytes(json.dumps(bad).encode())

    def test_original_project_stays_byte_identical(self):
        original = synthetic()
        self.assertEqual(original.revision,
                         "sha256:d2116b1a72de71f650534b94ee2cb7742403ae53cf8bb1939c6d18a4cf902d3d")
        self.assertEqual(FitEnvelope.from_bytes(original.to_bytes()).to_bytes(), original.to_bytes())
        result = subprocess.run([sys.executable, "-m", "willow_cad", "sample", "--synthetic"],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True, check=True)
        self.assertEqual(result.stdout, original.to_bytes())

    def test_existing_powerfun_project_keeps_its_saved_revision(self):
        old = replace(drawing(), reference=POWERFUN_V2, geometry_revision=None,
                      shroud_length_um=81_000, motor_envelope_diameter_um=35_000)
        self.assertEqual(json.loads(old.to_bytes())["schema_version"], 2)
        self.assertEqual(old.revision,
                         "sha256:69799856aef2ab0f8fdd5f633912ab5fb5baa315586c29bc6533653df6cff896")
        self.assertEqual(FitEnvelope.from_bytes(old.to_bytes()).to_bytes(), old.to_bytes())

    def test_exact_reopen_even_after_edit(self):
        a = sample()
        b = replace(a, shroud_length_um=83_125)
        for fixture in (a, b):
            self.assertEqual(FitEnvelope.from_bytes(fixture.to_bytes()), fixture)
        self.assertNotEqual(a.revision, b.revision)
        self.assertEqual(a.shroud_length_um, 81_100)

    def test_representation_only_changes_preserve_revision(self):
        a = replace(sample(), label="Banc d’essai")
        spaced = json.dumps(json.loads(a.to_bytes()), indent=4, ensure_ascii=False)
        self.assertEqual(FitEnvelope.from_bytes(spaced.encode("utf-8-sig")).revision, a.revision)

    def test_refuses_invalid_fields(self):
        for changes in (
            {"shroud_length_um": True}, {"shroud_length_um": 1.0},
            {"shroud_length_um": -1}, {"shroud_length_um": 10_000_001},
            {"motor_envelope_diameter_um": 98_000}, {"label": "x\n"}, {"label": ""},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(sample(), **changes)

    def test_refuses_bad_project_inputs(self):
        canonical = synthetic().to_bytes()
        for payload in (
            b"\xff", b"[0]", b"{", b" " * 8193,
            canonical.replace(b'"schema_version":1', b'"schema_version":true'),
            canonical.replace(b'"schema_version":1', b'"schema_version":2'),
            canonical.replace(b'"schema_version":1', b'"schema_version":1,"schema_version":1'),
            canonical.replace(b'"schema_version":1', b'"schema_version":1,"units":"in"'),
        ):
            with self.subTest(payload=payload[:60]), self.assertRaises(ValueError):
                FitEnvelope.from_bytes(payload)

    def test_cli_reopens_copy_without_writing(self):
        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "Fit test é.json"
            made = subprocess.run([sys.executable, "-m", "willow_cad", "sample"],
                                  cwd=root, capture_output=True, check=True)
            path.write_bytes(made.stdout)
            result = subprocess.run([sys.executable, "-m", "willow_cad", "inspect", str(path)],
                                    cwd=root, capture_output=True, check=True)
            self.assertEqual(result.stdout.decode().strip(), sample().revision)
            self.assertEqual(path.read_bytes(), made.stdout)
            self.assertEqual(list(path.parent.iterdir()), [path])
            failed = subprocess.run([sys.executable, "-m", "willow_cad", "inspect",
                                     str(path.parent)], cwd=root, capture_output=True)
            self.assertEqual(failed.returncode, 2)
            self.assertFalse(failed.stdout)
