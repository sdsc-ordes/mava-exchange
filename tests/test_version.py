"""Guard against version numbers drifting apart across the repository."""

import re
import tomllib
from pathlib import Path

import mava_exchange
from mava_exchange.writer import FORMAT_VERSION

ROOT = Path(__file__).resolve().parents[1]


def _pyproject_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as f:
        return tomllib.load(f)["project"]["version"]


def test_package_version_matches_pyproject():
    assert mava_exchange.__version__ == _pyproject_version()


def test_citation_version_matches_pyproject():
    text = (ROOT / "CITATION.cff").read_text()
    match = re.search(r'^version:\s*"?([^"\s]+)"?\s*$', text, re.MULTILINE)
    assert match, "CITATION.cff has no top-level `version:` field"
    assert match.group(1) == _pyproject_version()


def test_written_format_version_is_accepted_by_validator():
    # The accepted versions live in the SHACL shapes (sh:in on formatVersion).
    shapes = (ROOT / "spec" / "mava.shacl.ttl").read_text()
    assert f'sh:in ( "{FORMAT_VERSION}" )' in shapes
