"""
Tests for MediaPackageWriter (writer.py).

Checks that the writer produces RO-Crate ZIP archives with the expected
metadata structure and Parquet files.
"""

import json
import uuid
import zipfile
from datetime import UTC, datetime

import pandas as pd
import pytest

from mava_exchange import (
    DimensionSpec,
    MediaPackageReader,
    MediaPackageWriter,
    ObservationSeries,
)


def _crate(pkg):
    with zipfile.ZipFile(pkg) as zf:
        md = json.loads(zf.read("ro-crate-metadata.json"))
    return md, {e["@id"]: e for e in md["@graph"]}


def _series(by_id, video_id):
    return {e["name"]: e for e in by_id.values()
            if "File" in e.get("@type", []) and e.get("about") == {"@id": f"#{video_id}"}}


class TestWriterBasic:

    def test_writes_zip_file(self, single_video_pkg):
        assert single_video_pkg.exists()
        assert zipfile.is_zipfile(single_video_pkg)

    def test_metadata_present(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            assert "ro-crate-metadata.json" in zf.namelist()
            assert "manifest.json" not in zf.namelist()

    def test_conforms_to_rocrate_and_profile(self, single_video_pkg):
        md, by_id = _crate(single_video_pkg)
        assert md["@context"][0] == "https://w3id.org/ro/crate/1.2/context"
        assert by_id["ro-crate-metadata.json"]["conformsTo"] == {
            "@id": "https://w3id.org/ro/crate/1.2"}
        assert by_id["./"]["conformsTo"] == {"@id": "https://w3id.org/mava/profile/0.3"}

    def test_parquet_files_present(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            names = zf.namelist()
        assert "v001/emotions.parquet" in names
        assert "v001/transcript.parquet" in names

    def test_videos_listed(self, single_video_pkg):
        _, by_id = _crate(single_video_pkg)
        assert by_id["./"]["about"] == [{"@id": "#v001"}]
        assert by_id["#v001"]["@type"] == "VideoObject"

    def test_series_are_typed_files(self, single_video_pkg):
        _, by_id = _crate(single_video_pkg)
        series = _series(by_id, "v001")
        assert series["emotions"]["@type"] == ["File", "ObservationSeries"]
        assert series["transcript"]["@type"] == ["File", "AnnotationSeries"]

    def test_columns_in_order(self, single_video_pkg):
        _, by_id = _crate(single_video_pkg)
        cols = [by_id[r["@id"]] for r in _series(by_id, "v001")["emotions"]["variableMeasured"]]
        assert [(c["name"], c["position"]) for c in cols] == [
            ("start_seconds", 0), ("angry", 1), ("neutral", 2)]
        assert cols[1]["minValue"] == 0.0
        assert cols[1]["maxValue"] == 1.0

    def test_description_in_metadata(self, single_video_pkg):
        _, by_id = _crate(single_video_pkg)
        assert by_id["./"]["description"] == "Single video test"


class TestWriterCorpus:

    def test_two_videos(self, corpus_pkg):
        _, by_id = _crate(corpus_pkg)
        assert by_id["./"]["about"] == [{"@id": "#v001"}, {"@id": "#v002"}]

    def test_different_tracks_per_video(self, corpus_pkg):
        _, by_id = _crate(corpus_pkg)
        assert set(_series(by_id, "v001")) == {"emotions", "transcript"}
        assert set(_series(by_id, "v002")) == {"rms_volume", "transcript"}

    def test_same_track_name_is_distinct_per_video(self, corpus_pkg):
        """transcript exists for both videos as two separate series entities."""
        _, by_id = _crate(corpus_pkg)
        a = _series(by_id, "v001")["transcript"]
        b = _series(by_id, "v002")["transcript"]
        assert a["@id"] != b["@id"]
        assert {r["@id"] for r in a["variableMeasured"]}.isdisjoint(
            r["@id"] for r in b["variableMeasured"])

    def test_all_parquet_files_present(self, corpus_pkg):
        with zipfile.ZipFile(corpus_pkg) as zf:
            names = set(zf.namelist())
        assert "v001/emotions.parquet"   in names
        assert "v001/transcript.parquet" in names
        assert "v002/rms_volume.parquet" in names
        assert "v002/transcript.parquet" in names


class TestWriterIdentity:

    def _write(self, path, created, package_id, track, df):
        with MediaPackageWriter(path, "Repro", created=created, package_id=package_id, license="Test data") as w:
            w.add_video("v001", "https://example.org/v.mp4", duration_seconds=10.0)
            w.add_track("v001", track, df)
        return path.read_bytes()

    def test_byte_reproducible(self, tmp_path, emotions_track, emotions_df):
        created = datetime(2025, 1, 1, tzinfo=UTC)
        pid = "6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41"
        a = self._write(tmp_path / "a.mediapkg", created, pid, emotions_track, emotions_df)
        b = self._write(tmp_path / "b.mediapkg", created, pid, emotions_track, emotions_df)
        assert a == b

    def test_fresh_uuid_by_default(self, tmp_path, emotions_track, emotions_df):
        created = datetime(2025, 1, 1, tzinfo=UTC)
        a = self._write(tmp_path / "a.mediapkg", created, None, emotions_track, emotions_df)
        b = self._write(tmp_path / "b.mediapkg", created, None, emotions_track, emotions_df)
        assert a != b

    def test_package_id_roundtrip(self, tmp_path, emotions_track, emotions_df):
        pid = uuid.uuid4()
        pkg = tmp_path / "a.mediapkg"
        self._write(pkg, None, pid, emotions_track, emotions_df)
        _, by_id = _crate(pkg)
        assert by_id["#package-id"]["value"] == f"urn:uuid:{pid}"
        with MediaPackageReader(pkg) as r:
            assert r.package_id == str(pid)


class TestWriterValidation:

    def test_raises_on_unknown_video(self, tmp_path, emotions_track, emotions_df):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license="Test data")
        with pytest.raises(ValueError, match="Unknown video"):
            writer.add_track("nonexistent", emotions_track, emotions_df)

    def test_raises_on_missing_columns(self, tmp_path, emotions_track):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license="Test data")
        writer.add_video("v001", "https://example.org/v.mp4")
        bad_df = pd.DataFrame({"start_seconds": [0.0], "wrong_col": [1.0]})
        with pytest.raises(ValueError, match="missing columns"):
            writer.add_track("v001", emotions_track, bad_df)

    def test_raises_on_empty_package(self, tmp_path):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license="Test data")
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
        writer = MediaPackageWriter(pkg_path, license="Test data")
        writer.add_video("v001", "https://example.org/v.mp4", **{field: value})
        writer.add_track("v001", emotions_track, emotions_df)
        with pytest.raises(ValueError, match="non-finite number"):
            writer.write()
        assert not pkg_path.exists()

    def test_raises_on_duplicate_video(self, tmp_path):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license="Test data")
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

        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license="Test data")
        writer.add_video("v001", "https://example.org/v1.mp4")
        writer.add_track("v001", track_a, df)
        writer.add_video("v002", "https://example.org/v2.mp4")
        with pytest.raises(ValueError, match="different definition"):
            writer.add_track("v002", track_b, df)

    def test_context_manager_does_not_write_on_exception(self, tmp_path,
                                                          emotions_track,
                                                          emotions_df):
        pkg_path = tmp_path / "x.mediapkg"
        with pytest.raises(RuntimeError), MediaPackageWriter(pkg_path, license="Test data") as w:
            w.add_video("v001", "https://example.org/v.mp4")
            w.add_track("v001", emotions_track, emotions_df)
            raise RuntimeError("something went wrong")
        assert not pkg_path.exists()

    @pytest.mark.parametrize("value", ["", "   "])
    def test_raises_on_empty_license(self, tmp_path, value):
        with pytest.raises(ValueError, match="license must not be empty"):
            MediaPackageWriter(tmp_path / "x.mediapkg", license=value)

    def test_license_is_required(self, tmp_path):
        with pytest.raises(TypeError, match="license"):
            MediaPackageWriter(tmp_path / "x.mediapkg")  # type: ignore[call-arg]


