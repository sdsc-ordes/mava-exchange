"""Export .mediapkg manifest as RDF (Turtle or JSON-LD)."""
from __future__ import annotations

import json
from urllib.parse import quote

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, RDF, XSD

from .namespaces import MAVA_NS


def _value_key(x: object) -> str:
    """Stable sort key for a JSON-LD property value."""
    if isinstance(x, dict):
        return x.get("@id") or x.get("@value") or json.dumps(x, sort_keys=True)
    return str(x)


def _sort_node(node: dict) -> dict:
    """Sort a node's list-valued properties in place, recursing into objects."""
    for k, v in node.items():
        if isinstance(v, list):
            node[k] = sorted(
                (_sort_node(x) if isinstance(x, dict) else x for x in v),
                key=_value_key,
            )
    return node


def _canonical_jsonld(data: str) -> str:
    """Deterministically order rdflib's JSON-LD so regeneration is byte-stable.

    rdflib emits nodes (and their value lists) in an unstable order; sort the
    node list by @id, sort every value list, and sort keys on dump.
    """
    obj = json.loads(data)
    if isinstance(obj, list):
        obj = sorted((_sort_node(n) for n in obj), key=lambda n: n.get("@id", ""))
    elif isinstance(obj, dict) and isinstance(obj.get("@graph"), list):
        obj["@graph"] = sorted(
            (_sort_node(n) for n in obj["@graph"]), key=lambda n: n.get("@id", "")
        )
    elif isinstance(obj, dict):
        _sort_node(obj)
    return json.dumps(obj, indent=2, sort_keys=True) + "\n"


def _add_dimensions(g, series_uri, track_name, track_def, MAVA, EX) -> None:  # noqa: PLR0913
    """Emit mava:Dimension nodes for an Observation- or RegionSeries."""
    for dim_name, dim_meta in track_def.get("dimensions", {}).items():
        dim_uri = EX[f"dim_{track_name}_{dim_name}"]
        g.add((series_uri, MAVA.hasDimension, dim_uri))
        g.add((dim_uri, RDF.type, MAVA.Dimension))
        g.add((dim_uri, MAVA.dimensionName, Literal(dim_name)))
        if "description" in dim_meta:
            g.add((dim_uri, MAVA.dimensionDescription, Literal(dim_meta["description"])))
        if "range" in dim_meta:
            g.add((dim_uri, MAVA.valueRange, Literal(dim_meta["range"])))


def _add_relations(g, series_uri, track_def, MAVA, EX) -> None:
    """Emit hierarchy/provenance edges: hasParent, derivedFrom, derivationMethod."""
    if track_def.get("parent") is not None:
        g.add((series_uri, MAVA.hasParent, EX[f"series_{track_def['parent']}"]))
    for src in track_def.get("derived_from") or []:
        g.add((series_uri, MAVA.derivedFrom, EX[f"series_{src}"]))
    if track_def.get("method") is not None:
        g.add((series_uri, MAVA.derivationMethod, Literal(track_def["method"])))

def _add_scalar_series(g, track_name, track_def, MAVA, EX) -> None:
    """Emit an Observation- or RegionSeries for each video track."""
    series_uri = EX[f"series_{track_name}"]
    if "sampling_interval_seconds" in track_def:
                g.add((series_uri, MAVA.samplingInterval,
                       Literal(track_def["sampling_interval_seconds"], datatype=XSD.decimal)))

    _add_dimensions(g, series_uri, track_name, track_def, MAVA, EX)

