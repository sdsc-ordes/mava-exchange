"""
Tests for rdf.py — standalone export_manifest_as_rdf function.
"""

import json

import pandas as pd
import pytest
import rdflib

from mava_exchange import (
    AnnotationSeries,
    DimensionSpec,
    MediaPackageReader,
    MediaPackageWriter,
    ObservationSeries,
)
from mava_exchange.namespaces import MAVA_NS
from mava_exchange.rdf import export_manifest_as_rdf
from tests.conftest import TEST_LICENSE


def _manifest(pkg):
    with MediaPackageReader(pkg) as r:
        return r.manifest


def _relationship_pkg(pkg_path):
    """A package with a parent + derived_from/method edge, for relation tests."""
    shots = AnnotationSeries(name="shots", description="Shot segmentation")
    joanne = ObservationSeries(
        name="joanne", description="Presence score", sampling_interval=0.5,
        dimensions=[DimensionSpec("score", "Presence", "[0,1]")],
        parent="shots", derived_from=["shots"], method="cluster_to_scalar",
    )
    interval = pd.DataFrame(
        {"start_seconds": [0.0, 2.0], "end_seconds": [2.0, 4.0], "annotations": ["", ""]}
    )
    score = pd.DataFrame({"start_seconds": [0.0, 0.5], "score": [0.6, 0.4]})
    with MediaPackageWriter(pkg_path, description="Relations", license=TEST_LICENSE) as w:
        w.add_video("v1", "https://example.org/v1.mp4")
        w.add_track("v1", shots, interval)
        w.add_track("v1", joanne, score)
    return pkg_path


class TestRDFExport:

    def test_turtle_produces_string(self, single_video_pkg):
        ttl = export_manifest_as_rdf(_manifest(single_video_pkg), format="turtle")
        assert isinstance(ttl, str)
        assert len(ttl) > 100
        assert "@prefix mava:" in ttl

    def test_jsonld_produces_string(self, single_video_pkg):
        jsonld = export_manifest_as_rdf(_manifest(single_video_pkg), format="json-ld")
        assert isinstance(jsonld, str)
        assert len(jsonld) > 100
        assert "@id" in jsonld

    def test_turtle_contains_package(self, single_video_pkg):
        ttl = export_manifest_as_rdf(_manifest(single_video_pkg), format="turtle")
        assert "mava:MediaPackage" in ttl

    def test_turtle_contains_video(self, single_video_pkg):
        ttl = export_manifest_as_rdf(_manifest(single_video_pkg), format="turtle")
        assert "mava:Video" in ttl
        assert "v001" in ttl

    def test_turtle_contains_observation_series(self, single_video_pkg):
        ttl = export_manifest_as_rdf(_manifest(single_video_pkg), format="turtle")
        assert "mava:ObservationSeries" in ttl
        assert "emotions" in ttl or "emotion" in ttl

    def test_turtle_contains_annotation_series(self, single_video_pkg):
        ttl = export_manifest_as_rdf(_manifest(single_video_pkg), format="turtle")
        assert "mava:AnnotationSeries" in ttl
        assert "transcript" in ttl

    def test_turtle_contains_dimensions(self, single_video_pkg):
        ttl = export_manifest_as_rdf(_manifest(single_video_pkg), format="turtle")
        assert "mava:Dimension" in ttl
        assert "angry" in ttl
        assert "neutral" in ttl

    def test_turtle_parseable_by_rdflib(self, single_video_pkg):
        ttl = export_manifest_as_rdf(_manifest(single_video_pkg), format="turtle")
        g = rdflib.Graph()
        g.parse(data=ttl, format="turtle")
        assert len(g) > 10

    def test_unknown_format_raises(self, single_video_pkg):
        with pytest.raises(ValueError, match="Unknown format"):
            export_manifest_as_rdf(_manifest(single_video_pkg), format="xml")

    def test_custom_base_uri(self, single_video_pkg):
        ttl = export_manifest_as_rdf(
            _manifest(single_video_pkg),
            format="turtle",
            base_uri="http://myproject.org/",
        )
        assert "myproject.org" in ttl

    def test_turtle_contains_track_relationships(self, tmp_path):
        pkg = _relationship_pkg(tmp_path / "rel.mediapkg")
        ttl = export_manifest_as_rdf(_manifest(pkg), format="turtle")
        g = rdflib.Graph().parse(data=ttl, format="turtle")
        ex = rdflib.Namespace("http://example.org/data/")
        joanne, shots = ex.series_joanne, ex.series_shots
        assert (shots, rdflib.RDF.type, MAVA.AnnotationSeries) in g
        assert list(g.objects(joanne, MAVA.hasParent)) == [shots]
        assert list(g.objects(joanne, MAVA.derivedFrom)) == [shots]
        assert list(g.objects(joanne, MAVA.derivationMethod)) == [
            rdflib.Literal("cluster_to_scalar")
        ]

    def test_export_conforms_to_shacl(self, tmp_path):
        pyshacl = pytest.importorskip("pyshacl")
        pkg = _relationship_pkg(tmp_path / "rel.mediapkg")
        ttl = export_manifest_as_rdf(_manifest(pkg), format="turtle")
        data = rdflib.Graph().parse(data=ttl, format="turtle")
        shapes = rdflib.Graph().parse("spec/mava.shacl.ttl", format="turtle")
        conforms, _, text = pyshacl.validate(data, shacl_graph=shapes, inference="none")
        assert conforms, text

    def test_turtle_contains_region_series(self, tmp_path, region_track, region_df):
        pkg = tmp_path / "regions.mediapkg"
        with MediaPackageWriter(pkg, description="Regions", license=TEST_LICENSE) as w:
            w.add_video("v1", "https://example.org/v1.mp4")
            w.add_track("v1", region_track, region_df)
        ttl = export_manifest_as_rdf(_manifest(pkg), format="turtle")
        assert "mava:RegionSeries" in ttl
        assert "mava:Dimension" in ttl
        # geometry dimensions are emitted as Dimension nodes
        assert "det_score" in ttl
        g = rdflib.Graph()
        g.parse(data=ttl, format="turtle")
        assert len(g) > 10


