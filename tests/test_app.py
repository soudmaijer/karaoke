import shutil
import subprocess
from pathlib import Path

import pytest

FOLDER = Path(__file__).parents[1]


@pytest.mark.skipif(not shutil.which("swiftc"), reason="needs the Xcode Command Line Tools")
def test_the_app_recognises_a_newer_version(tmp_path):
    program = tmp_path / "test"
    subprocess.run(["swiftc", FOLDER / "native/app/Version.swift", FOLDER / "tests/version_test.swift", "-o", program], check=True)
    subprocess.run([program], check=True)