def _add_tracks(g, manifest, MAVA, EX) -> None:
    """Emit instances of tracks."""
    for track_name, track_def in manifest["tracks"].items():
        series_uri = EX[f"series_{track_name}"]
        track_type = track_def.get("type")

        if track_type == "mava:ObservationSeries":
            g.add((series_uri, RDF.type, MAVA.ObservationSeries))

            _add_scalar_series(g, track_name, track_def, MAVA, EX)

        elif track_type == "mava:RegionSeries":
            g.add((series_uri, RDF.type, MAVA.RegionSeries))

            _add_scalar_series(g, track_name, track_def, MAVA, EX)

        elif track_type == "mava:AnnotationSeries":
            g.add((series_uri, RDF.type, MAVA.AnnotationSeries))

        elif track_type == "mava:AnnotationListSeries":
            g.add((series_uri, RDF.type, MAVA.AnnotationListSeries))

        if "description" in track_def:
            g.add((series_uri, MAVA.seriesDescription,
                   Literal(track_def["description"])))

        if "tool_data_model" in track_def:
            for tool_name, metadata in track_def["tool_data_model"].items():
                tdm_uri = URIRef(f"{series_uri}/tool-data-model/{quote(tool_name, safe='')}")
                g.add((series_uri, MAVA.hasToolDataModel, tdm_uri))
                g.add((tdm_uri, RDF.type, MAVA.ToolDataModel))
                g.add((tdm_uri, MAVA.toolName, Literal(tool_name)))
                # sort_keys and fixed separators keep the literal byte-stable.
                g.add((tdm_uri, MAVA.toolDataModelMetadata,
                    Literal(json.dumps(metadata, sort_keys=True,
                                        separators=(",", ":"), allow_nan=False),
                            datatype=RDF.JSON)))

        _add_relations(g, series_uri, track_def, MAVA, EX)


def _add_videos(g, manifest, pkg_uri, MAVA, EX) -> None:
    """Emit video instances and all their analyses."""
    for video in manifest["videos"]:
        video_uri = EX[f"video_{video['id']}"]
        g.add((pkg_uri, MAVA.hasVideo, video_uri))
        g.add((video_uri, RDF.type, MAVA.Video))

        if "src" in video:
            # Absolute URI -> use as-is; a bare filename -> resolve against the
            # stable example base. Passing a relative ref to URIRef would let the
            # serializer resolve it against the cwd, leaking a local file:// path.
            src = video["src"]
            src_uri = URIRef(src) if "://" in src else EX[src]
            g.add((video_uri, DCTERMS.source, src_uri))

        for track_name in video.get("files", {}):
            series_uri = EX[f"series_{track_name}"]
            g.add((video_uri, MAVA.hasAnalysis, series_uri))


def _initialize_graph(manifest, pkg_uri, MAVA, EX) -> Graph:
    """Initialize mava graph and add description based on manifest."""
    g = Graph()
    g.bind("mava", MAVA)
    g.bind("dcterms", DCTERMS)
    g.bind("xsd", XSD)
    g.bind("ex", EX)
    g.add((pkg_uri, RDF.type, MAVA.MediaPackage))
    description = manifest.get("description", "")
    if description:
        g.add((pkg_uri, DCTERMS.description, Literal(description)))
    if "created" in manifest:
        g.add((pkg_uri, DCTERMS.created,
               Literal(manifest["created"], datatype=XSD.dateTime)))
    return g

def _serialize_graph(g, format) -> str:
    """Serialize graph based on given formats."""
    if format == "turtle":
        # Collapse rdflib's trailing blank lines to a single newline so the
        # output matches the pre-commit end-of-file hook (no regenerate churn).
        return g.serialize(format="turtle").rstrip() + "\n"
    elif format == "json-ld":
        return _canonical_jsonld(g.serialize(format="json-ld"))
    else:
        raise ValueError(f"Unknown format '{format}'. Use 'turtle' or 'json-ld'.")

def export_manifest_as_rdf(
    manifest: dict,
    format: str = "turtle",
    base_uri: str = "http://example.org/data/",
) -> str:
    """
    Export a manifest dict as RDF.

    Exports package structure only, not row data.

    Parameters
    ----------
    manifest : dict
        Parsed manifest.json dictionary from a .mediapkg archive.
    format : str
        "turtle" or "json-ld"
    base_uri : str
        Base URI for generated identifiers

    Returns
    -------
    str
        RDF serialization
    """
    MAVA = Namespace(manifest.get("ontology", MAVA_NS))
    EX = Namespace(base_uri)

    pkg_uri = EX["package"]

    g = _initialize_graph(manifest, pkg_uri, MAVA, EX)

    _add_videos(g, manifest, pkg_uri, MAVA, EX)

    _add_tracks(g, manifest, MAVA, EX)

    return _serialize_graph(g, format)
