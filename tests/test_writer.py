"""
Tests for MediaPackageWriter (writer.py).

Checks that the writer produces valid ZIP archives with correct
manifest structure and Parquet files.
"""

import json
import zipfile
from datetime import UTC, datetime

import pandas as pd
import pytest
from rdflib import Literal, URIRef
from rdflib.namespace import RDF, XSD

from mava_exchange import (
    AnnotationSeries,
    DimensionSpec,
    MediaPackageWriter,
    ObservationSeries,
)
from mava_exchange.crate import MAVA_CONTEXT
from mava_exchange.jsonld import RO_CRATE_CONTEXT, crate_graph
from mava_exchange.namespaces import MAVA_NS
from tests.conftest import TEST_LICENSE


class TestWriterBasic:

    def test_writes_zip_file(self, single_video_pkg):
        assert single_video_pkg.exists()
        assert zipfile.is_zipfile(single_video_pkg)

    def test_manifest_present(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            assert "manifest.json" in zf.namelist()

    def test_manifest_version(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            manifest = json.loads(zf.read("manifest.json"))
        assert manifest["version"] == "0.2"

    def test_manifest_has_context(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            manifest = json.loads(zf.read("manifest.json"))
        assert "@context" in manifest["context"]

    def test_parquet_files_present(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            names = zf.namelist()
        assert "v001/emotions.parquet" in names
        assert "v001/transcript.parquet" in names

    def test_manifest_lists_videos(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            manifest = json.loads(zf.read("manifest.json"))
        assert len(manifest["videos"]) == 1
        assert manifest["videos"][0]["id"] == "v001"

    def test_manifest_tracks_defined(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            manifest = json.loads(zf.read("manifest.json"))
        assert "emotions" in manifest["tracks"]
        assert "transcript" in manifest["tracks"]

    def test_description_in_manifest(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            manifest = json.loads(zf.read("manifest.json"))
        assert manifest["description"] == "Single video test"


class TestWriterCorpus:

    def test_two_videos_in_manifest(self, corpus_pkg):
        with zipfile.ZipFile(corpus_pkg) as zf:
            manifest = json.loads(zf.read("manifest.json"))
        assert len(manifest["videos"]) == 2

    def test_video_ids_correct(self, corpus_pkg):
        with zipfile.ZipFile(corpus_pkg) as zf:
            manifest = json.loads(zf.read("manifest.json"))
        ids = [v["id"] for v in manifest["videos"]]
        assert "v001" in ids
        assert "v002" in ids

    def test_different_tracks_per_video(self, corpus_pkg):
        with zipfile.ZipFile(corpus_pkg) as zf:
            manifest = json.loads(zf.read("manifest.json"))
        v001_tracks = set(
            next(v for v in manifest["videos"] if v["id"] == "v001")["files"]
        )
        v002_tracks = set(
            next(v for v in manifest["videos"] if v["id"] == "v002")["files"]
        )
        assert "emotions" in v001_tracks
        assert "emotions" not in v002_tracks
        assert "rms_volume" in v002_tracks
        assert "rms_volume" not in v001_tracks

    def test_shared_track_defined_once(self, corpus_pkg):
        """transcript is used by both videos but defined once in tracks."""
        with zipfile.ZipFile(corpus_pkg) as zf:
            manifest = json.loads(zf.read("manifest.json"))
        # Should appear once in tracks, not duplicated
        assert list(manifest["tracks"].keys()).count("transcript") == 1

    def test_all_parquet_files_present(self, corpus_pkg):
        with zipfile.ZipFile(corpus_pkg) as zf:
            names = set(zf.namelist())
        assert "v001/emotions.parquet"   in names
        assert "v001/transcript.parquet" in names
        assert "v002/rms_volume.parquet" in names
        assert "v002/transcript.parquet" in names


def _crate_entities(pkg_path) -> dict[str, dict]:
    """The entities of the package's ro-crate-metadata.json, by @id."""
    with zipfile.ZipFile(pkg_path) as zf:
        crate = json.loads(zf.read("ro-crate-metadata.json"))
    return {entity["@id"]: entity for entity in crate["@graph"]}


def _write_minimal(path, **writer_args):
    """Write a package with one video and no tracks (license: TEST_LICENSE by default)."""
    writer_args.setdefault("license", TEST_LICENSE)
    with MediaPackageWriter(path, **writer_args) as w:
        w.add_video("v001", "https://example.org/v001.mp4")
    return path


class TestWriterCrate:
    """ro-crate-metadata.json, written next to manifest.json."""

    def test_crate_written_next_to_manifest(self, single_video_pkg):
        """The package holds both metadata files."""
        with zipfile.ZipFile(single_video_pkg) as zf:
            names = zf.namelist()
        assert "manifest.json" in names
        assert "ro-crate-metadata.json" in names

    def test_descriptor_points_to_the_root(self, single_video_pkg):
        """The metadata descriptor conforms to RO-Crate 1.2 and is about './'."""
        descriptor = _crate_entities(single_video_pkg)["ro-crate-metadata.json"]
        assert descriptor["conformsTo"] == {"@id": "https://w3id.org/ro/crate/1.2"}
        assert descriptor["about"] == {"@id": "./"}

    def test_root_conforms_to_the_described_mava_profile(self, single_video_pkg):
        """The root conforms to the MAVA profile, which is described as a Profile."""
        entities = _crate_entities(single_video_pkg)
        profile = "https://w3id.org/mava/profile/0.3"
        assert entities["./"]["conformsTo"] == {"@id": profile}
        assert "Profile" in entities[profile]["@type"]

    def test_root_name_defaults_to_the_file_name(self, tmp_path):
        """Without name, the root is named after the file (without extension)."""
        pkg = _write_minimal(tmp_path / "corpus.mediapkg")
        assert _crate_entities(pkg)["./"]["name"] == "corpus"

    def test_root_name_and_description_given(self, tmp_path):
        """name and description are written to the root."""
        pkg = _write_minimal(tmp_path / "x.mediapkg", name="My corpus",
                             description="Two films")
        root = _crate_entities(pkg)["./"]
        assert root["name"] == "My corpus"
        assert root["description"] == "Two films"

    def test_root_description_falls_back_to_the_name(self, tmp_path):
        """RO-Crate needs a description: without one, the name is used."""
        pkg = _write_minimal(tmp_path / "corpus.mediapkg")
        assert _crate_entities(pkg)["./"]["description"] == "corpus"

    def test_date_published_is_created(self, single_video_pkg):
        """datePublished in the crate equals created in manifest.json."""
        with zipfile.ZipFile(single_video_pkg) as zf:
            created = json.loads(zf.read("manifest.json"))["created"]
        assert _crate_entities(single_video_pkg)["./"]["datePublished"] == created

    def test_package_id_given(self, tmp_path):
        """package_id is written as the value of the root's identifier."""
        pkg = _write_minimal(tmp_path / "x.mediapkg",
                             package_id="6F1C2A7E-0B3D-4C1E-9A55-2D8F0E7B9C41")
        entities = _crate_entities(pkg)
        identifier = entities[entities["./"]["identifier"]["@id"]]
        assert identifier["@type"] == "PropertyValue"
        assert identifier["value"] == "urn:uuid:6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41"

    def test_package_id_defaults_to_a_new_uuid(self, tmp_path):
        """Without package_id, two packages get different ids."""
        values = []
        for name in ("a.mediapkg", "b.mediapkg"):
            entities = _crate_entities(_write_minimal(tmp_path / name))
            values.append(entities["#package-id"]["value"])
        assert values[0] != values[1]

    def test_invalid_package_id_raises(self, tmp_path):
        """A package_id that is not a UUID is refused when the writer is created."""
        with pytest.raises(ValueError, match="package_id must be a UUID"):
            MediaPackageWriter(tmp_path / "x.mediapkg", package_id="package-1", license=TEST_LICENSE)

    def test_license_url_is_referenced_and_described(self, tmp_path):
        """A license URL: the root references it, and it is described as a CreativeWork."""
        url = "https://creativecommons.org/licenses/by/4.0/"
        entities = _crate_entities(_write_minimal(tmp_path / "x.mediapkg", license=url))
        assert entities["./"]["license"] == {"@id": url}
        assert entities[url]["@type"] == "CreativeWork"

    def test_license_text_becomes_terms_of_use(self, tmp_path):
        """Free-text terms: a local #license entity whose description holds the text."""
        text = "Internal research use, departments X and Y, no redistribution"
        entities = _crate_entities(_write_minimal(tmp_path / "x.mediapkg", license=text))
        assert entities["./"]["license"] == {"@id": "#license"}
        assert entities["#license"]["@type"] == "CreativeWork"
        assert entities["#license"]["description"] == text

    def test_missing_license_raises(self, tmp_path):
        """license is required: there is no default."""
        with pytest.raises(TypeError, match="license"):
            MediaPackageWriter(tmp_path / "x.mediapkg")  # type: ignore[call-arg]

    @pytest.mark.parametrize("value", ["", "   "])
    def test_empty_license_raises(self, tmp_path, value):
        """An empty or blank license is refused."""
        with pytest.raises(ValueError, match="license must not be empty"):
            MediaPackageWriter(tmp_path / "x.mediapkg", license=value)

    def test_fixed_created_and_package_id_give_identical_archives(self, tmp_path):
        """Same created and package_id: byte-identical archives."""
        args = {"created": datetime(2025, 1, 1, tzinfo=UTC),
                "package_id": "6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41"}
        # Same file name in two folders: the default name comes from the file name.
        (tmp_path / "a").mkdir()
        (tmp_path / "b").mkdir()
        a = _write_minimal(tmp_path / "a" / "x.mediapkg", **args)
        b = _write_minimal(tmp_path / "b" / "x.mediapkg", **args)
        assert a.read_bytes() == b.read_bytes()


class TestWriterCrateVideos:
    """Videos in ro-crate-metadata.json: one VideoObject per add_video."""

    def _write(self, tmp_path, *videos):
        """Write a package with the given (video_id, add_video keyword args) pairs."""
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            for video_id, args in videos:
                w.add_video(video_id, f"https://example.org/{video_id}.mp4", **args)
        return path

    def test_context_adds_the_mava_terms(self, single_video_pkg):
        """The context is the RO-Crate context followed by the MAVA terms."""
        with zipfile.ZipFile(single_video_pkg) as zf:
            crate = json.loads(zf.read("ro-crate-metadata.json"))
        assert crate["@context"] == [RO_CRATE_CONTEXT, MAVA_CONTEXT]

    def test_video_with_all_metadata(self, tmp_path):
        """All video metadata is written; numbers as strings, duration in ISO 8601."""
        pkg = self._write(tmp_path, ("v001", {
            "title": "Evening news", "duration_seconds": 20.2,
            "width": 1280, "height": 720, "fps": 29.97}))
        assert _crate_entities(pkg)["#v001"] == {
            "@id": "#v001",
            "@type": "VideoObject",
            "position": 0,
            "name": "Evening news",
            "contentUrl": "https://example.org/v001.mp4",
            "width": "1280",
            "height": "720",
            "duration": "PT20.2S",
            "frameRate": "29.97",
        }

    def test_video_without_optional_metadata_is_named_after_its_id(self, tmp_path):
        """Optional metadata is left out; without a title the name is the video id."""
        pkg = self._write(tmp_path, ("v001", {}))
        assert _crate_entities(pkg)["#v001"] == {
            "@id": "#v001",
            "@type": "VideoObject",
            "position": 0,
            "name": "v001",
            "contentUrl": "https://example.org/v001.mp4",
        }

    def test_root_is_about_a_single_video(self, single_video_pkg):
        """One video: the root's about is a single reference, not a list."""
        assert _crate_entities(single_video_pkg)["./"]["about"] == {"@id": "#v001"}

    def test_root_is_about_all_videos_in_order(self, tmp_path):
        """Several videos: the root's about lists them in the order they were added."""
        pkg = self._write(tmp_path, ("v002", {}), ("v001", {}))
        assert _crate_entities(pkg)["./"]["about"] == [{"@id": "#v002"}, {"@id": "#v001"}]

    def test_videos_have_positions_in_the_order_they_were_added(self, tmp_path):
        """position is 0, 1, ... in add_video order (RDF does not keep the list order)."""
        entities = _crate_entities(self._write(tmp_path, ("v002", {}), ("v001", {})))
        assert entities["#v002"]["position"] == 0
        assert entities["#v001"]["position"] == 1

    @pytest.mark.parametrize(("args", "key", "expected"), [
        ({"duration_seconds": 0.00001}, "duration", "PT0.00001S"),
        ({"duration_seconds": 1e22}, "duration", "PT10000000000000000000000S"),
        ({"fps": 0.00001}, "frameRate", "0.00001"),
        ({"fps": 25}, "frameRate", "25.0"),
    ])
    def test_numbers_are_written_without_exponent(self, tmp_path, args, key, expected):
        """ISO 8601 durations and decimals do not allow exponents (1e-05)."""
        pkg = self._write(tmp_path, ("v001", args))
        assert _crate_entities(pkg)["#v001"][key] == expected

    def test_frame_rate_is_a_decimal_in_the_graph(self, tmp_path):
        """frameRate reads as an xsd:decimal of ma:frameRate (W3C Media Ontology)."""
        pkg = self._write(tmp_path, ("v001", {"fps": 29.97}))
        with zipfile.ZipFile(pkg) as zf:
            crate = json.loads(zf.read("ro-crate-metadata.json"))
        graph = crate_graph(crate, base="https://example.org/package/")
        frame_rates = list(graph.objects(None, URIRef("http://www.w3.org/ns/ma-ont#frameRate")))
        assert frame_rates == [Literal("29.97", datatype=XSD.decimal)]


class TestWriterCrateSeries:
    """Series in ro-crate-metadata.json: one Parquet File per track and video."""

    def test_series_entity(self, single_video_pkg):
        """A track becomes a File typed with its series class, about its video."""
        with zipfile.ZipFile(single_video_pkg) as zf:
            size = zf.getinfo("v001/emotions.parquet").file_size
        assert _crate_entities(single_video_pkg)["v001/emotions.parquet"] == {
            "@id": "v001/emotions.parquet",
            "@type": ["File", "ObservationSeries"],
            "position": 0,
            "name": "emotions",
            "description": "Face emotion scores",
            "encodingFormat": "application/vnd.apache.parquet",
            "contentSize": str(size),
            "about": {"@id": "#v001"},
            "variableMeasured": [
                {"@id": "#v001/emotions/start_seconds"},
                {"@id": "#v001/emotions/angry"},
                {"@id": "#v001/emotions/neutral"},
            ],
            "samplingInterval": 0.5,
        }

    def test_series_without_sampling_interval(self, single_video_pkg):
        """An AnnotationSeries has no samplingInterval."""
        series = _crate_entities(single_video_pkg)["v001/transcript.parquet"]
        assert series["@type"] == ["File", "AnnotationSeries"]
        assert "samplingInterval" not in series

    @pytest.mark.parametrize(("track_fixture", "df_fixture", "series_class"), [
        ("scene_tags_track", "scene_tags_df", "AnnotationListSeries"),
        ("region_track", "region_df", "RegionSeries"),
    ])
    def test_series_class_per_track_type(self, request, tmp_path, track_fixture,
                                         df_fixture, series_class):
        """Each track type is written as its series class."""
        track = request.getfixturevalue(track_fixture)
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_track("v001", track, request.getfixturevalue(df_fixture))
        series = _crate_entities(path)[f"v001/{track.name}.parquet"]
        assert series["@type"] == ["File", series_class]

    def test_description_falls_back_to_the_name(self, tmp_path, transcript_df):
        """A track without description is described by its name."""
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_track("v001", AnnotationSeries(name="transcript", description=""),
                        transcript_df)
        assert _crate_entities(path)["v001/transcript.parquet"]["description"] == "transcript"

    def test_positions_per_video_in_the_order_tracks_were_added(self, corpus_pkg):
        """position counts from 0 within each video, in add_track order."""
        entities = _crate_entities(corpus_pkg)
        assert entities["v001/emotions.parquet"]["position"] == 0
        assert entities["v001/transcript.parquet"]["position"] == 1
        assert entities["v002/rms_volume.parquet"]["position"] == 0
        assert entities["v002/transcript.parquet"]["position"] == 1

    def test_root_has_part_lists_all_series(self, corpus_pkg):
        """The root's hasPart lists every series file, video by video."""
        assert _crate_entities(corpus_pkg)["./"]["hasPart"] == [
            {"@id": "v001/emotions.parquet"},
            {"@id": "v001/transcript.parquet"},
            {"@id": "v002/rms_volume.parquet"},
            {"@id": "v002/transcript.parquet"},
        ]

    def test_root_without_tracks_has_no_has_part(self, tmp_path):
        """A package with videos but no tracks has no hasPart."""
        assert "hasPart" not in _crate_entities(_write_minimal(tmp_path / "x.mediapkg"))["./"]

    def test_series_class_and_sampling_interval_in_the_graph(self, single_video_pkg):
        """The series is a schema:MediaObject and a mava:ObservationSeries with an xsd:double."""
        with zipfile.ZipFile(single_video_pkg) as zf:
            crate = json.loads(zf.read("ro-crate-metadata.json"))
        base = "https://example.org/package/"
        graph = crate_graph(crate, base=base)
        series = URIRef(base + "v001/emotions.parquet")
        types = set(graph.objects(series, RDF.type))
        assert {URIRef("http://schema.org/MediaObject"),
                URIRef(MAVA_NS + "ObservationSeries")} <= types
        assert list(graph.objects(series, URIRef(MAVA_NS + "samplingInterval"))) == [
            Literal(0.5, datatype=XSD.double)]



class TestWriterCrateColumns:
    """Columns in ro-crate-metadata.json: one PropertyValue per Parquet column of a series."""

    def test_column_entities(self, single_video_pkg):
        """Each column has its name, its place in the Parquet file and its MAVA property."""
        entities = _crate_entities(single_video_pkg)
        assert [entities[ref["@id"]] for ref in
                entities["v001/emotions.parquet"]["variableMeasured"]] == [
            {"@id": "#v001/emotions/start_seconds", "@type": "PropertyValue",
             "name": "start_seconds", "position": 0, "propertyID": {"@id": "mava:atTime"}},
            {"@id": "#v001/emotions/angry", "@type": ["PropertyValue", "Dimension"],
             "name": "angry", "position": 1, "propertyID": {"@id": "mava:numericValue"},
             "description": "Anger probability", "minValue": 0.0, "maxValue": 1.0},
            {"@id": "#v001/emotions/neutral", "@type": ["PropertyValue", "Dimension"],
             "name": "neutral", "position": 2, "propertyID": {"@id": "mava:numericValue"},
             "description": "Neutral expression", "minValue": 0.0, "maxValue": 1.0},
        ]

    def test_columns_follow_their_series(self, single_video_pkg):
        """In the @graph, each series is followed by its columns."""
        with zipfile.ZipFile(single_video_pkg) as zf:
            ids = [e["@id"] for e in json.loads(zf.read("ro-crate-metadata.json"))["@graph"]]
        start = ids.index("v001/emotions.parquet")
        assert ids[start:start + 4] == [
            "v001/emotions.parquet", "#v001/emotions/start_seconds",
            "#v001/emotions/angry", "#v001/emotions/neutral"]

    @pytest.mark.parametrize(("track_fixture", "df_fixture", "expected"), [
        ("transcript_track", "transcript_df",
         {"start_seconds": "mava:startTime", "end_seconds": "mava:endTime",
          "annotations": "mava:stringValue"}),
        ("scene_tags_track", "scene_tags_df",
         {"start_seconds": "mava:startTime", "end_seconds": "mava:endTime",
          "annotations": "mava:listValue"}),
        ("region_track", "region_df",
         {"start_seconds": "mava:atTime", "x": "mava:x", "y": "mava:y", "w": "mava:width",
          "h": "mava:height", "det_score": "mava:detectionScore",
          "cluster_id": "mava:clusterId", "label": "mava:identityLabel"}),
    ])
    def test_property_per_series_type(self, request, tmp_path, track_fixture, df_fixture,
                                      expected):
        """start_seconds is startTime in interval series and atTime otherwise; and so on."""
        track = request.getfixturevalue(track_fixture)
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_track("v001", track, request.getfixturevalue(df_fixture))
        entities = _crate_entities(path)
        refs = entities[f"v001/{track.name}.parquet"]["variableMeasured"]
        assert {entities[r["@id"]]["name"]: entities[r["@id"]]["propertyID"]["@id"]
                for r in refs} == expected

    def test_column_name_is_percent_encoded_in_the_id(self, tmp_path):
        """A column name is any text: in the @id it is percent-encoded."""
        track = ObservationSeries(name="scores", description="Scores",
                                  dimensions=[DimensionSpec("a b/c", "Odd name", "[0,1]")])
        df = pd.DataFrame({"start_seconds": [0.0, 0.5], "a b/c": [0.1, 0.2]})
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_track("v001", track, df)
        column = _crate_entities(path)["#v001/scores/a%20b%2Fc"]
        assert column["name"] == "a b/c"

    def test_property_is_a_mava_iri_in_the_graph(self, single_video_pkg):
        """The compact propertyID expands to the MAVA ontology IRI."""
        with zipfile.ZipFile(single_video_pkg) as zf:
            crate = json.loads(zf.read("ro-crate-metadata.json"))
        base = "https://example.org/package/"
        graph = crate_graph(crate, base=base)
        column = URIRef(base + "#v001/emotions/start_seconds")
        assert list(graph.objects(column, URIRef("http://schema.org/propertyID"))) == [
            URIRef(MAVA_NS + "atTime")]


def _dimension_column(tmp_path, dim: DimensionSpec) -> dict:
    """Write a package with one ObservationSeries of that dimension: its column entity."""
    track = ObservationSeries(name="scores", description="Scores", dimensions=[dim])
    df = pd.DataFrame({"start_seconds": [0.0, 0.5], dim.name: [0.1, 0.2]})
    path = tmp_path / "x.mediapkg"
    with MediaPackageWriter(path, license=TEST_LICENSE) as w:
        w.add_video("v001", "https://example.org/v001.mp4")
        w.add_track("v001", track, df)
    return _crate_entities(path)[f"#v001/scores/{dim.name}"]


class TestWriterCrateDimensions:
    """Dimension columns: also typed Dimension, with description and value range."""

    @pytest.mark.parametrize(("value_range", "fields"), [
        ("[0,1]", {"minValue": 0.0, "maxValue": 1.0}),
        ("[ -1 , 1 ]", {"minValue": -1.0, "maxValue": 1.0}),
        (">=0", {"minValue": 0.0}),
        ("<= 5", {"maxValue": 5.0}),
        ("categorical", {"valueRange": "categorical"}),
        ("[0,inf]", {"valueRange": "[0,inf]"}),
        ("[0,1,2]", {"valueRange": "[0,1,2]"}),
    ])
    def test_range_as_min_max_or_text(self, tmp_path, value_range, fields):
        """[lo,hi], >=lo and <=hi become minValue/maxValue; other text is a valueRange."""
        column = _dimension_column(tmp_path, DimensionSpec("score", "Score", value_range))
        range_keys = {"minValue", "maxValue", "valueRange"}
        assert {k: v for k, v in column.items() if k in range_keys} == fields

    def test_dimension_without_description_or_range(self, tmp_path):
        """No description and no range: the column has neither."""
        column = _dimension_column(tmp_path, DimensionSpec("score"))
        assert column["@type"] == ["PropertyValue", "Dimension"]
        assert not {"description", "minValue", "maxValue", "valueRange"} & column.keys()

    def test_region_dimensions_are_dimensions_and_fixed_columns_are_not(
            self, tmp_path, region_track, region_df):
        """In a RegionSeries, x/y/w/h/det_score are dimensions; cluster_id and label are not."""
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_track("v001", region_track, region_df)
        entities = _crate_entities(path)
        dimensions = sorted(e["name"] for e in entities.values()
                            if e.get("@type") == ["PropertyValue", "Dimension"])
        assert dimensions == ["det_score", "h", "w", "x", "y"]
        assert entities["#v001/face_regions/cluster_id"]["@type"] == "PropertyValue"

    def test_dimension_and_range_in_the_graph(self, single_video_pkg):
        """A dimension column is a mava:Dimension; its minValue is a number."""
        with zipfile.ZipFile(single_video_pkg) as zf:
            crate = json.loads(zf.read("ro-crate-metadata.json"))
        base = "https://example.org/package/"
        graph = crate_graph(crate, base=base)
        column = URIRef(base + "#v001/emotions/angry")
        assert URIRef(MAVA_NS + "Dimension") in set(graph.objects(column, RDF.type))
        assert list(graph.objects(column, URIRef("http://schema.org/minValue"))) == [
            Literal(0.0, datatype=XSD.double)]


def _shots(**kwargs) -> AnnotationSeries:
    """An AnnotationSeries named shots (or as given), for parent tests."""
    return AnnotationSeries(**{"name": "shots", "description": "Shots", **kwargs})


class TestWriterCrateParents:
    """hasParent in ro-crate-metadata.json: the parent's file in the same video."""

    def test_parent_is_the_file_in_the_same_video(self, tmp_path, transcript_df):
        """Each video's child points to the parent of that video."""
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            for video_id in ("v001", "v002"):
                w.add_video(video_id, f"https://example.org/{video_id}.mp4")
                w.add_track(video_id, _shots(), transcript_df)
                w.add_track(video_id, _shots(name="scenes", parent="shots"), transcript_df)
        entities = _crate_entities(path)
        assert entities["v001/scenes.parquet"]["hasParent"] == {"@id": "v001/shots.parquet"}
        assert entities["v002/scenes.parquet"]["hasParent"] == {"@id": "v002/shots.parquet"}
        assert "hasParent" not in entities["v001/shots.parquet"]

    def test_parent_not_added_to_the_same_video_is_refused(self, tmp_path, transcript_df):
        """A parent added only to another video cannot be referred to: the writer raises."""
        path = tmp_path / "x.mediapkg"
        refused = pytest.raises(ValueError,
                                match="its parent 'shots' is not added to video 'v002'")
        with refused, MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_video("v002", "https://example.org/v002.mp4")
            w.add_track("v001", _shots(), transcript_df)
            w.add_track("v002", _shots(name="scenes", parent="shots"), transcript_df)

    def test_parent_is_mava_has_parent_in_the_graph(self, tmp_path, transcript_df):
        """hasParent expands to mava:hasParent."""
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_track("v001", _shots(), transcript_df)
            w.add_track("v001", _shots(name="scenes", parent="shots"), transcript_df)
        with zipfile.ZipFile(path) as zf:
            crate = json.loads(zf.read("ro-crate-metadata.json"))
        base = "https://example.org/package/"
        graph = crate_graph(crate, base=base)
        assert list(graph.objects(URIRef(base + "v001/scenes.parquet"),
                                  URIRef(MAVA_NS + "hasParent"))) == [
            URIRef(base + "v001/shots.parquet")]


class TestWriterCrateDerivation:
    """derivedFrom and derivationMethod in ro-crate-metadata.json: sources in the same video."""

    def test_sources_are_a_list_of_files_in_the_same_video(self, tmp_path, transcript_df):
        """Each video's series points to its sources in that video, as a list even for one."""
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            for video_id in ("v001", "v002"):
                w.add_video(video_id, f"https://example.org/{video_id}.mp4")
                w.add_track(video_id, _shots(), transcript_df)
                w.add_track(video_id, _shots(name="scenes", derived_from=["shots"],
                                             method="merge"), transcript_df)
        entities = _crate_entities(path)
        assert entities["v001/scenes.parquet"]["derivedFrom"] == [{"@id": "v001/shots.parquet"}]
        assert entities["v002/scenes.parquet"]["derivedFrom"] == [{"@id": "v002/shots.parquet"}]
        assert entities["v001/scenes.parquet"]["derivationMethod"] == "merge"
        assert "derivedFrom" not in entities["v001/shots.parquet"]
        assert "derivationMethod" not in entities["v001/shots.parquet"]

    def test_source_not_added_to_the_same_video_is_refused(self, tmp_path, transcript_df):
        """A source added only to another video cannot be referred to: the writer raises."""
        path = tmp_path / "x.mediapkg"
        refused = pytest.raises(ValueError,
                                match="its source 'shots' is not added to video 'v002'")
        with refused, MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_video("v002", "https://example.org/v002.mp4")
            w.add_track("v001", _shots(), transcript_df)
            w.add_track("v002", _shots(name="scenes", derived_from=["shots"], method="merge"),
                        transcript_df)

    def test_method_without_sources_is_written(self, tmp_path, transcript_df):
        """A method alone is written as it is, without derivedFrom."""
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_track("v001", _shots(method="manual"), transcript_df)
        series = _crate_entities(path)["v001/shots.parquet"]
        assert series["derivationMethod"] == "manual"
        assert "derivedFrom" not in series

    def test_derivation_is_mava_terms_in_the_graph(self, tmp_path, transcript_df):
        """derivedFrom and derivationMethod expand to their MAVA terms."""
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_track("v001", _shots(), transcript_df)
            w.add_track("v001", _shots(name="scenes", derived_from=["shots"], method="merge"),
                        transcript_df)
        with zipfile.ZipFile(path) as zf:
            crate = json.loads(zf.read("ro-crate-metadata.json"))
        base = "https://example.org/package/"
        graph = crate_graph(crate, base=base)
        scenes = URIRef(base + "v001/scenes.parquet")
        assert list(graph.objects(scenes, URIRef(MAVA_NS + "derivedFrom"))) == [
            URIRef(base + "v001/shots.parquet")]
        assert list(graph.objects(scenes, URIRef(MAVA_NS + "derivationMethod"))) == [
            Literal("merge")]


class TestWriterCrateToolDataModels:
    """tool_data_model in ro-crate-metadata.json: one ToolDataModel per tool per series."""

    def test_one_tool_data_model_per_tool(self, tmp_path, transcript_df):
        """Each tool gets an entity with its name and its metadata as compact JSON text."""
        path = tmp_path / "x.mediapkg"
        track = _shots(tool_data_model={"tibava": {"model": "SCALAR", "bins": 2},
                                        "my tool": {}})
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_track("v001", track, transcript_df)
        entities = _crate_entities(path)
        assert entities["v001/shots.parquet"]["hasToolDataModel"] == [
            {"@id": "#v001/shots/tool-data-model/tibava"},
            {"@id": "#v001/shots/tool-data-model/my%20tool"}]
        assert entities["#v001/shots/tool-data-model/tibava"] == {
            "@id": "#v001/shots/tool-data-model/tibava", "@type": "ToolDataModel",
            "toolName": "tibava", "toolDataModelMetadata": '{"bins":2,"model":"SCALAR"}'}
        assert entities["#v001/shots/tool-data-model/my%20tool"]["toolDataModelMetadata"] == "{}"

    def test_track_without_tool_data_model_has_none(self, tmp_path, transcript_df):
        """No tool_data_model: no hasToolDataModel and no ToolDataModel entity."""
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_track("v001", _shots(), transcript_df)
        entities = _crate_entities(path)
        assert "hasToolDataModel" not in entities["v001/shots.parquet"]
        assert not [e for e in entities.values() if e.get("@type") == "ToolDataModel"]

    def test_metadata_is_rdf_json_in_the_graph(self, tmp_path, transcript_df):
        """The metadata is a literal typed rdf:JSON; the entity is a mava:ToolDataModel."""
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v001.mp4")
            w.add_track("v001", _shots(tool_data_model={"tibava": {"model": "SCALAR"}}),
                        transcript_df)
        with zipfile.ZipFile(path) as zf:
            crate = json.loads(zf.read("ro-crate-metadata.json"))
        base = "https://example.org/package/"
        graph = crate_graph(crate, base=base)
        model = URIRef(base + "#v001/shots/tool-data-model/tibava")
        assert (URIRef(base + "v001/shots.parquet"), URIRef(MAVA_NS + "hasToolDataModel"),
                model) in graph
        assert (model, RDF.type, URIRef(MAVA_NS + "ToolDataModel")) in graph
        assert list(graph.objects(model, URIRef(MAVA_NS + "toolDataModelMetadata"))) == [
            Literal('{"model":"SCALAR"}', datatype=RDF.JSON)]


#: Names that are not safe as folder or file names in the ZIP.
UNSAFE_NAMES = ["News", "news 1", "a/b", "../x", ".hidden", "-x", "ä", ""]


class TestWriterNames:
    """Video ids and track names are folder and file names in the ZIP: safe names only."""

    @pytest.mark.parametrize("name", ["v001", "silent_child", "face-emotions.v2", "2024"])
    def test_safe_names_are_accepted(self, tmp_path, emotions_track, emotions_df, name):
        """Lowercase letters, digits, '.', '_' and '-' work as video id and track name."""
        track = ObservationSeries(name=name, description="x", sampling_interval=0.5,
                                  dimensions=emotions_track.dimensions)
        path = tmp_path / "x.mediapkg"
        with MediaPackageWriter(path, license=TEST_LICENSE) as w:
            w.add_video(name, "https://example.org/v.mp4")
            w.add_track(name, track, emotions_df)
        with zipfile.ZipFile(path) as zf:
            assert f"{name}/{name}.parquet" in zf.namelist()

    @pytest.mark.parametrize("name", UNSAFE_NAMES)
    def test_unsafe_video_id_is_refused(self, tmp_path, name):
        """A video id that is not a safe folder name raises ValueError."""
        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license=TEST_LICENSE)
        with pytest.raises(ValueError, match="video_id must use only lowercase letters"):
            writer.add_video(name, "https://example.org/v.mp4")

    @pytest.mark.parametrize("name", UNSAFE_NAMES)
    def test_unsafe_track_name_is_refused(self, tmp_path, emotions_track, emotions_df, name):
        """A track name that is not a safe file name raises ValueError."""
        track = ObservationSeries(name=name, description="x", sampling_interval=0.5,
                                  dimensions=emotions_track.dimensions)
        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license=TEST_LICENSE)
        writer.add_video("v001", "https://example.org/v.mp4")
        with pytest.raises(ValueError, match="track name must use only lowercase letters"):
            writer.add_track("v001", track, emotions_df)


class TestWriterValidation:

    def test_raises_on_unknown_video(self, tmp_path, emotions_track, emotions_df):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license=TEST_LICENSE)
        with pytest.raises(ValueError, match="Unknown video"):
            writer.add_track("nonexistent", emotions_track, emotions_df)

    def test_raises_on_missing_columns(self, tmp_path, emotions_track):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license=TEST_LICENSE)
        writer.add_video("v001", "https://example.org/v.mp4")
        bad_df = pd.DataFrame({"start_seconds": [0.0], "wrong_col": [1.0]})
        with pytest.raises(ValueError, match="missing columns"):
            writer.add_track("v001", emotions_track, bad_df)

    def test_raises_on_empty_package(self, tmp_path):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license=TEST_LICENSE)
        with pytest.raises(ValueError, match="No videos added"):
            writer.write()

    @pytest.mark.parametrize("field", ["fps", "duration_seconds"])
    @pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
    def test_raises_on_non_finite_manifest_value(
        self, tmp_path, emotions_track, emotions_df, field, value
    ):
        # NaN and Infinity are not valid JSON and the validator rejects them,
        # so the writer must refuse them instead of writing an invalid package.
        pkg_path = tmp_path / "x.mediapkg"
        writer = MediaPackageWriter(pkg_path, license=TEST_LICENSE)
        writer.add_video("v001", "https://example.org/v.mp4", **{field: value})
        writer.add_track("v001", emotions_track, emotions_df)
        with pytest.raises(ValueError, match="non-finite number"):
            writer.write()
        assert not pkg_path.exists()

    def test_raises_on_duplicate_video(self, tmp_path):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license=TEST_LICENSE)
        writer.add_video("v001", "https://example.org/v.mp4")
        with pytest.raises(ValueError, match="already added"):
            writer.add_video("v001", "https://example.org/v.mp4")

    def test_raises_on_inconsistent_track_definition(
        self, tmp_path, emotions_df, rms_df
    ):
        """Same track name with different definitions across videos must fail."""
        track_a = ObservationSeries(
            name="scores",
            description="Version A",
            dimensions=[DimensionSpec("x", "X")]
        )
        track_b = ObservationSeries(
            name="scores",
            description="Version B — different",
            dimensions=[DimensionSpec("x", "X")]
        )
        df = pd.DataFrame({"start_seconds": [0.0], "x": [0.5]})

        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license=TEST_LICENSE)
        writer.add_video("v001", "https://example.org/v1.mp4")
        writer.add_track("v001", track_a, df)
        writer.add_video("v002", "https://example.org/v2.mp4")
        with pytest.raises(ValueError, match="different definition"):
            writer.add_track("v002", track_b, df)

    def test_context_manager_does_not_write_on_exception(self, tmp_path,
                                                          emotions_track,
                                                          emotions_df):
        pkg_path = tmp_path / "x.mediapkg"
        with pytest.raises(RuntimeError), MediaPackageWriter(pkg_path, license=TEST_LICENSE) as w:
            w.add_video("v001", "https://example.org/v.mp4")
            w.add_track("v001", emotions_track, emotions_df)
            raise RuntimeError("something went wrong")
        assert not pkg_path.exists()
