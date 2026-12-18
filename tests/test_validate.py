"""
Tests for the validator (validate.py).

Covers:
- Valid packages (no errors)
- Archive-level errors (missing file, not a zip, no ro-crate-metadata.json)
- Parquet data errors (wrong columns, bad values, ordering), checked as the
  crate describes the files (the crate's rules: test_validate_profile.py)
- Strict mode warnings
- Internal sub-check functions (unit tests)
"""

import io
import json
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from mava_exchange import (
    AnnotationSeries,
    DimensionSpec,
    MediaPackageWriter,
    ObservationSeries,
)
from mava_exchange.crate import CRATE_METADATA
from mava_exchange.validate import (
    ValidationResult,
    _check_annotation_series,
    _check_columns,
    _check_observation_series,
    _check_start_seconds,
    validate_mediapkg,
)
from tests.conftest import TEST_LICENSE

# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────


def _write_parquet_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), buf)
    return buf.getvalue()


def _make_emotions_df(n=5, ordered=True) -> pd.DataFrame:
    t = np.arange(n) * 0.5
    if not ordered:
        t = t[::-1]
    return pd.DataFrame({
        "start_seconds": t,
        "angry": np.linspace(0, 1, n),
    })


#: The emotions track of the test packages: one dimension, sampled every 0.5 s.
_EMOTIONS = ObservationSeries(
    name="emotions", description="Emotion scores", sampling_interval=0.5,
    dimensions=[DimensionSpec("angry", "Anger", "[0,1]")],
)
_SHOTS = AnnotationSeries(name="shots", description="Shots")


def _write_pkg(
    tmp_path: Path,
    parquet_files: dict[str, pd.DataFrame],
    *,
    video: dict | None = None,
    emotions: ObservationSeries = _EMOTIONS,
) -> Path:
    """
    A package with an emotions track (and a shots track, when its file is
    given) in video v001, whose Parquet files are then replaced by the given
    DataFrames: the writer would refuse or reorder some of them.
    """
    pkg_path = tmp_path / "test.mediapkg"
    with MediaPackageWriter(pkg_path, license=TEST_LICENSE) as w:
        w.add_video("v001", "https://example.org/v.mp4", **(video or {}))
        w.add_track("v001", emotions, _make_emotions_df())
        if "v001/shots.parquet" in parquet_files:
            w.add_track("v001", _SHOTS, pd.DataFrame(
                {"start_seconds": [0.0], "end_seconds": [1.0], "annotations": ["a"]}))
    _rewrite_entries(pkg_path, {path: _write_parquet_bytes(df)
                                for path, df in parquet_files.items()})
    return pkg_path


# ─────────────────────────────────────────────
# Unit tests for internal sub-check functions
# These test the building blocks in isolation.
# ─────────────────────────────────────────────


class TestCheckColumns:

    def test_ok_when_columns_match(self):
        result = ValidationResult()
        _check_columns("f.parquet", {"a", "b"}, {"a", "b"}, result)
        assert result.valid
        assert len(result.warnings) == 0

    def test_error_on_missing_column(self):
        result = ValidationResult()
        _check_columns("f.parquet", {"a"}, {"a", "b"}, result)
        assert not result.valid
        assert any("missing" in e for e in result.errors)

    def test_warning_on_extra_column(self):
        result = ValidationResult()
        _check_columns("f.parquet", {"a", "b", "extra"}, {"a", "b"}, result)
        assert result.valid  # extra columns are warnings, not errors
        assert any("unexpected" in w for w in result.warnings)

    def test_index_column_ignored(self):
        """Pandas index column written by older pyarrow should not warn."""
        result = ValidationResult()
        _check_columns(
            "f.parquet",
            {"a", "b", "__index_level_0__"},
            {"a", "b"},
            result,
        )
        assert result.valid
        assert len(result.warnings) == 0


