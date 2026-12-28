"""Read only the EDF and library from a saved SKYFALL suite v1 project."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from uuid import UUID
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from . import FitEnvelope, _MAX_PROJECT_BYTES, _unique_keys
from .hardware import Library, LIBRARY_LIMIT
from .workspace import Workspace

_MIB = 1 << 20
_PACKET = "suite.native.willow"


def _records(stream, wanted):
    # Never unpack an archive to disk. Verify other applications' byte streams
    # without retaining them or interpreting their payloads.
    with ZipFile(stream) as archive:
        members = archive.infolist()
        files = {i.filename: i for i in members}
        if len(members) != len(files) or len(files) > 129 or "manifest.json" not in files:
            raise ValueError("Expected a unique suite manifest and payload members.")
        for entry in members:
            if (entry.filename != entry.orig_filename or entry.compress_type != ZIP_STORED
                    or entry.flag_bits & 1 or entry.compress_size != entry.file_size
                    or entry.file_size > 512 * _MIB):
                raise ValueError("Unsupported suite archive member.")
        if files["manifest.json"].file_size > 65536:
            raise ValueError("Oversized suite manifest.")
        doc = json.loads(archive.read("manifest.json").decode("utf-8"), object_pairs_hook=_unique_keys)
        if (type(doc) is not dict or set(doc) != {"format", "version", "entries"}
                or doc["format"] != "skyfall-project" or type(doc["version"]) is not int or doc["version"] != 1
                or type(doc["entries"]) is not dict or len(doc["entries"]) > 128):
            raise ValueError("Unsupported suite project version.")
        selected, expected = {}, {"manifest.json"}
        for key, record in doc["entries"].items():
            if (not re.fullmatch("[a-z0-9][a-z0-9._-]{0,95}", key)
                    or type(record) is not dict or set(record) != {"size", "sha256"}
                    or type(record["size"]) is not int or type(record["sha256"]) is not str
                    or not re.fullmatch("[0-9a-f]{64}", record["sha256"])):
                raise ValueError("Invalid suite snapshot identity.")
            member = "payload/" + record["sha256"]
            if member not in files or files[member].file_size != record["size"]:
                raise ValueError("Missing or truncated suite snapshot.")
            expected.add(member)
            if key in wanted:
                if record["size"] > wanted[key]:
                    raise ValueError("Oversized WILLOW snapshot.")
                selected[key] = member
        if files.keys() != expected:
            raise ValueError("Unexpected suite archive member.")
        payloads = {}
        for name in expected - {"manifest.json"}:
            checksum = sha256()
            keep = BytesIO() if name in selected.values() else None
            with archive.open(name) as data:
                while block := data.read(_MIB):
                    checksum.update(block)
                    if keep is not None:
                        keep.write(block)
            if checksum.hexdigest() != name[8:]:
                raise ValueError("Suite snapshot checksum mismatch.")
            if keep is not None:
                payloads[name] = keep.getvalue()
        return {key: payloads[name] for key, name in selected.items()}


def import_suite(path):
    path = Path(path)
    if (path.suffix.lower() != ".skyfall" or path.is_symlink() or not path.is_file()
            or path.stat().st_size > (128 << 30) + _MIB):
        raise ValueError("Choose a local SKYFALL suite project.")
    try:
        with path.open("rb") as source:
            outer = _records(source, {"suite.index": 65536, _PACKET: 512 * _MIB})
        if _PACKET not in outer or "suite.index" not in outer:
            raise ValueError("No saved WILLOW workspace in this suite project.")
        index = json.loads(outer["suite.index"], object_pairs_hook=_unique_keys)
        if (type(index) is not dict or set(index) != {"version", "id", "name"}
                or type(index["version"]) is not int or index["version"] != 1
                or type(index["id"]) is not str or type(index["name"]) is not str
                or not index["name"].strip() or len(index["name"]) > 512):
            raise ValueError("Invalid shared project index.")
        UUID(index["id"])
        records = _records(BytesIO(outer[_PACKET]), {"native": _MAX_PROJECT_BYTES, "hardware": LIBRARY_LIMIT})
        if "native" not in records:
            raise ValueError("The saved suite contains no native EDF.")
        design = FitEnvelope.from_bytes(records["native"])
        library = Library.read(records["hardware"]) if "hardware" in records else Library()
        return Workspace(design, library)
    except (BadZipFile, RecursionError, OverflowError, TypeError, KeyError, NotImplementedError) as exc:
        raise ValueError("Invalid SKYFALL project data.") from exc
