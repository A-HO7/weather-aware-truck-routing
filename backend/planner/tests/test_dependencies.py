"""The two dependency lists must stay identical.

Vercel installs from pyproject.toml; local development may use requirements.txt.
"""

import tomllib
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def test_pyproject_and_requirements_pin_the_same_packages():
    pyproject = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = [
        line.strip()
        for line in (BACKEND / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    assert sorted(pyproject["project"]["dependencies"]) == sorted(requirements)
    assert all("==" in pin for pin in requirements)  # exact versions only
