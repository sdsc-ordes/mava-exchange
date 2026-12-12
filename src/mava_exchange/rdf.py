"""Export .mediapkg metadata as RDF: plain JSON-LD parsing of ro-crate-metadata.json.

Base IRI: the crate's @ids are relative, so the RDF IRIs depend on the base.
Default: ``https://w3id.org/mava/package/<package uuid>/`` — globally unique,
stable across copies, and resolved correctly by rdflib (``arcp://`` bases make
rdflib drop most triples). Override with ``base_uri``.
"""
from __future__ import annotations

import json
from typing import Any

from rdflib import Graph

from .reader import CrateIndex
from .validate import BUNDLED_DOCUMENTS

PACKAGE_BASE = "https://w3id.org/mava/package/"


def _inline_contexts(context: Any) -> Any:
    """Replace bundled remote context URLs by their content (no network)."""
    return [
        json.loads(BUNDLED_DOCUMENTS[item].read_text())["@context"]
        if isinstance(item, str) and item in BUNDLED_DOCUMENTS else item
        for item in (context if isinstance(context, list) else [context])
    ]


def metadata_graph(metadata: dict, base_uri: str | None = None) -> Graph:
    """Parse the crate metadata into an rdflib Graph."""
    if base_uri is None:
        base_uri = f"{PACKAGE_BASE}{CrateIndex(metadata).package_id}/"
    doc = {**metadata, "@context": _inline_contexts(metadata.get("@context", []))}
    g = Graph()
    g.parse(data=json.dumps(doc), format="json-ld", base=base_uri)
    g.bind("mava", "https://w3id.org/mava/ontology#")
    g.bind("schema", "http://schema.org/")
    g.bind("csvw", "http://www.w3.org/ns/csvw#")
    return g


def export_manifest_as_rdf(
    metadata: dict,
    format: str = "turtle",
    base_uri: str | None = None,
) -> str:
    """Export ro-crate-metadata.json as Turtle or (expanded) JSON-LD."""
    if format not in ("turtle", "json-ld"):
        raise ValueError(f"Unknown format '{format}'. Use 'turtle' or 'json-ld'.")
    g = metadata_graph(metadata, base_uri)
    return g.serialize(format=format).rstrip() + "\n"
