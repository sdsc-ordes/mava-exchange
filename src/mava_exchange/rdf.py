"""Export a .mediapkg manifest as RDF (Turtle or JSON-LD).

The manifest already is JSON-LD with an inline context, so the export is
plain JSON-LD parsing; nothing is mapped by hand and nothing is fetched.
"""
from __future__ import annotations

import json

from rdflib import Graph, Namespace
from rdflib.namespace import CSVW, DCTERMS, XSD

from .writer import MAVA

EBUCORE = Namespace("http://www.ebu.ch/metadata/ontologies/ebucore/ebucore#")


def manifest_graph(manifest: dict) -> Graph:
    """Parse a manifest dict into an rdflib Graph.

    Only an inline ``@context`` object is accepted: a string (remote) context
    would make the JSON-LD parser fetch it over the network.
    """
    if not isinstance(manifest.get("@context"), dict):
        raise TypeError("manifest '@context' must be an inline object")
    body = {k: v for k, v in manifest.items() if k != "@context"}
    if '"@context"' in json.dumps(body):
        # A nested (possibly remote) context would also be fetched.
        raise ValueError("'@context' is only allowed at the top of the manifest")
    g = Graph()
    g.parse(data=json.dumps(manifest), format="json-ld")
    g.bind("mava", Namespace(MAVA))
    g.bind("dcterms", DCTERMS)
    g.bind("ebucore", EBUCORE)
    g.bind("csvw", CSVW)
    g.bind("xsd", XSD)
    return g


def export_manifest_as_rdf(manifest: dict, format: str = "turtle") -> str:
    """
    Export a manifest dict as RDF (package structure only, not row data).

    ``"json-ld"`` returns the manifest itself; ``"turtle"`` parses it and
    serializes the graph.
    """
    if format == "json-ld":
        return json.dumps(manifest, indent=2) + "\n"
    if format == "turtle":
        return manifest_graph(manifest).serialize(format="turtle").rstrip() + "\n"
    raise ValueError(f"Unknown format '{format}'. Use 'turtle' or 'json-ld'.")
