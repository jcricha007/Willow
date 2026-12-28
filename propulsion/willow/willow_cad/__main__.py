"""Inspect, edit or export a non-flight WILLOW fit fixture."""

import argparse
from pathlib import Path
import sys

from . import FitEnvelope, _MAX_PROJECT_BYTES, sample, synthetic


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    preset = commands.add_parser("sample", help="Write the default Powerfun project JSON to stdout")
    preset.add_argument("--synthetic", action="store_true", help="Use the original v1 test fixture")
    inspect = commands.add_parser("inspect", help="Print the exact revision of a project")
    inspect.add_argument("file", type=Path)
    desktop = commands.add_parser("edit", help="Open the standalone WILLOW CAD editor")
    desktop.add_argument("file", type=Path, nargs="?")
    export = commands.add_parser("export", help="Export a saved fixture as STEP without replacing files")
    export.add_argument("file", type=Path)
    export.add_argument("destination", type=Path)
    export.add_argument("--part", help="Export one named solid, e.g. Impeller. Default is the entire assembly.")
    native = commands.add_parser("solidworks", help="Create an editable assembly in a running SolidWorks session")
    native.add_argument("destination", type=Path, help="Existing parent for a new, unique export folder")
    source = native.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path, help="Saved parametric WILLOW project")
    source.add_argument("--sample", action="store_true", help="Use the default Powerfun design")
    args = parser.parse_args(argv)
    if args.command == "sample":
        sys.stdout.buffer.write((synthetic() if args.synthetic else sample()).to_bytes())
        return 0
    try:
        if args.command == "edit":
            from .cad import backend
            backend()
            from .desktop import run
            run(args.file)
            return 0
        if args.command == "solidworks" and args.sample:
            fixture = sample()
        else:
            if not args.file.is_file():
                raise ValueError("Choose a regular WILLOW project file")
            with args.file.open("rb") as source:
                fixture = FitEnvelope.from_bytes(source.read(_MAX_PROJECT_BYTES + 1))
        if args.command == "solidworks":
            from .cad import build
            from .solidworks import export_native
            target = export_native(build(fixture), args.destination, lambda s: print(s, flush=True))
            print(target)
            return 0
        if args.command == "export":
            from .cad import build
            build(fixture).export_step(args.destination, part=args.part)
            return 0
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        print(f"WILLOW: {exc}", file=sys.stderr)
        return 2
    print(fixture.revision)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
