"""
JSON-LD contexts the library needs, served from files inside the package.

A JSON-LD document names its context by URL. The library never fetches such
URLs: it uses a copy bundled in ``contexts/`` instead, so it works offline.
"""

import json
from pathlib import Path

RO_CRATE_CONTEXT = "https://w3id.org/ro/crate/1.2/context"

_CONTEXTS_DIR = Path(__file__).resolve().parent / "contexts"

#: Context URL -> bundled copy of the document behind it.
BUNDLED_CONTEXTS = {
    # Official RO-Crate 1.2 context, unchanged (CC0).
    RO_CRATE_CONTEXT: _CONTEXTS_DIR / "ro-crate-1.2-context.jsonld",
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
