"""Tests for the bundled JSON-LD contexts (offline, no network)."""

import hashlib

import pytest

from mava_exchange.jsonld import BUNDLED_CONTEXTS, RO_CRATE_CONTEXT, load_context

# sha256 of https://w3id.org/ro/crate/1.2/context as published (RO-Crate 1.2.0).
RO_CRATE_CONTEXT_SHA256 = "27a661f6082735563d9f83145a63876cbe0c0b78624332d3ca05053253eb0d41"


def test_bundled_ro_crate_context_is_the_official_file():
    """The bundled copy is byte-identical to the published context (not reformatted)."""
    data = BUNDLED_CONTEXTS[RO_CRATE_CONTEXT].read_bytes()
    assert hashlib.sha256(data).hexdigest() == RO_CRATE_CONTEXT_SHA256


def test_load_context_returns_the_term_definitions():
    """load_context gives the @context object, with RO-Crate terms in it."""
    context = load_context(RO_CRATE_CONTEXT)
    assert context["VideoObject"] == "http://schema.org/VideoObject"


def test_load_context_refuses_unknown_urls():
    """An unknown context URL raises instead of being fetched."""
    with pytest.raises(KeyError, match="never fetched"):
        load_context("https://example.org/context")
