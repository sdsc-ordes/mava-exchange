"""Guard against version numbers drifting apart across the repository."""

import re
import tomllib
from pathlib import Path

import mava_exchange
from mava_exchange.validate import KNOWN_VERSIONS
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


def test_changelog_has_section_for_pyproject_version():
    text = (ROOT / "CHANGELOG.md").read_text()
    version = _pyproject_version()
    heading = rf"^## \[{re.escape(version)}\] - \d{{4}}-\d{{2}}-\d{{2}}$"
    assert re.search(heading, text, re.MULTILINE), (
        f"CHANGELOG.md has no `## [{version}] - YYYY-MM-DD` section"
    )


def test_written_format_version_is_accepted_by_validator():
    assert FORMAT_VERSION in KNOWN_VERSIONS