class TestCheckStartSeconds:

    def test_ok_on_valid_column(self):
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [0.0, 0.5, 1.0]})
        _check_start_seconds("f.parquet", df, result)
        assert result.valid

    def test_error_on_missing_column(self):
        result = ValidationResult()
        df = pd.DataFrame({"other": [1, 2]})
        _check_start_seconds("f.parquet", df, result)
        assert not result.valid

    def test_error_on_null_values(self):
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [0.0, None, 1.0]})
        _check_start_seconds("f.parquet", df, result)
        assert not result.valid

    def test_error_on_negative_values(self):
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [-0.5, 0.0, 0.5]})
        _check_start_seconds("f.parquet", df, result)
        assert not result.valid
        assert any("negative" in e for e in result.errors)

    def test_error_on_unordered_rows(self):
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [1.0, 0.5, 0.0]})
        _check_start_seconds("f.parquet", df, result)
        assert not result.valid
        assert any("ordered" in e for e in result.errors)


class TestCheckAnnotationSeries:

    def test_ok_on_valid_interval(self):
        result = ValidationResult()
        df = pd.DataFrame({
            "start_seconds": [0.0, 5.0],
            "end_seconds": [4.9, 10.0],
        })
        _check_annotation_series("f.parquet", df, result)
        assert result.valid

    def test_error_on_missing_end_seconds(self):
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [0.0]})
        _check_annotation_series("f.parquet", df, result)
        assert not result.valid

    def test_error_when_end_before_start(self):
        result = ValidationResult()
        df = pd.DataFrame({
            "start_seconds": [5.0],
            "end_seconds": [3.0],
        })
        _check_annotation_series("f.parquet", df, result)
        assert not result.valid
        assert any("end_seconds" in e for e in result.errors)

    def test_error_when_end_equals_start(self):
        result = ValidationResult()
        df = pd.DataFrame({
            "start_seconds": [5.0],
            "end_seconds": [5.0],
        })
        _check_annotation_series("f.parquet", df, result)
        assert not result.valid


class TestCheckObservationSeries:

    def test_ok_on_numeric_dimensions(self):
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [0.0], "angry": [0.5]})
        track_def = {"dimensions": {"angry": {}}}
        _check_observation_series("f.parquet", df, track_def, result)
        assert result.valid

    def test_error_on_non_numeric_dimension(self):
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [0.0], "angry": ["high"]})
        track_def = {"dimensions": {"angry": {}}}
        _check_observation_series("f.parquet", df, track_def, result)
        assert not result.valid
        assert any("not numeric" in e for e in result.errors)

    def test_warning_on_null_dimension_values(self):
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [0.0, 0.5], "angry": [0.5, None]})
        track_def = {"dimensions": {"angry": {}}}
        _check_observation_series("f.parquet", df, track_def, result)
        assert result.valid  # nulls are warnings, not errors
        assert any("null" in w for w in result.warnings)

    def test_skips_dimension_not_in_df(self):
        """Missing dimension column is caught by _check_columns, not here."""
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [0.0]})
        track_def = {"dimensions": {"angry": {}}}
        _check_observation_series("f.parquet", df, track_def, result)
        assert result.valid  # silently skipped — already caught upstream


# ─────────────────────────────────────────────
# Integration tests — valid packages
# ─────────────────────────────────────────────


class TestValidPackages:

    def test_single_video_valid(self, single_video_pkg):
        result = validate_mediapkg(single_video_pkg)
        assert result.valid, result.summary()

    def test_corpus_valid(self, corpus_pkg):
        result = validate_mediapkg(corpus_pkg)
        assert result.valid, result.summary()

    def test_zero_errors_on_valid_package(self, single_video_pkg):
        result = validate_mediapkg(single_video_pkg)
        assert len(result.errors) == 0


# ─────────────────────────────────────────────
# Archive-level errors
# ─────────────────────────────────────────────


class TestArchiveErrors:

    def test_missing_file(self, tmp_path):
        result = validate_mediapkg(tmp_path / "nonexistent.mediapkg")
        assert not result.valid
        assert any("not found" in e for e in result.errors)

    def test_not_a_zip(self, tmp_path):
        bad = tmp_path / "bad.mediapkg"
        bad.write_text("this is not a zip file")
        result = validate_mediapkg(bad)
        assert not result.valid

    def test_missing_crate(self, tmp_path):
        pkg = tmp_path / "no_crate.mediapkg"
        with zipfile.ZipFile(pkg, "w") as zf:
            zf.writestr("somefile.txt", "hello")
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any(CRATE_METADATA in e for e in result.errors)


