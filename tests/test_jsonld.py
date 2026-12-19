"""Tests for the bundled JSON-LD contexts and offline crate parsing (no network)."""

import hashlib

import pytest
from rdflib import Literal, Namespace, URIRef
from rdflib.namespace import RDF, XSD

from mava_exchange.jsonld import (
    BUNDLED_CONTEXTS,
    RO_CRATE_CONTEXT,
    crate_graph,
    load_context,
)
from mava_exchange.namespaces import MAVA_NS

# sha256 of https://w3id.org/ro/crate/1.3/context as published (RO-Crate 1.3.0).
RO_CRATE_CONTEXT_SHA256 = "5a3df1a43185501db4d45cdde5a478c57eeb1d673eedfe400488fc4c4b21dd91"

SCHEMA = Namespace("http://schema.org/")
MAVA = Namespace(MAVA_NS)
# Any hierarchical base works here; the default base is decided with the package id.
BASE = "https://example.org/package/6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41/"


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


def test_crate_graph_resolves_relative_ids_against_base(no_network):
    """Relative @ids of the crate become IRIs under the given base."""
    metadata = {
        "@context": RO_CRATE_CONTEXT,
        "@graph": [
            {"@id": "./", "@type": "Dataset", "about": {"@id": "#v1"}},
            {"@id": "#v1", "@type": "VideoObject"},
            {"@id": "v1/shots.parquet", "@type": "File", "about": {"@id": "#v1"}},
        ],
    }
    g = crate_graph(metadata, BASE)
    assert (URIRef(BASE), SCHEMA.about, URIRef(BASE + "#v1")) in g
    assert (URIRef(BASE + "#v1"), RDF.type, SCHEMA.VideoObject) in g
    assert (URIRef(BASE + "v1/shots.parquet"), SCHEMA.about, URIRef(BASE + "#v1")) in g


def test_crate_graph_uses_inline_terms_after_the_bundled_context(no_network):
    """A context list [RO-Crate URL, {own terms}] works: own terms map to their IRIs."""
    metadata = {
        "@context": [
            RO_CRATE_CONTEXT,
            {"frameRate": {"@id": MAVA_NS + "frameRate", "@type": str(XSD.double)}},
        ],
        "@graph": [{"@id": "#v1", "@type": "VideoObject", "frameRate": 25.0}],
    }
    g = crate_graph(metadata, BASE)
    assert (URIRef(BASE + "#v1"), MAVA.frameRate, Literal(25.0, datatype=XSD.double)) in g


def test_crate_graph_refuses_unbundled_context_without_going_online(no_network):
    """A context URL that is not bundled raises before any download is tried."""
    metadata = {"@context": "https://example.org/context", "@graph": []}
    with pytest.raises(ValueError, match="never fetched"):
        crate_graph(metadata, BASE)


def test_crate_graph_refuses_context_inside_a_term_definition(no_network):
    """A context scoped to a term raises, even an inline one: contexts only at the top."""
    metadata = {
        "@context": [
            RO_CRATE_CONTEXT,
            {"thing": {"@id": "https://example.org/thing",
                       "@context": {"label": "http://schema.org/name"}}},
        ],
        "@graph": [],
    }
    with pytest.raises(ValueError, match="only allowed once, at the top"):
        crate_graph(metadata, BASE)


def test_crate_graph_refuses_import_in_context(no_network):
    """@import in the inline context raises: it would fetch a context."""
    metadata = {
        "@context": [RO_CRATE_CONTEXT, {"@import": "https://example.org/context"}],
        "@graph": [],
    }
    with pytest.raises(ValueError, match="@import"):
        crate_graph(metadata, BASE)


def test_crate_graph_refuses_context_inside_an_entity(no_network):
    """An @context inside an entity raises: contexts only at the top."""
    metadata = {
        "@context": RO_CRATE_CONTEXT,
        "@graph": [{"@id": "#v1", "@context": "https://example.org/context"}],
    }
    with pytest.raises(ValueError, match="only allowed once, at the top"):
        crate_graph(metadata, BASE)
