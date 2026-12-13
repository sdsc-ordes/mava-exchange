"""
Tests for MediaPackageReader (reader.py).

Checks that the reader correctly reconstructs manifest metadata,
track definitions, and DataFrames from a written .mediapkg.
"""

import pandas as pd
import pytest

from mava_exchange import (
    AnnotationSeries,
    MediaPackageReader,
    MediaPackageWriter,
    ObservationSeries,
)
from mava_exchange.reader import file_stats


class TestReaderManifest:

    def test_video_ids(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r:
            assert r.video_ids == ["v001"]

    def test_track_names(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r:
            assert set(r.track_names) == {"emotions", "transcript"}

    def test_corpus_video_ids(self, corpus_pkg):
        with MediaPackageReader(corpus_pkg) as r:
            assert set(r.video_ids) == {"v001", "v002"}

    def test_tracks_for_video(self, corpus_pkg):
        with MediaPackageReader(corpus_pkg) as r:
            assert set(r.tracks_for_video("v001")) == {"emotions", "transcript"}
            assert set(r.tracks_for_video("v002")) == {"rms_volume", "transcript"}

    def test_video_meta_contains_src(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r:
            meta = r.video_meta("v001")
        assert meta["src"] == "https://example.org/v001.mp4"

    def test_video_meta_excludes_files(self, single_video_pkg):
        """files is internal — not part of the video metadata."""
        with MediaPackageReader(single_video_pkg) as r:
            meta = r.video_meta("v001")
        assert "files" not in meta


class TestReaderTrackDefs:

    def test_observation_series_reconstructed(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r:
            track = r.track_def("emotions")
        assert isinstance(track, ObservationSeries)
        assert track.name == "emotions"
        assert track.sampling_interval == 0.5

    def test_observation_series_dimensions(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r:
            track = r.track_def("emotions")
        dim_names = [d.name for d in track.dimensions]
        assert "angry" in dim_names
        assert "neutral" in dim_names

    def test_annotation_series_reconstructed(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r:
            track = r.track_def("transcript")
        assert isinstance(track, AnnotationSeries)
        assert track.name == "transcript"

    def test_unknown_track_raises(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r, pytest.raises(KeyError, match="nonexistent"):
            r.track_def("nonexistent")


class TestReaderData:

    def test_read_track_returns_dataframe(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r:
            df = r.read_track("v001", "emotions")
        assert isinstance(df, pd.DataFrame)

    def test_read_track_has_correct_columns(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r:
            df = r.read_track("v001", "emotions")
        assert "start_seconds" in df.columns
        assert "angry" in df.columns
        assert "neutral" in df.columns

    def test_read_track_row_count(self, single_video_pkg, emotions_df):
        with MediaPackageReader(single_video_pkg) as r:
            df = r.read_track("v001", "emotions")
        assert len(df) == len(emotions_df)

    def test_read_track_values_roundtrip(self, single_video_pkg, emotions_df):
        """Values written must equal values read back."""
        with MediaPackageReader(single_video_pkg) as r:
            df = r.read_track("v001", "emotions")
        pd.testing.assert_series_equal(
            df["start_seconds"].reset_index(drop=True),
            emotions_df["start_seconds"].reset_index(drop=True),
            check_names=False,
        )

    def test_read_annotation_series(self, single_video_pkg, transcript_df):
        with MediaPackageReader(single_video_pkg) as r:
            df = r.read_track("v001", "transcript")
        assert "start_seconds" in df.columns
        assert "end_seconds" in df.columns
        assert "annotations" in df.columns
        assert len(df) == len(transcript_df)

    def test_read_video_returns_all_tracks(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r:
            tracks = r.read_video("v001")
        assert set(tracks.keys()) == {"emotions", "transcript"}
        assert all(isinstance(df, pd.DataFrame) for df in tracks.values())

    def test_read_unknown_video_raises(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r, pytest.raises(KeyError, match="nonexistent"):
            r.read_track("nonexistent", "emotions")

    def test_read_unknown_track_raises(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r, pytest.raises(KeyError, match="nonexistent"):
            r.read_track("v001", "nonexistent")

    def test_file_stats_row_counts(self, single_video_pkg, emotions_df,
                                   transcript_df):
        stats = file_stats(single_video_pkg)
        rows_by_path = {s["path"]: s["rows"] for s in stats}
        assert rows_by_path["v001/emotions.parquet"]   == len(emotions_df)
        assert rows_by_path["v001/transcript.parquet"] == len(transcript_df)


class TestReaderErrors:

    def test_raises_on_missing_file(self, tmp_path):
        with pytest.raises(FileNotFoundError), MediaPackageReader(tmp_path / "nonexistent.mediapkg"):
            pass

    def test_requires_open_before_access(self, single_video_pkg):
        r = MediaPackageReader(single_video_pkg)
        with pytest.raises(RuntimeError, match="not open"):
            _ = r.video_ids

    def test_context_manager_closes_on_exit(self, single_video_pkg):
        with MediaPackageReader(single_video_pkg) as r:
            pass
        with pytest.raises(RuntimeError, match="not open"):
            _ = r.video_ids


class TestReaderCrateGraph:

    def test_same_track_name_stays_distinct_per_video(self, tmp_path, transcript_track,
                                                      transcript_df):
        other = transcript_df.assign(annotations=["a", "b", "c"])
        pkg = tmp_path / "two.mediapkg"
        with MediaPackageWriter(pkg, license="Test data") as w:
            w.add_video("v001", "https://example.org/1.mp4")
            w.add_track("v001", transcript_track, transcript_df)
            w.add_video("v002", "https://example.org/2.mp4")
            w.add_track("v002", transcript_track, other)
        with MediaPackageReader(pkg) as r:
            assert r.tracks_for_video("v001") == ["transcript"]
            assert r.tracks_for_video("v002") == ["transcript"]
            assert r.track_names == ["transcript"]
            assert list(r.read_track("v001", "transcript")["annotations"]) == list(
                transcript_df["annotations"])
            assert list(r.read_track("v002", "transcript")["annotations"]) == ["a", "b", "c"]

    def test_parent_and_provenance_resolve(self, tmp_path, transcript_df):
        shots = AnnotationSeries("shots", "Shots")
        sizes = AnnotationSeries("shot_sizes", "Sizes", parent="shots",
                                 derived_from=["shots"], method="argmax")
        pkg = tmp_path / "p.mediapkg"
        with MediaPackageWriter(pkg, license="Test data") as w:
            w.add_video("v001", "https://example.org/1.mp4")
            w.add_track("v001", shots, transcript_df)
            w.add_track("v001", sizes, transcript_df)
        with MediaPackageReader(pkg) as r:
            child = r.track_def("shot_sizes", "v001")
            by_id = {e["@id"]: e for e in r.metadata["@graph"]}
        assert child.parent == "shots"
        assert child.derived_from == ["shots"]
        assert child.method == "argmax"
        # the edge points at an entity that exists in the graph
        assert by_id[by_id["v001/shot_sizes.parquet"]["hasParent"]]["name"] == "shots"

    def test_ids_roundtrip(self, tmp_path, emotions_track, emotions_df):
        pkg = tmp_path / "i.mediapkg"
        with MediaPackageWriter(pkg, package_id="6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41", license="Test data") as w:
            w.add_video("clip 1/ä", "https://example.org/1.mp4", title="T",
                        duration_seconds=80.2, width=640, height=360, fps=29.97)
            w.add_track("clip 1/ä", emotions_track, emotions_df)
        with MediaPackageReader(pkg) as r:
            assert r.package_id == "6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41"
            assert r.video_ids == ["clip 1/ä"]
            assert r.video_meta("clip 1/ä") == {
                "id": "clip 1/ä", "src": "https://example.org/1.mp4", "title": "T",
                "width": 640, "height": 360, "fps": 29.97, "duration_seconds": 80.2}
            assert r.track_def("emotions") == emotions_track
            pd.testing.assert_frame_equal(r.read_track("clip 1/ä", "emotions"), emotions_df)