class TestParquetErrors:

    def test_missing_start_seconds_column(self, tmp_path):
        bad_df = pd.DataFrame({"angry": [0.1, 0.2]})
        pkg = _write_pkg(tmp_path, {"v001/emotions.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid

    def test_missing_declared_column(self, tmp_path):
        bad_df = pd.DataFrame({"start_seconds": [0.0, 0.5]})
        pkg = _write_pkg(tmp_path, {"v001/emotions.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid

    def test_negative_start_seconds(self, tmp_path):
        bad_df = pd.DataFrame({
            "start_seconds": [-1.0, 0.0, 0.5],
            "angry": [0.1, 0.2, 0.3],
        })
        pkg = _write_pkg(tmp_path, {"v001/emotions.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("negative" in e for e in result.errors)

    def test_unordered_start_seconds(self, tmp_path):
        bad_df = _make_emotions_df(ordered=False)
        pkg = _write_pkg(tmp_path, {"v001/emotions.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("ordered" in e for e in result.errors)

    def test_annotation_series_end_before_start(self, tmp_path):
        bad_df = pd.DataFrame({
            "start_seconds": [5.0, 10.0],
            "end_seconds": [3.0, 15.0],
            "annotations": ["a", "b"],
        })
        pkg = _write_pkg(tmp_path, {"v001/shots.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any(
            "end_seconds" in e and "start_seconds" in e
            for e in result.errors
        )

    def test_annotation_series_missing_end_seconds(self, tmp_path):
        bad_df = pd.DataFrame({
            "start_seconds": [0.0],
            "annotations": ["a"],
        })
        pkg = _write_pkg(tmp_path, {"v001/shots.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid

    def test_non_numeric_dimension(self, tmp_path):
        bad_df = pd.DataFrame({
            "start_seconds": [0.0, 0.5],
            "angry": ["high", "low"],
        })
        pkg = _write_pkg(tmp_path, {"v001/emotions.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("not numeric" in e for e in result.errors)


# ─────────────────────────────────────────────
# Strict mode
# ─────────────────────────────────────────────


def _rewrite_entries(pkg: Path, changes: dict[str, bytes | None]) -> None:
    """Rewrite the package with some entries replaced (None: removed)."""
    with zipfile.ZipFile(pkg) as zf:
        entries = {name: zf.read(name) for name in zf.namelist()}
    for name, data in changes.items():
        if data is None:
            entries.pop(name)
        else:
            entries[name] = data
    with zipfile.ZipFile(pkg, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


def _edit_crate(pkg: Path, edit) -> None:
    """Apply edit(entities by @id) to the package's ro-crate-metadata.json."""
    with zipfile.ZipFile(pkg) as zf:
        crate = json.loads(zf.read("ro-crate-metadata.json"))
    edit({entity["@id"]: entity for entity in crate["@graph"]}, crate["@graph"])
    _rewrite_entries(pkg, {"ro-crate-metadata.json": json.dumps(crate).encode()})


class TestParquetViaCrate:
    """With a crate, its series say which Parquet files to check, and how."""

    def test_parquet_error_is_found_via_the_crate(self, single_video_pkg, emotions_df):
        """A Parquet file without a column its series declares is an error."""
        _rewrite_entries(single_video_pkg, {
            "v001/emotions.parquet": _write_parquet_bytes(emotions_df.drop(columns="neutral"))})
        result = validate_mediapkg(single_video_pkg)
        assert "  ✗ v001/emotions.parquet: missing columns: neutral" in result.errors

    def test_columns_come_from_the_crate(self, single_video_pkg):
        """A column only the crate declares is checked against the Parquet file."""
        def add_column(entities, graph):
            entities["v001/emotions.parquet"]["variableMeasured"].append({"@id": "#extra"})
            graph.append({"@id": "#extra", "@type": "PropertyValue", "name": "fear",
                          "position": 3, "propertyID": {"@id": "mava:numericValue"}})
        _edit_crate(single_video_pkg, add_column)
        result = validate_mediapkg(single_video_pkg)
        assert "  ✗ v001/emotions.parquet: missing columns: fear" in result.errors

    def test_series_without_its_file_is_an_error(self, single_video_pkg):
        """A series the crate describes must have its Parquet file in the archive."""
        _rewrite_entries(single_video_pkg, {"v001/transcript.parquet": None})
        result = validate_mediapkg(single_video_pkg)
        assert ("  ✗ ro-crate-metadata.json: series 'v001/transcript.parquet' "
                "has no file in the archive") in result.errors

    def test_crate_that_cannot_be_read_is_one_error(self, single_video_pkg):
        """A dangling reference: one error, no Parquet checks, and the profile finding."""
        def dangle(entities, graph):
            entities["v001/emotions.parquet"]["hasParent"] = {"@id": "#ghost"}
        _edit_crate(single_video_pkg, dangle)
        result = validate_mediapkg(single_video_pkg)
        assert any("cannot be read to check the Parquet files" in e for e in result.errors)
        assert ("v001/emotions.parquet", "mp:SeriesParentSameVideo") in {
            (f.focus, f.rule) for f in result.findings}


class TestStrictMode:

    UNSAMPLED = ObservationSeries(name="emotions", description="Emotion scores",
                                  dimensions=_EMOTIONS.dimensions)

    def test_missing_sampling_interval_warns_in_strict(self, tmp_path):
        pkg = _write_pkg(tmp_path, {}, emotions=self.UNSAMPLED)
        result = validate_mediapkg(pkg, strict=True)
        assert any("samplingInterval" in w for w in result.warnings)

    def test_missing_sampling_interval_ok_in_normal(self, tmp_path):
        pkg = _write_pkg(tmp_path, {}, emotions=self.UNSAMPLED)
        result = validate_mediapkg(pkg, strict=False)
        assert not any("samplingInterval" in w for w in result.warnings)


# ─────────────────────────────────────────────
# Track times vs. video duration_seconds
# ─────────────────────────────────────────────


class TestWithinDuration:
    """Warn when a track's times run past the video's duration_seconds."""

    PAST_DURATION = "past the video's duration_seconds"

    def _validate(self, tmp_path, *, video_fields, shots_end=None, strict=False):
        """Package with an emotions track sampled at 0.0 … 2.0 s.

        If ``shots_end`` is given, an AnnotationSeries 'shots' track is added
        whose single interval ends there.
        """
        files = {"v001/emotions.parquet": _make_emotions_df(n=5)}
        if shots_end is not None:
            files["v001/shots.parquet"] = pd.DataFrame({
                "start_seconds": [0.0],
                "end_seconds": [shots_end],
                "annotations": ["shot"],
            })
        pkg = _write_pkg(tmp_path, files, video=video_fields)
        return validate_mediapkg(pkg, strict=strict)

    def _duration_warnings(self, result):
        return [w for w in result.warnings if self.PAST_DURATION in w]

    def test_no_warning_within_duration(self, tmp_path):
        result = self._validate(tmp_path, video_fields={"duration_seconds": 2.0},
                                shots_end=2.0)
        assert result.valid
        assert not self._duration_warnings(result)

    def test_warns_when_end_seconds_past_duration(self, tmp_path):
        result = self._validate(tmp_path, video_fields={"duration_seconds": 2.0},
                                shots_end=2.5)
        assert result.valid
        warnings = self._duration_warnings(result)
        assert len(warnings) == 1
        assert "v001/shots.parquet" in warnings[0]
        assert "'end_seconds' runs to 2.5 s" in warnings[0]

    def test_warns_when_start_seconds_past_duration(self, tmp_path):
        # Emotions track has no end_seconds; its last sample is at 2.0 s.
        result = self._validate(tmp_path, video_fields={"duration_seconds": 1.5})
        assert result.valid
        warnings = self._duration_warnings(result)
        assert len(warnings) == 1
        assert "v001/emotions.parquet" in warnings[0]
        assert "'start_seconds' runs to 2 s" in warnings[0]

    def test_also_warns_in_strict_mode(self, tmp_path):
        result = self._validate(tmp_path, video_fields={"duration_seconds": 1.5},
                                strict=True)
        assert len(self._duration_warnings(result)) == 1

    def test_skipped_without_duration(self, tmp_path):
        result = self._validate(tmp_path, video_fields={}, shots_end=1000.0)
        assert not self._duration_warnings(result)

    def test_no_tolerance(self, tmp_path):
        # Even when fps is declared, anything past duration_seconds warns.
        result = self._validate(tmp_path,
                                video_fields={"duration_seconds": 2.0, "fps": 25},
                                shots_end=2.01)
        assert len(self._duration_warnings(result)) == 1
