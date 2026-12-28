"""Isolated development entry point. No imports from the project directory."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE if (HERE / "willow_cad").is_dir() else HERE.parents[1] / "propulsion" / "willow"
sys.path.insert(0, str(ROOT))


def main(args):
    from willow_cad import sample
    from willow_cad.hardware import Library
    from willow_cad.workspace import Workspace
    if args == ["--probe"]:
        from willow_cad.cad import backend
        from willow_cad import desktop, software_viewport
        backend()
        if not callable(software_viewport.render) or not callable(desktop.run):
            return 1
        check = Workspace(sample(), Library())
        if Workspace.decode(check.encode()).design != check.design:
            return 1
        print("willow 0.1.0")
    elif args == ["--standalone"]:
        from willow_cad.desktop import run
        run()
    elif args == ["--workbench"]:
        os.environ.setdefault("WILLOW_RENDERER", "software")
        from willow_cad.hosted import run
        run()
    elif args == ["--helix"]:
        Workspace.read(Path("input.willow")).export_design(Path("edf.json"), helix=True)
    elif args == ["--validate"]:
        from willow_cad.workspace import LIMIT, digest
        raw = sys.stdin.buffer.read(LIMIT + 1)
        Workspace.decode(raw)
        print(digest(raw))
    else:
        return 2
    return 0


if __name__ == "__main__":
    # Never cache compiled render kernels in the signed installation.
    with TemporaryDirectory(prefix="willow-kernel-") as cache:
        os.environ["NUMBA_CACHE_DIR"] = cache
        raise SystemExit(main(sys.argv[1:]))