# ─────────────────────────────────────────────
# tool_data_model
# ─────────────────────────────────────────────

MAVA = rdflib.Namespace(MAVA_NS)

TOOL_DATA_MODEL = {
    "tibava": {"model": "EmotionDataModel", "labels": ["angry", "happy"]},
    "my tool/v2": {"z": 1, "a": {"nested": True}},
}


def _tool_data_model_pkg(pkg_path):
    """A package whose single track declares a tool_data_model."""
    emotions = ObservationSeries(
        name="emotions", description="Emotion scores", sampling_interval=0.5,
        dimensions=[DimensionSpec("angry", "Anger", "[0,1]")],
        tool_data_model=TOOL_DATA_MODEL,
    )
    df = pd.DataFrame({"start_seconds": [0.0, 0.5], "angry": [0.1, 0.2]})
    with MediaPackageWriter(pkg_path, description="Tool data model", license=TEST_LICENSE) as w:
        w.add_video("v1", "https://example.org/v1.mp4")
        w.add_track("v1", emotions, df)
    return pkg_path


def _tool_data_model_graph(tmp_path):
    pkg = _tool_data_model_pkg(tmp_path / "tdm.mediapkg")
    ttl = export_manifest_as_rdf(_manifest(pkg), format="turtle")
    return rdflib.Graph().parse(data=ttl, format="turtle")


def _shacl_conforms(graph):
    pyshacl = pytest.importorskip("pyshacl")
    shapes = rdflib.Graph().parse("spec/mava.shacl.ttl", format="turtle")
    conforms, _, text = pyshacl.validate(graph, shacl_graph=shapes, inference="none")
    return conforms, text


