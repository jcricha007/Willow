"""Publish completed files staged on the destination filesystem."""

import os
from pathlib import Path


def publish(staged: Path, target: Path, *, overwrite: bool) -> None:
    if overwrite:
        os.replace(staged, target)
    elif os.name == "nt":
        # Windows rename refuses an existing target, even after a preflight race.
        os.rename(staged, target)
    else:
        # POSIX rename can replace a file. Link exclusively, then let staging clean up.
        os.link(staged, target)