class TestWriterLicenseAndTools:

    def _write(self, tmp_path, license, track, df):
        pkg = tmp_path / "x.mediapkg"
        with MediaPackageWriter(pkg, license=license) as w:
            w.add_video("v001", "https://example.org/v.mp4")
            w.add_track("v001", track, df)
        return _crate(pkg)[1]

    def test_license_url_is_entity(self, tmp_path, emotions_track, emotions_df):
        url = "https://creativecommons.org/licenses/by/4.0/"
        by_id = self._write(tmp_path, url, emotions_track, emotions_df)
        assert by_id["./"]["license"] == {"@id": url}
        assert by_id[url]["@type"] == "CreativeWork"

    def test_license_text_is_local_terms(self, tmp_path, emotions_track, emotions_df):
        terms = "Internal research use, departments X and Y, no redistribution"
        by_id = self._write(tmp_path, terms, emotions_track, emotions_df)
        assert by_id["./"]["license"] == {"@id": "#license"}
        assert by_id["#license"]["description"] == terms

    def test_tool_data_model_is_text_on_series(self, tmp_path, emotions_df):
        track = ObservationSeries(
            name="emotions", description="E",
            dimensions=[DimensionSpec("angry", "A"), DimensionSpec("neutral", "N")],
            tool_data_model={"tibava": {"model": "SCALAR"}},
        )
        by_id = self._write(tmp_path, "Test data", track, emotions_df)
        series = by_id["v001/emotions.parquet"]
        assert json.loads(series["toolDataModel"]) == {"tibava": {"model": "SCALAR"}}
        types = {t for e in by_id.values() for t in
                 (e["@type"] if isinstance(e["@type"], list) else [e["@type"]])}
        assert "SoftwareApplication" not in types
        assert "DefinedTerm" not in types
        assert "CreateAction" not in types  # no derived_from, so no provenance

    def test_raises_on_unsupported_range(self, tmp_path):
        track = ObservationSeries(
            name="s", description="S", dimensions=[DimensionSpec("c", "C", "categorical")])
        writer = MediaPackageWriter(tmp_path / "x.mediapkg", license="Test data")
        writer.add_video("v001", "https://example.org/v.mp4")
        df = pd.DataFrame({"start_seconds": [0.0], "c": [1.0]})
        with pytest.raises(ValueError, match="Unsupported dimension range"):
            writer.add_track("v001", track, df)
