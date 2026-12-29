"""Where things are. Karaoke.app sets these, because nothing may change inside an app. From a terminal it is all in this folder."""

import os
from pathlib import Path

CODE = Path(__file__).parent.parent
DATA = Path(os.environ.get("KARAOKE_DATA", CODE))  # what was learned
CAPTURE = Path(os.environ.get("KARAOKE_CAPTURE", CODE / "build" / "capture"))  # run.sh makes the last one
REFINER = CODE / "refiner"


def refiner_environment() -> dict:
    """The refiner has packages of its own, so it must not use the place of ours."""
    return {**os.environ, "UV_PROJECT_ENVIRONMENT": str(DATA / "refiner-packages" if "KARAOKE_DATA" in os.environ else REFINER / ".venv")}
