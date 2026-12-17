"""
Tests for the validator (validate.py).

Covers:
- Valid packages (no errors)
- Archive-level errors (missing file, not a zip, no manifest)
- Manifest errors (missing fields, bad track/video definitions)
- Parquet data errors (wrong columns, bad values, ordering)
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
import pytest

from mava_exchange.namespaces import MAVA_NS
from mava_exchange.validate import (
    ValidationResult,
    _check_annotation_series,
    _check_columns,
    _check_observation_series,
    _check_start_seconds,
    validate_mediapkg,
)

# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────


def _write_parquet_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    pq.write_table(pa.Table.from_pandas(df, preserve_index=False), buf)
    return buf.getvalue()


def _make_minimal_manifest(extra_tracks=None, extra_videos=None) -> dict:
    """A minimal valid manifest."""
    return {
        "version": "0.1",
        "created": "2025-08-12T10:00:00+00:00",
        "ontology": MAVA_NS,
        "context": {"@context": {"mava": MAVA_NS}},
        "tracks": {
            "emotions": {
                "type": "mava:ObservationSeries",
                "description": "Emotion scores",
                "columns": ["start_seconds", "angry"],
                "dimensions": {"angry": {"description": "Anger", "range": "[0,1]"}},
            },
            **(extra_tracks or {}),
        },
        "videos": [
            {
                "id": "v001",
                "src": "https://example.org/v.mp4",
                "files": {"emotions": "v001/emotions.parquet"},
            },
            *(extra_videos or []),
        ],
    }


def _make_emotions_df(n=5, ordered=True) -> pd.DataFrame:
    t = np.arange(n) * 0.5
    if not ordered:
        t = t[::-1]
    return pd.DataFrame({
        "start_seconds": t,
        "angry": np.linspace(0, 1, n),
    })


def _write_pkg(
    tmp_path: Path,
    manifest: dict,
    parquet_files: dict[str, pd.DataFrame],
    pkg_name: str = "test.mediapkg",
) -> Path:
    pkg_path = tmp_path / pkg_name
    with zipfile.ZipFile(pkg_path, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest))
        for path, df in parquet_files.items():
            zf.writestr(path, _write_parquet_bytes(df))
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

    def test_missing_manifest(self, tmp_path):
        pkg = tmp_path / "no_manifest.mediapkg"
        with zipfile.ZipFile(pkg, "w") as zf:
            zf.writestr("somefile.txt", "hello")
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("manifest.json" in e for e in result.errors)


# ─────────────────────────────────────────────
# Manifest errors
# ─────────────────────────────────────────────


class TestManifestErrors:

    @pytest.mark.parametrize("manifest_text", [
        '{"version": NaN}',     # json.loads accepts this; valid JSON does not
        '{"version": "0.2",',   # malformed
    ])
    def test_manifest_not_valid_json(self, tmp_path, manifest_text):
        pkg = tmp_path / "bad_json.mediapkg"
        with zipfile.ZipFile(pkg, "w") as zf:
            zf.writestr("manifest.json", manifest_text)
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("not valid JSON" in e for e in result.errors)
    def test_missing_version(self, tmp_path):
        manifest = _make_minimal_manifest()
        del manifest["version"]
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("version" in e for e in result.errors)

    def test_missing_tracks(self, tmp_path):
        manifest = _make_minimal_manifest()
        del manifest["tracks"]
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg)
        assert not result.valid

    def test_missing_videos(self, tmp_path):
        manifest = _make_minimal_manifest()
        del manifest["videos"]
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg)
        assert not result.valid

    def test_empty_videos_array(self, tmp_path):
        manifest = _make_minimal_manifest()
        manifest["videos"] = []
        pkg = _write_pkg(tmp_path, manifest, {})
        result = validate_mediapkg(pkg)
        assert not result.valid

    def test_duplicate_video_ids(self, tmp_path):
        manifest = _make_minimal_manifest()
        manifest["videos"].append({
            "id": "v001",
            "src": "https://example.org/v2.mp4",
            "files": {"emotions": "v001_dup/emotions.parquet"},
        })
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("Duplicate" in e for e in result.errors)

    def test_file_missing_from_archive(self, tmp_path):
        manifest = _make_minimal_manifest()
        pkg = _write_pkg(tmp_path, manifest, {})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("not found in archive" in e for e in result.errors)

    def test_track_referenced_but_not_defined(self, tmp_path):
        manifest = _make_minimal_manifest()
        manifest["videos"][0]["files"]["undefined_track"] = "v001/undefined.parquet"
        df = _make_emotions_df()
        pkg = _write_pkg(tmp_path, manifest, {
            "v001/emotions.parquet": df,
            "v001/undefined.parquet": df,
        })
        result = validate_mediapkg(pkg)
        assert not result.valid

    def test_observation_series_without_dimensions(self, tmp_path):
        manifest = _make_minimal_manifest()
        manifest["tracks"]["emotions"]["dimensions"] = {}
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("dimension" in e for e in result.errors)

    def test_dimension_not_in_columns(self, tmp_path):
        manifest = _make_minimal_manifest()
        manifest["tracks"]["emotions"]["dimensions"]["fear"] = {
            "description": "Fear", "range": "[0,1]",
        }
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg)
        assert not result.valid

    def test_unknown_track_type(self, tmp_path):
        manifest = _make_minimal_manifest()
        manifest["tracks"]["emotions"]["type"] = "mava:UnknownType"
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg)
        assert not result.valid


# ─────────────────────────────────────────────
# Parquet data errors
# ─────────────────────────────────────────────


class TestParquetErrors:

    def test_missing_start_seconds_column(self, tmp_path):
        manifest = _make_minimal_manifest()
        bad_df = pd.DataFrame({"angry": [0.1, 0.2]})
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid

    def test_missing_declared_column(self, tmp_path):
        manifest = _make_minimal_manifest()
        bad_df = pd.DataFrame({"start_seconds": [0.0, 0.5]})
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid

    def test_negative_start_seconds(self, tmp_path):
        manifest = _make_minimal_manifest()
        bad_df = pd.DataFrame({
            "start_seconds": [-1.0, 0.0, 0.5],
            "angry": [0.1, 0.2, 0.3],
        })
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("negative" in e for e in result.errors)

    def test_unordered_start_seconds(self, tmp_path):
        manifest = _make_minimal_manifest()
        bad_df = _make_emotions_df(ordered=False)
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("ordered" in e for e in result.errors)

    def test_annotation_series_end_before_start(self, tmp_path):
        manifest = _make_minimal_manifest()
        manifest["tracks"]["shots"] = {
            "type": "mava:AnnotationSeries",
            "description": "Shots",
            "columns": ["start_seconds", "end_seconds", "annotations"],
        }
        manifest["videos"][0]["files"]["shots"] = "v001/shots.parquet"
        bad_df = pd.DataFrame({
            "start_seconds": [5.0, 10.0],
            "end_seconds": [3.0, 15.0],
            "annotations": ["a", "b"],
        })
        pkg = _write_pkg(tmp_path, manifest, {
            "v001/emotions.parquet": _make_emotions_df(),
            "v001/shots.parquet": bad_df,
        })
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any(
            "end_seconds" in e and "start_seconds" in e
            for e in result.errors
        )

    def test_annotation_series_missing_end_seconds(self, tmp_path):
        manifest = _make_minimal_manifest()
        manifest["tracks"]["shots"] = {
            "type": "mava:AnnotationSeries",
            "description": "Shots",
            "columns": ["start_seconds", "end_seconds", "annotations"],
        }
        manifest["videos"][0]["files"]["shots"] = "v001/shots.parquet"
        bad_df = pd.DataFrame({
            "start_seconds": [0.0],
            "annotations": ["a"],
        })
        pkg = _write_pkg(tmp_path, manifest, {
            "v001/emotions.parquet": _make_emotions_df(),
            "v001/shots.parquet": bad_df,
        })
        result = validate_mediapkg(pkg)
        assert not result.valid

    def test_non_numeric_dimension(self, tmp_path):
        manifest = _make_minimal_manifest()
        bad_df = pd.DataFrame({
            "start_seconds": [0.0, 0.5],
            "angry": ["high", "low"],
        })
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": bad_df})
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

    def test_missing_sampling_interval_warns_in_strict(self, tmp_path):
        manifest = _make_minimal_manifest()
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg, strict=True)
        assert any("sampling_interval" in w for w in result.warnings)

    def test_missing_sampling_interval_ok_in_normal(self, tmp_path):
        manifest = _make_minimal_manifest()
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg, strict=False)
        assert not any("sampling_interval" in w for w in result.warnings)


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
        manifest = _make_minimal_manifest()
        manifest["videos"][0].update(video_fields)
        files = {"v001/emotions.parquet": _make_emotions_df(n=5)}
        if shots_end is not None:
            manifest["tracks"]["shots"] = {
                "type": "mava:AnnotationSeries",
                "description": "Shots",
                "columns": ["start_seconds", "end_seconds", "annotations"],
            }
            manifest["videos"][0]["files"]["shots"] = "v001/shots.parquet"
            files["v001/shots.parquet"] = pd.DataFrame({
                "start_seconds": [0.0],
                "end_seconds": [shots_end],
                "annotations": ["shot"],
            })
        pkg = _write_pkg(tmp_path, manifest, files)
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

    @pytest.mark.parametrize("duration", ["2.0", True, None])
    def test_skipped_when_duration_not_a_number(self, tmp_path, duration):
        result = self._validate(tmp_path, video_fields={"duration_seconds": duration},
                                shots_end=1000.0)
        assert not self._duration_warnings(result)

    def test_no_tolerance(self, tmp_path):
        # Even when fps is declared, anything past duration_seconds warns.
        result = self._validate(tmp_path,
                                video_fields={"duration_seconds": 2.0, "fps": 25},
                                shots_end=2.01)
        assert len(self._duration_warnings(result)) == 1


# ─────────────────────────────────────────────
# tool_data_model
# ─────────────────────────────────────────────


class TestToolDataModel:

    def _validate(self, tmp_path, tool_data_model):
        manifest = _make_minimal_manifest()
        manifest["tracks"]["emotions"]["tool_data_model"] = tool_data_model
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        return validate_mediapkg(pkg)

    def test_valid_tool_data_model(self, tmp_path):
        result = self._validate(tmp_path, {
            "tibava": {"model": "EmotionDataModel"},
            "other-tool": {},
        })
        assert result.valid, result.errors
        assert not any("tool_data_model" in w for w in result.warnings)

    @pytest.mark.parametrize("value", [
        ["tibava"],
        "tibava",
        42,
        None,
    ])
    def test_error_when_not_an_object(self, tmp_path, value):
        result = self._validate(tmp_path, value)
        assert not result.valid
        assert any("must be an object keyed by tool name" in e
                   for e in result.errors)

    def test_warning_when_empty(self, tmp_path):
        result = self._validate(tmp_path, {})
        assert result.valid
        assert any("'tool_data_model' is empty" in w for w in result.warnings)

    @pytest.mark.parametrize("name", ["", " ", "\t\n"])
    def test_error_on_blank_tool_name(self, tmp_path, name):
        result = self._validate(tmp_path, {name: {"model": "X"}})
        assert not result.valid
        assert any("empty tool name" in e for e in result.errors)

    @pytest.mark.parametrize("entry", ["EmotionDataModel", ["a"], 1, None])
    def test_error_when_entry_not_an_object(self, tmp_path, entry):
        result = self._validate(tmp_path, {"tibava": entry})
        assert not result.valid
        assert any("'tool_data_model['tibava']' must be an object" in e
                   for e in result.errors)

    def test_reports_each_bad_entry(self, tmp_path):
        result = self._validate(tmp_path, {
            "tibava": {"model": "ok"},
            " ": {},
            "other": "not an object",
        })
        tdm_errors = [e for e in result.errors if "tool_data_model" in e]
        assert len(tdm_errors) == 2
