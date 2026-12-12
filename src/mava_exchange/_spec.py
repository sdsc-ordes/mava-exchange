"""Load the canonical spec files (JSON-LD context, SHACL shapes).

The files live in the repository's ``spec/`` folder and are copied into the
wheel as ``mava_exchange/spec/`` (see ``force-include`` in pyproject.toml).
An editable install has no copy, so fall back to the repository folder.
Nothing is ever fetched over the network.
"""
from __future__ import annotations

import json
from functools import cache
from importlib.resources import files
from pathlib import Path

CONTEXT_FILE = "mava.context.jsonld"
SHAPES_FILE = "mava.shacl.ttl"


def _read(name: str) -> str:
    packaged = files("mava_exchange") / "spec" / name
    if packaged.is_file():
        return packaged.read_text(encoding="utf-8")
    repo = Path(__file__).resolve().parents[2] / "spec" / name
    return repo.read_text(encoding="utf-8")


@cache
def _context_text() -> str:
    return _read(CONTEXT_FILE)


def load_context() -> dict:
    """The canonical ``@context`` value (a fresh copy on every call)."""
    return json.loads(_context_text())["@context"]


@cache
def load_shapes_text() -> str:
    """The SHACL shapes graph as Turtle text."""
    return _read(SHAPES_FILE)
