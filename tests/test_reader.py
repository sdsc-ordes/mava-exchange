"""
Tests for MediaPackageReader (reader.py).

Checks that the reader correctly reconstructs video metadata, track
definitions, and DataFrames from a written .mediapkg: from
ro-crate-metadata.json, or from manifest.json for packages without it.
"""

import json
import shutil
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from mava_exchange import (
    AnnotationSeries,
    MediaPackageReader,
    ObservationSeries,
    export_manifest_as_rdf,
)
from mava_exchange.crate import CRATE_METADATA, _range_text, _seconds
from mava_exchange.reader import file_stats

#: The example corpus: parents, derivations and tool data models in two videos.
EXAMPLE_CORPUS = Path(__file__).resolve().parent.parent / "examples" / "output" / "corpus.mediapkg"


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


def _without_crate(pkg: Path, copy: Path) -> Path:
    """A copy of the package without ro-crate-metadata.json, as older packages are."""
    with zipfile.ZipFile(pkg) as src, zipfile.ZipFile(copy, "w") as dst:
        for name in src.namelist():
            if name != CRATE_METADATA:
                dst.writestr(name, src.read(name))
    return copy


def _contents(pkg: Path) -> dict:
    """Everything the reader gives about a package, except the Parquet data."""
    with MediaPackageReader(pkg) as r:
        return {
            "video_ids": r.video_ids,
            "track_names": r.track_names,
            "videos": {v: (r.video_meta(v), r.tracks_for_video(v)) for v in r.video_ids},
            "tracks": {t: r.track_def(t).to_dict() for t in r.track_names},
        }


class TestReaderCrate:
    """The reader reads ro-crate-metadata.json, and manifest.json for packages without it."""

    @pytest.mark.parametrize("package", ["corpus_pkg", "example"])
    def test_crate_and_manifest_give_the_same(self, request, tmp_path, package):
        """Transition check until the switch: the crate holds what the manifest holds."""
        pkg = EXAMPLE_CORPUS if package == "example" else request.getfixturevalue(package)
        old = _without_crate(pkg, tmp_path / "old.mediapkg")
        assert _contents(pkg) == _contents(old)

    @pytest.mark.parametrize("package", ["corpus_pkg", "example"])
    def test_manifest_is_rebuilt_from_the_crate(self, request, tmp_path, package):
        """reader.manifest from the crate equals manifest.json, but for the version."""
        pkg = EXAMPLE_CORPUS if package == "example" else request.getfixturevalue(package)
        with MediaPackageReader(pkg) as r:
            from_crate = dict(r.manifest)
        with MediaPackageReader(_without_crate(pkg, tmp_path / "old.mediapkg")) as r:
            from_manifest = dict(r.manifest)
        assert (from_crate.pop("version"), from_manifest.pop("version")) == ("0.3", "0.2")
        assert from_crate == from_manifest

    def test_rdf_export_is_the_same_from_the_crate(self, tmp_path):
        """The RDF export of the example is the same from the crate as from manifest.json."""
        with MediaPackageReader(EXAMPLE_CORPUS) as r:
            from_crate = export_manifest_as_rdf(r.manifest)
        with MediaPackageReader(_without_crate(EXAMPLE_CORPUS, tmp_path / "old.mediapkg")) as r:
            from_manifest = export_manifest_as_rdf(r.manifest)
        assert from_crate == from_manifest

    def test_example_crate_has_every_kind_of_track_field(self):
        """The example exercises parents, sources, methods and tool data models."""
        tracks = _contents(EXAMPLE_CORPUS)["tracks"].values()
        for field in ("parent", "derived_from", "method", "tool_data_model"):
            assert any(field in track for track in tracks), field

    def test_package_without_crate_is_read_from_the_manifest(
            self, tmp_path, single_video_pkg, emotions_df):
        """Packages written before the crate existed stay readable."""
        old = _without_crate(single_video_pkg, tmp_path / "old.mediapkg")
        with MediaPackageReader(old) as r:
            assert r.video_ids == ["v001"]
            assert len(r.read_track("v001", "emotions")) == len(emotions_df)

    def test_tracks_follow_position_not_json_order(self, tmp_path, single_video_pkg):
        """Order comes from position: reversing the series in the JSON changes nothing."""
        copy = tmp_path / "reversed.mediapkg"
        shutil.copy(single_video_pkg, copy)
        with MediaPackageReader(single_video_pkg) as r:
            expected = r.tracks_for_video("v001")
        _reverse_graph(copy)
        with MediaPackageReader(copy) as r:
            assert r.tracks_for_video("v001") == expected


def _reverse_graph(pkg: Path) -> None:
    """Rewrite the package with the crate's @graph (and root hasPart) in reverse order."""
    with zipfile.ZipFile(pkg) as zf:
        entries = {name: zf.read(name) for name in zf.namelist()}
    crate = json.loads(entries[CRATE_METADATA])
    crate["@graph"].reverse()
    for entity in crate["@graph"]:
        if isinstance(entity.get("hasPart"), list):
            entity["hasPart"].reverse()
    entries[CRATE_METADATA] = json.dumps(crate).encode()
    with zipfile.ZipFile(pkg, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


@pytest.mark.parametrize(("column", "text"), [
    ({"minValue": 0, "maxValue": 1}, "[0,1]"),
    ({"minValue": 0.0, "maxValue": 1.0}, "[0,1]"),
    ({"minValue": -0.5}, ">=-0.5"),
    ({"maxValue": 100}, "<=100"),
    ({"valueRange": "categorical"}, "categorical"),
    ({}, ""),
])
def test_range_text_is_the_manifest_form(column, text):
    """minValue / maxValue become the manifest's range text; other text is kept."""
    assert _range_text(column) == text


@pytest.mark.parametrize(("duration", "seconds"), [
    ("PT90S", 90.0), ("PT0.04S", 0.04), ("PT1M30.5S", 90.5), ("PT1H", 3600.0)])
def test_duration_in_seconds(duration, seconds):
    """ISO 8601 durations of hours, minutes and seconds."""
    assert _seconds(duration) == seconds


def test_unsupported_duration_raises():
    """Days or years are not video durations the writer writes."""
    with pytest.raises(ValueError, match="Unsupported duration"):
        _seconds("P1D")
