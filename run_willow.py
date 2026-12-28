"""Run a source checkout from any working directory."""
from pathlib import Path
import sys


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent / "propulsion" / "willow"))
    from willow_cad.__main__ import main as cli
    return cli(sys.argv[1:] or ["edit"])


if __name__ == "__main__":
    raise SystemExit(main())
