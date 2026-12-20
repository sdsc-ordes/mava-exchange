"""
Tests for rdf.py — export_rdf: the package's ro-crate-metadata.json as RDF.
"""

import json
import zipfile
from unittest.mock import patch

import pytest
import rdflib
from rdflib.compare import isomorphic

from mava_exchange import MediaPackageReader, export_rdf
from mava_exchange.cli import inspect_cmd
from mava_exchange.crate import CRATE_METADATA
from mava_exchange.jsonld import crate_graph
from mava_exchange.rdf import RDF_BASE


def _metadata(pkg):
    with MediaPackageReader(pkg) as r:
        return r.metadata


class TestRDFExport:

    def test_turtle_is_the_crate_graph(self, corpus_pkg):
        """The Turtle export has exactly the triples of the crate."""
        metadata = _metadata(corpus_pkg)
        ttl = export_rdf(metadata, format="turtle")
        exported = rdflib.Graph().parse(data=ttl, format="turtle")
        assert isomorphic(exported, crate_graph(metadata, RDF_BASE))

    def test_turtle_writes_full_iris_under_the_base(self, single_video_pkg):
        """The crate's relative ids are written in full, under the base IRI."""
        ttl = export_rdf(_metadata(single_video_pkg), format="turtle")
        assert f"<{RDF_BASE}v001/emotions.parquet>" in ttl
        assert "@base" not in ttl
        assert "schema1" not in ttl

    def test_turtle_with_another_base(self, single_video_pkg):
        """base_uri sets the IRIs of the crate's own entities."""
        ttl = export_rdf(_metadata(single_video_pkg), format="turtle",
                         base_uri="https://example.com/corpus/")
        assert "<https://example.com/corpus/v001/emotions.parquet>" in ttl

    def test_json_ld_is_the_crate_itself(self, single_video_pkg):
        """ro-crate-metadata.json is JSON-LD: the export is that document."""
        metadata = _metadata(single_video_pkg)
        jsonld = export_rdf(metadata, format="json-ld")
        assert json.loads(jsonld) == metadata
        assert jsonld.endswith("\n")

    def test_turtle_is_stable(self, corpus_pkg):
        """The same package gives the same Turtle, byte for byte."""
        metadata = _metadata(corpus_pkg)
        assert export_rdf(metadata) == export_rdf(metadata)

    def test_unknown_format_raises(self, single_video_pkg):
        with pytest.raises(ValueError, match="Unknown format"):
            export_rdf(_metadata(single_video_pkg), format="xml")


class TestReaderMetadata:

    def test_metadata_is_the_parsed_crate(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            crate = json.loads(zf.read(CRATE_METADATA))
        assert _metadata(single_video_pkg) == crate


def test_inspect_turtle(single_video_pkg, capsys):
    """mediapkg-inspect --format turtle prints the export."""
    with patch("sys.argv", ["mediapkg-inspect", str(single_video_pkg), "--format", "turtle"]):
        inspect_cmd()
    assert capsys.readouterr().out == export_rdf(_metadata(single_video_pkg))
