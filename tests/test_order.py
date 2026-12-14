"""Order of videos, series and columns survives everything but the writer.

Order is carried by ``position`` only. JSON array order carries no meaning,
because the RDF graph does not keep it. These tests check that:

- the writer numbers videos and series 0..n-1 in the order they were added;
- the reader gives the same result whatever order the JSON arrays are in;
- exporting to RDF and parsing it back loses nothing (same graph);
- a crate rebuilt from that RDF keeps the order, and the validator reports its
  layout problems instead of crashing.
"""
from __future__ import annotations

import json
import random
import zipfile

import pytest
from rdflib import Graph
from rdflib.compare import isomorphic

from mava_exchange import MediaPackageReader, MediaPackageWriter
from mava_exchange.rdf import (
    BUNDLED_DOCUMENTS,
    export_manifest_as_rdf,
    metadata_graph,
    package_base,
)
from mava_exchange.tracks import AnnotationSeries
from mava_exchange.validate import validate_mediapkg
from mava_exchange.writer import METADATA_FILE, RO_CRATE_CONTEXT


def _metadata(pkg) -> dict:
    with zipfile.ZipFile(pkg) as zf:
        return json.loads(zf.read(METADATA_FILE))


def _with_metadata(pkg, metadata: dict, name: str):
    """Copy of a package with other ro-crate-metadata.json content."""
    out = pkg.with_name(name)
    with zipfile.ZipFile(pkg) as zin, zipfile.ZipFile(out, "w") as zout:
        for info in zin.infolist():
            data = json.dumps(metadata) if info.filename == METADATA_FILE else zin.read(info)
            zout.writestr(info.filename, data)
    return out


def _shuffled(metadata: dict, seed: int) -> dict:
    """The same crate with @graph and every JSON array in a random order."""
    rng = random.Random(seed)  # noqa: S311  (test shuffling, not cryptography)
    md = json.loads(json.dumps(metadata))
    for entity in md["@graph"]:
        for value in entity.values():
            if isinstance(value, list):
                rng.shuffle(value)
    rng.shuffle(md["@graph"])
    return md


def _reader_view(pkg) -> dict:
    """Everything the reader says about order and definitions."""
    with MediaPackageReader(pkg) as r:
        return {
            "video_ids": r.video_ids,
            "track_names": r.track_names,
            "tracks": {v: r.tracks_for_video(v) for v in r.video_ids},
            "defs": {(v, t): r.track_def(t, v).to_dict()
                     for v in r.video_ids for t in r.tracks_for_video(v)},
            "meta": {v: r.video_meta(v) for v in r.video_ids},
        }


@pytest.fixture
def ordered_pkg(tmp_path, emotions_track, transcript_track, rms_track,
                emotions_df, transcript_df, rms_df):
    """Videos and tracks added in an order that is not alphabetical."""
    derived = AnnotationSeries("summary", "Summary",
                               derived_from=["transcript", "emotions"], method="merge")
    pkg = tmp_path / "ordered.mediapkg"
    with MediaPackageWriter(pkg, "Order test", license="Test data") as w:
        w.add_video("zulu", "https://example.org/z.mp4", fps=25.0)
        w.add_track("zulu", transcript_track, transcript_df)
        w.add_track("zulu", emotions_track, emotions_df)
        w.add_track("zulu", derived, transcript_df)
        w.add_video("alpha", "https://example.org/a.mp4")
        w.add_track("alpha", rms_track, rms_df)
        w.add_track("alpha", transcript_track, transcript_df)
    return pkg


class TestWriterPositions:

    def test_videos_and_series_numbered_in_added_order(self, ordered_pkg):
        by_id = {e["@id"]: e for e in _metadata(ordered_pkg)["@graph"]}
        assert by_id["#zulu"]["position"] == 0
        assert by_id["#alpha"]["position"] == 1
        assert [by_id[f"zulu/{n}.parquet"]["position"]
                for n in ("transcript", "emotions", "summary")] == [0, 1, 2]
        assert [by_id[f"alpha/{n}.parquet"]["position"]
                for n in ("rms_volume", "transcript")] == [0, 1]

    def test_reader_keeps_added_order(self, ordered_pkg):
        with MediaPackageReader(ordered_pkg) as r:
            assert r.video_ids == ["zulu", "alpha"]
            assert r.tracks_for_video("zulu") == ["transcript", "emotions", "summary"]
            assert r.track_names == ["transcript", "emotions", "summary", "rms_volume"]

    def test_derived_from_listed_in_position_order(self, ordered_pkg):
        # Given as ["transcript", "emotions"]; transcript has position 0.
        with MediaPackageReader(ordered_pkg) as r:
            assert r.track_def("summary", "zulu").derived_from == ["transcript", "emotions"]


