"""
Tests for rdf.py — RDF export = plain JSON-LD parsing of ro-crate-metadata.json.
"""

import json
import socket

import pandas as pd
import pytest
import rdflib
from rdflib import RDF, Literal, Namespace, URIRef

from mava_exchange import (
    AnnotationSeries,
    DimensionSpec,
    MediaPackageReader,
    MediaPackageWriter,
    ObservationSeries,
)
from mava_exchange.rdf import export_manifest_as_rdf, metadata_graph

MAVA = Namespace("https://w3id.org/mava/ontology#")
SCHEMA = Namespace("http://schema.org/")
PID = "6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41"
BASE = f"https://w3id.org/mava/package/{PID}/"


def _metadata(pkg):
    with MediaPackageReader(pkg) as r:
        return r.metadata


@pytest.fixture
def relation_pkg(tmp_path):
    shots = AnnotationSeries(name="shots", description="Shot segmentation")
    joanne = ObservationSeries(
        name="joanne", description="Presence score", sampling_interval=0.5,
        dimensions=[DimensionSpec("score", "Presence", "[0,1]")],
        parent="shots", derived_from=["shots"], method="cluster_to_scalar",
        tool_data_model={"tibava": {"model": "SCALAR"}},
    )
    interval = pd.DataFrame(
        {"start_seconds": [0.0, 2.0], "end_seconds": [2.0, 4.0], "annotations": ["", ""]}
    )
    score = pd.DataFrame({"start_seconds": [0.0, 0.5], "score": [0.6, 0.4]})
    pkg = tmp_path / "rel.mediapkg"
    with MediaPackageWriter(pkg, description="Relations", package_id=PID, license="Test data") as w:
        w.add_video("v1", "https://example.org/v1.mp4", fps=25.0)
        w.add_track("v1", shots, interval)
        w.add_track("v1", joanne, score)
    return pkg


class TestRDFExport:

    def test_turtle_and_jsonld(self, single_video_pkg):
        md = _metadata(single_video_pkg)
        ttl = export_manifest_as_rdf(md, format="turtle")
        assert "@prefix mava:" in ttl
        jsonld = json.loads(export_manifest_as_rdf(md, format="json-ld"))
        assert any("@id" in n for n in jsonld)
        g = rdflib.Graph().parse(data=ttl, format="turtle")
        assert len(g) > 50

    def test_unknown_format_raises(self, single_video_pkg):
        with pytest.raises(ValueError, match="Unknown format"):
            export_manifest_as_rdf(_metadata(single_video_pkg), format="xml")

    def test_default_base_is_package_uuid(self, relation_pkg):
        g = metadata_graph(_metadata(relation_pkg))
        series = URIRef(BASE + "v1/joanne.parquet")
        assert (series, RDF.type, MAVA.ObservationSeries) in g
        assert (series, RDF.type, SCHEMA.MediaObject) in g
        assert (series, SCHEMA.about, URIRef(BASE + "#v1")) in g

    def test_custom_base_uri(self, relation_pkg):
        g = metadata_graph(_metadata(relation_pkg), base_uri="file:///crate/")
        assert (URIRef("file:///crate/#v1"), RDF.type, SCHEMA.VideoObject) in g

    def test_relations_tools_and_columns(self, relation_pkg):
        g = metadata_graph(_metadata(relation_pkg))
        child, parent = URIRef(BASE + "v1/joanne.parquet"), URIRef(BASE + "v1/shots.parquet")
        assert (child, MAVA.hasParent, parent) in g
        action = URIRef(BASE + "#create/v1/joanne")
        assert (action, SCHEMA.object, parent) in g
        assert (action, SCHEMA.result, child) in g
        assert (action, MAVA.derivationMethod, Literal("cluster_to_scalar")) in g
        tdm = g.value(child, MAVA.toolDataModelMetadata)
        assert json.loads(str(tdm)) == {"tibava": {"model": "SCALAR"}}
        assert not list(g.subjects(RDF.type, SCHEMA.SoftwareApplication))
        assert not list(g.subjects(RDF.type, SCHEMA.DefinedTerm))
        col = URIRef(BASE + "#v1/joanne/score")
        assert (col, RDF.type, MAVA.Dimension) in g
        assert (col, SCHEMA.propertyID, MAVA.numericValue) in g
        assert g.value(col, SCHEMA.maxValue).toPython() == 1.0
        assert (URIRef(BASE + "#v1"), MAVA.frameRate, Literal(25.0)) in g

    def test_no_network(self, relation_pkg, monkeypatch):
        def refuse(*args, **kwargs):
            raise AssertionError("network access attempted")
        monkeypatch.setattr(socket, "getaddrinfo", refuse)
        assert len(metadata_graph(_metadata(relation_pkg))) > 50
