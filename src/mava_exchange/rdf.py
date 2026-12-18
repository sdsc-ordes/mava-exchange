"""
Export a package's metadata as RDF: the graph of its ro-crate-metadata.json.

ro-crate-metadata.json is JSON-LD, so its RDF is defined by the crate itself:
Turtle is that graph written out, JSON-LD is the file as it is.
"""
from __future__ import annotations

import json

from .jsonld import crate_graph

#: Base IRI the crate's relative @ids (``./``, ``#video``,
#: ``video/track.parquet``) are resolved against in the Turtle export: a
#: placeholder, not a published IRI. Every IRI is written in full.
RDF_BASE = "https://example.org/package/"

#: Prefixes for readable Turtle (rdflib would otherwise name schema.org "schema1").
_PREFIXES = {
    "schema": "http://schema.org/",
    "mava": "https://w3id.org/mava/ontology#",
    "ma": "http://www.w3.org/ns/ma-ont#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
}


def export_rdf(metadata: dict, format: str = "turtle", base_uri: str = RDF_BASE) -> str:
    """
    Export a package's ro-crate-metadata.json as RDF.

    Exports package metadata only, not row data.

    Parameters
    ----------
    metadata : dict
        Parsed ro-crate-metadata.json (``MediaPackageReader.metadata``).
    format : str
        "turtle" (the crate's graph, its ids resolved against ``base_uri``) or
        "json-ld" (the crate itself, which is JSON-LD).
    base_uri : str
        Base IRI the crate's relative ids are resolved against.

    Returns
    -------
    str
        RDF serialization, ending with a newline
    """
    if format == "json-ld":
        return json.dumps(metadata, indent=2) + "\n"
    if format == "turtle":
        graph = crate_graph(metadata, base_uri)
        for prefix, namespace in _PREFIXES.items():
            graph.bind(prefix, namespace, override=True, replace=True)
        return graph.serialize(format="turtle").rstrip() + "\n"
    raise ValueError(f"Unknown format '{format}'. Use 'turtle' or 'json-ld'.")