class TestJsonOrderDoesNotMatter:

    @pytest.mark.parametrize("seed", range(5))
    def test_shuffled_arrays_read_the_same(self, ordered_pkg, seed):
        shuffled = _with_metadata(ordered_pkg, _shuffled(_metadata(ordered_pkg), seed),
                                  f"shuffled-{seed}.mediapkg")
        assert _reader_view(shuffled) == _reader_view(ordered_pkg)

    def test_shuffled_package_is_still_valid(self, ordered_pkg):
        shuffled = _with_metadata(ordered_pkg, _shuffled(_metadata(ordered_pkg), 1),
                                  "shuffled.mediapkg")
        assert validate_mediapkg(shuffled).valid


class TestRdfRoundtrip:

    @pytest.mark.parametrize("fmt", ["turtle", "json-ld"])
    def test_export_and_parse_back_gives_the_same_graph(self, ordered_pkg, fmt):
        metadata = _metadata(ordered_pkg)
        reparsed = Graph().parse(data=export_manifest_as_rdf(metadata, fmt), format=fmt)
        assert isomorphic(metadata_graph(metadata), reparsed)

    def test_order_is_in_the_graph(self, ordered_pkg):
        g = metadata_graph(_metadata(ordered_pkg))
        rows = g.query("""
            PREFIX schema: <http://schema.org/>
            SELECT ?name ?pos WHERE {
                ?v a schema:VideoObject ; schema:position ?pos .
                BIND(STRAFTER(STR(?v), "#") AS ?name)
            } ORDER BY ?pos""")
        assert [(str(n), int(p)) for n, p in rows] == [("zulu", 0), ("alpha", 1)]


class TestCrateRebuiltFromRdf:
    """Rebuild ro-crate-metadata.json from the exported RDF with a generic
    JSON-LD tool (pyld): the graph and the order survive, the layout does not."""

    @pytest.fixture
    def rebuilt_pkg(self, ordered_pkg):
        jsonld = pytest.importorskip("pyld.jsonld")
        metadata = _metadata(ordered_pkg)
        ro_crate_ctx = json.loads(BUNDLED_DOCUMENTS[RO_CRATE_CONTEXT].read_text())

        def offline_loader(url, options=None):
            if url == RO_CRATE_CONTEXT:
                return {"contextUrl": None, "documentUrl": url, "document": ro_crate_ctx}
            raise RuntimeError(f"no network in tests: {url}")

        base = package_base(metadata)
        nquads = Graph().parse(data=export_manifest_as_rdf(metadata, "turtle"),
                               format="turtle").serialize(format="nt")
        expanded = jsonld.from_rdf(nquads, {"format": "application/n-quads",
                                            "useNativeTypes": True})
        options = {"base": base, "documentLoader": offline_loader}
        rebuilt = jsonld.compact(jsonld.flatten(expanded, None, options),
                                 metadata["@context"], options)
        assert isomorphic(metadata_graph(rebuilt), metadata_graph(metadata))
        return _with_metadata(ordered_pkg, rebuilt, "rebuilt.mediapkg")

    def test_order_survives(self, rebuilt_pkg, ordered_pkg):
        with MediaPackageReader(rebuilt_pkg) as new, MediaPackageReader(ordered_pkg) as old:
            assert new.video_ids == old.video_ids
            assert {v: new.tracks_for_video(v) for v in new.video_ids} == \
                   {v: old.tracks_for_video(v) for v in old.video_ids}

    def test_layout_problems_are_reported_not_crashed_on(self, rebuilt_pkg):
        result = validate_mediapkg(rebuilt_pkg)
        layout = [e for e in result.errors if "layout" in e]
        assert not result.valid
        assert any("'path': use 'contentUrl'" in e for e in layout)
        assert any("'mava:frameRate': use the term 'frameRate'" in e for e in layout)
