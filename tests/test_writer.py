"""
Tests for MediaPackageWriter (writer.py).

Checks that the writer produces valid ZIP archives with correct
manifest structure and Parquet files.
"""

import json
import zipfile

import pandas as pd
import pytest

from mava_exchange import (
    DimensionSpec,
    MediaPackageWriter,
    ObservationSeries,
)
from mava_exchange._spec import load_context


def _manifest(pkg) -> dict:
    with zipfile.ZipFile(pkg) as zf:
        return json.loads(zf.read("manifest.jsonld"))


def _video(manifest: dict, video_id: str) -> dict:
    return next(v for v in manifest["videos"]
                if v["id"] == f"{manifest['id']}#{video_id}")


class TestWriterBasic:

    def test_writes_zip_file(self, single_video_pkg):
        assert single_video_pkg.exists()
        assert zipfile.is_zipfile(single_video_pkg)

    def test_manifest_present(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            assert "manifest.jsonld" in zf.namelist()

    def test_manifest_version(self, single_video_pkg):
        assert _manifest(single_video_pkg)["formatVersion"] == "0.3"

    def test_manifest_has_inline_canonical_context(self, single_video_pkg):
        assert _manifest(single_video_pkg)["@context"] == load_context()

    def test_parquet_files_present(self, single_video_pkg):
        with zipfile.ZipFile(single_video_pkg) as zf:
            names = zf.namelist()
        assert "v001/emotions.parquet" in names
        assert "v001/transcript.parquet" in names

    def test_manifest_lists_videos(self, single_video_pkg):
        manifest = _manifest(single_video_pkg)
        assert len(manifest["videos"]) == 1
        assert manifest["videos"][0]["id"] == f"{manifest['id']}#v001"

    def test_manifest_series_nested_in_video(self, single_video_pkg):
        manifest = _manifest(single_video_pkg)
        names = [s["name"] for s in _video(manifest, "v001")["series"]]
        assert names == ["emotions", "transcript"]

    def test_description_in_manifest(self, single_video_pkg):
        assert _manifest(single_video_pkg)["description"] == "Single video test"


class TestWriterCorpus:

    def test_two_videos_in_manifest(self, corpus_pkg):
        assert len(_manifest(corpus_pkg)["videos"]) == 2

    def test_different_tracks_per_video(self, corpus_pkg):
        manifest = _manifest(corpus_pkg)
        v001 = {s["name"] for s in _video(manifest, "v001")["series"]}
        v002 = {s["name"] for s in _video(manifest, "v002")["series"]}
        assert "emotions" in v001
        assert "emotions" not in v002
        assert "rms_volume" in v002
        assert "rms_volume" not in v001

    def test_shared_track_written_per_video(self, corpus_pkg):
        """transcript is used by both videos: one series node per video."""
        manifest = _manifest(corpus_pkg)
        ids = [s["id"] for v in manifest["videos"] for s in v["series"]
               if s["name"] == "transcript"]
        assert len(ids) == 2
        assert len(set(ids)) == 2

    def test_all_parquet_files_present(self, corpus_pkg):
        with zipfile.ZipFile(corpus_pkg) as zf:
            names = set(zf.namelist())
        assert "v001/emotions.parquet"   in names
        assert "v001/transcript.parquet" in names
        assert "v002/rms_volume.parquet" in names
        assert "v002/transcript.parquet" in names


class TestWriterValidation:

    def test_raises_on_unknown_video(self, tmp_path, emotions_track, emotions_df):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg")
        with pytest.raises(ValueError, match="Unknown video"):
            writer.add_track("nonexistent", emotions_track, emotions_df)

    def test_raises_on_missing_columns(self, tmp_path, emotions_track):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg")
        writer.add_video("v001", "https://example.org/v.mp4")
        bad_df = pd.DataFrame({"start_seconds": [0.0], "wrong_col": [1.0]})
        with pytest.raises(ValueError, match="missing columns"):
            writer.add_track("v001", emotions_track, bad_df)

    def test_raises_on_empty_package(self, tmp_path):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg")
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
        writer = MediaPackageWriter(pkg_path)
        writer.add_video("v001", "https://example.org/v.mp4", **{field: value})
        writer.add_track("v001", emotions_track, emotions_df)
        with pytest.raises(ValueError, match="non-finite number"):
            writer.write()
        assert not pkg_path.exists()

    def test_raises_on_duplicate_video(self, tmp_path):
        writer = MediaPackageWriter(tmp_path / "x.mediapkg")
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

        writer = MediaPackageWriter(tmp_path / "x.mediapkg")
        writer.add_video("v001", "https://example.org/v1.mp4")
        writer.add_track("v001", track_a, df)
        writer.add_video("v002", "https://example.org/v2.mp4")
        with pytest.raises(ValueError, match="different definition"):
            writer.add_track("v002", track_b, df)

    def test_context_manager_does_not_write_on_exception(self, tmp_path,
                                                          emotions_track,
                                                          emotions_df):
        pkg_path = tmp_path / "x.mediapkg"
        with pytest.raises(RuntimeError), MediaPackageWriter(pkg_path) as w:
            w.add_video("v001", "https://example.org/v.mp4")
            w.add_track("v001", emotions_track, emotions_df)
            raise RuntimeError("something went wrong")
        assert not pkg_path.exists()
