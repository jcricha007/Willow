from hashlib import sha256
from io import BytesIO
import json
from uuid import uuid4
from zipfile import ZipFile

import pytest

from willow_cad import sample
from willow_cad.__main__ import main
from willow_cad.hardware import Library
from willow_cad.legacy import import_suite
from willow_cad.workspace import Workspace


def package(inputs, *, bad=None, extra=False):
    stream = BytesIO()
    entries = {}
    with ZipFile(stream, "w") as archive:
        for key, data in inputs.items():
            value = sha256(data).hexdigest() if key != bad else "0"*64
            entries[key] = {"size": len(data), "sha256": value}
            archive.writestr("payload/"+value, data)
        archive.writestr("manifest.json", json.dumps(dict(format="skyfall-project", version=1, entries=entries)))
        if extra:
            archive.writestr("../other", b"unlisted")
    return stream.getvalue()


def test_legacy_copy(tmp_path):
    suite, output = tmp_path/"Design.skyfall", tmp_path/"Design.willow"
    index = json.dumps(dict(version=1, id=str(uuid4()), name="Fan")).encode()
    library = Library().add("M", dict(kind="motor", kv=1400, limit_a=40))
    records = {"native": sample().to_bytes(), "hardware": library.payload}
    entries = {"suite.index": index, "suite.native.willow": package(records),
               "suite.native.helix": b"opaque unrelated document"}
    raw = package(entries)
    suite.write_bytes(raw)
    assert main(["import-skyfall", str(suite), str(output)]) == 0
    assert suite.read_bytes() == raw
    result = Workspace.read(output)
    assert result.design == sample() and result.library.payload == library.payload
    assert main(["import-skyfall", str(suite), str(output)]) == 2
    for invalid in [package(entries, bad="suite.native.helix"), package(entries, extra=True),
                    package({"suite.index": index}), raw[:-6],
                    package({**entries, "suite.native.willow": package(records, bad="hardware")})]:
        suite.write_bytes(invalid)
        with pytest.raises(ValueError):
            import_suite(suite)