class TestRDFToolDataModel:

    def test_one_tool_data_model_per_tool(self, tmp_path):
        g = _tool_data_model_graph(tmp_path)
        series = list(g.subjects(rdflib.RDF.type, MAVA.ObservationSeries))
        assert len(series) == 1
        nodes = list(g.objects(series[0], MAVA.hasToolDataModel))
        assert len(nodes) == len(TOOL_DATA_MODEL)
        for node in nodes:
            assert (node, rdflib.RDF.type, MAVA.ToolDataModel) in g
        names = {str(g.value(node, MAVA.toolName)) for node in nodes}
        assert names == set(TOOL_DATA_MODEL)

    def test_metadata_is_rdf_json_literal_with_same_content(self, tmp_path):
        g = _tool_data_model_graph(tmp_path)
        for node in g.subjects(rdflib.RDF.type, MAVA.ToolDataModel):
            name = str(g.value(node, MAVA.toolName))
            literal = g.value(node, MAVA.toolDataModelMetadata)
            assert literal.datatype == rdflib.RDF.JSON
            assert json.loads(str(literal)) == TOOL_DATA_MODEL[name]

    def test_metadata_literal_is_canonical(self, tmp_path):
        # sort_keys and compact separators keep the literal byte-stable.
        g = _tool_data_model_graph(tmp_path)
        node = next(n for n in g.subjects(MAVA.toolName, rdflib.Literal("my tool/v2")))
        literal = str(g.value(node, MAVA.toolDataModelMetadata))
        assert literal == '{"a":{"nested":true},"z":1}'

    def test_tool_name_is_percent_encoded_in_uri(self, tmp_path):
        g = _tool_data_model_graph(tmp_path)
        node = next(n for n in g.subjects(MAVA.toolName, rdflib.Literal("my tool/v2")))
        assert str(node).endswith("/tool-data-model/my%20tool%2Fv2")

    def test_no_tool_data_model_when_unset(self, single_video_pkg):
        ttl = export_manifest_as_rdf(_manifest(single_video_pkg), format="turtle")
        g = rdflib.Graph().parse(data=ttl, format="turtle")
        assert not list(g.triples((None, MAVA.hasToolDataModel, None)))

    def test_export_conforms_to_shacl(self, tmp_path):
        conforms, text = _shacl_conforms(_tool_data_model_graph(tmp_path))
        assert conforms, text

    def test_shacl_rejects_duplicate_tool_name(self, tmp_path):
        g = _tool_data_model_graph(tmp_path)
        series = next(g.subjects(rdflib.RDF.type, MAVA.ObservationSeries))
        dup = rdflib.URIRef(f"{series}/tool-data-model/duplicate")
        g.add((series, MAVA.hasToolDataModel, dup))
        g.add((dup, rdflib.RDF.type, MAVA.ToolDataModel))
        g.add((dup, MAVA.toolName, rdflib.Literal("tibava")))
        conforms, text = _shacl_conforms(g)
        assert not conforms
        assert "appears more than once" in text

    @pytest.mark.parametrize("name", ["", "   "])
    def test_shacl_rejects_blank_tool_name(self, tmp_path, name):
        g = _tool_data_model_graph(tmp_path)
        node = next(g.subjects(MAVA.toolName, rdflib.Literal("tibava")))
        g.set((node, MAVA.toolName, rdflib.Literal(name)))
        conforms, text = _shacl_conforms(g)
        assert not conforms
        assert "non-empty toolName" in text

    def test_shacl_rejects_metadata_not_typed_rdf_json(self, tmp_path):
        g = _tool_data_model_graph(tmp_path)
        node = next(g.subjects(MAVA.toolName, rdflib.Literal("tibava")))
        g.set((node, MAVA.toolDataModelMetadata, rdflib.Literal('{"model":"X"}')))
        conforms, text = _shacl_conforms(g)
        assert not conforms
        assert "rdf:JSON literal" in text
