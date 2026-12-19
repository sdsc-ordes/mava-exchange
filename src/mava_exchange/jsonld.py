"""
JSON-LD contexts the library needs, served from files inside the package.

A JSON-LD document names its context by URL. The library never fetches such
URLs: it uses a copy bundled in ``contexts/`` instead, so it works offline.
"""

import json
from pathlib import Path
from typing import Any

from rdflib import Graph

RO_CRATE_CONTEXT = "https://w3id.org/ro/crate/1.3/context"

_CONTEXTS_DIR = Path(__file__).resolve().parent / "contexts"

#: Context URL -> bundled copy of the document behind it.
BUNDLED_CONTEXTS = {
    # Official RO-Crate 1.3 context, unchanged (CC0).
    RO_CRATE_CONTEXT: _CONTEXTS_DIR / "ro-crate-1.3-context.jsonld",
}


def load_context(url: str) -> dict:
    """
    Return the ``@context`` of the bundled document for ``url``.

    Raises
    ------
    KeyError
        If no copy is bundled for ``url``. The library does not go online.
    """
    if url not in BUNDLED_CONTEXTS:
        raise KeyError(f"No bundled copy of context {url!r}; contexts are never fetched")
    document = json.loads(BUNDLED_CONTEXTS[url].read_text(encoding="utf-8"))
    return document["@context"]


def crate_graph(metadata: dict, base: str) -> Graph:
    """
    Parse RO-Crate metadata (JSON-LD) into an RDF graph, offline.

    Relative ``@id`` values such as ``./``, ``#v1`` or ``v1/shots.parquet``
    are resolved against ``base``.

    The context is accepted only at the top, as RO-Crate requires: bundled
    context URLs and flat dicts of term definitions. This also keeps the
    parser offline, since any other context URL would be downloaded.

    Raises
    ------
    ValueError
        If the top-level ``@context`` names a URL that is not bundled, or if
        ``@context`` or ``@import`` appears anywhere else.
    """
    _reject_nested_contexts({k: v for k, v in metadata.items() if k != "@context"})
    document = {**metadata, "@context": _inline_contexts(metadata.get("@context", []))}
    return Graph().parse(data=json.dumps(document), format="json-ld", base=base)


def _inline_contexts(context: Any) -> list:
    """Replace each bundled context URL by its content; refuse other URLs."""
    inlined = []
    for item in context if isinstance(context, list) else [context]:
        if isinstance(item, str):
            if item not in BUNDLED_CONTEXTS:
                raise ValueError(
                    f"Unsupported @context {item!r}: only bundled contexts are used, "
                    "they are never fetched"
                )
            inlined.append(load_context(item))
        else:
            _reject_nested_contexts(item)
            inlined.append(item)
    return inlined


def _reject_nested_contexts(value: Any) -> None:
    """Refuse ``@context`` and ``@import`` anywhere inside ``value``."""
    if isinstance(value, dict):
        if "@import" in value:
            raise ValueError("@import is not supported: it would fetch a context")
        if "@context" in value:
            raise ValueError(
                "@context is only allowed once, at the top of the metadata "
                "(as RO-Crate requires)"
            )
        for item in value.values():
            _reject_nested_contexts(item)
    elif isinstance(value, list):
        for item in value:
            _reject_nested_contexts(item)
