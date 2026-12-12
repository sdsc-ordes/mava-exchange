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

from mava_exchange._spec import load_context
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


PKG = "urn:uuid:00000000-0000-4000-8000-000000000001"


def _col(name, prop, datatype="xsd:double", **extra) -> dict:
    return {"name": name, "property": prop, "datatype": datatype, **extra}


def _emotions_series() -> dict:
    return {
        "id": f"{PKG}#v001/emotions",
        "type": "ObservationSeries",
        "name": "emotions",
        "description": "Emotion scores",
        "file": "v001/emotions.parquet",
        "columns": [
            _col("start_seconds", "mava:atTime"),
            _col("angry", "mava:numericValue", type="Dimension",
                 description="Anger", range="[0,1]"),
        ],
    }


def _shots_series() -> dict:
    return {
        "id": f"{PKG}#v001/shots",
        "type": "AnnotationSeries",
        "name": "shots",
        "description": "Shots",
        "file": "v001/shots.parquet",
        "columns": [
            _col("start_seconds", "mava:startTime"),
            _col("end_seconds", "mava:endTime"),
            _col("annotations", "mava:stringValue", "xsd:string"),
        ],
    }


def _make_minimal_manifest() -> dict:
    """A minimal valid manifest: one video with one ObservationSeries."""
    return {
        "@context": load_context(),
        "id": PKG,
        "type": "MediaPackage",
        "formatVersion": "0.3",
        "created": "2025-08-12T10:00:00+00:00",
        "videos": [
            {
                "id": f"{PKG}#v001",
                "type": "Video",
                "src": "https://example.org/v.mp4",
                "series": [_emotions_series()],
            },
        ],
    }


def _series(manifest: dict, name: str) -> dict:
    return next(s for s in manifest["videos"][0]["series"] if s["name"] == name)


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
        zf.writestr("manifest.jsonld", json.dumps(manifest))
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
        _check_observation_series("f.parquet", df, ["angry"], result)
        assert result.valid

    def test_error_on_non_numeric_dimension(self):
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [0.0], "angry": ["high"]})
        _check_observation_series("f.parquet", df, ["angry"], result)
        assert not result.valid
        assert any("not numeric" in e for e in result.errors)

    def test_warning_on_null_dimension_values(self):
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [0.0, 0.5], "angry": [0.5, None]})
        _check_observation_series("f.parquet", df, ["angry"], result)
        assert result.valid  # nulls are warnings, not errors
        assert any("null" in w for w in result.warnings)

    def test_skips_dimension_not_in_df(self):
        """Missing dimension column is caught by _check_columns, not here."""
        result = ValidationResult()
        df = pd.DataFrame({"start_seconds": [0.0]})
        _check_observation_series("f.parquet", df, ["angry"], result)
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

    def test_minimal_manifest_valid(self, tmp_path):
        pkg = _write_pkg(tmp_path, _make_minimal_manifest(),
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg)
        assert result.valid, result.summary()
        assert not result.warnings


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
        assert any("manifest.jsonld" in e for e in result.errors)

    def test_format_0_2_package_is_rejected_with_hint(self, tmp_path):
        pkg = tmp_path / "old.mediapkg"
        with zipfile.ZipFile(pkg, "w") as zf:
            zf.writestr("manifest.json", "{}")
        result = validate_mediapkg(pkg)
        assert any("0.2 packages are not supported" in e for e in result.errors)


# ─────────────────────────────────────────────
# Manifest errors (JSON, context, shape, SHACL)
# ─────────────────────────────────────────────


def _errors_for(tmp_path, mutate, files=None) -> list[str]:
    manifest = _make_minimal_manifest()
    mutate(manifest)
    if files is None:
        files = {"v001/emotions.parquet": _make_emotions_df()}
    result = validate_mediapkg(_write_pkg(tmp_path, manifest, files))
    assert not result.valid
    return result.errors


class TestManifestErrors:

    @pytest.mark.parametrize("manifest_text", [
        '{"formatVersion": NaN}',     # json.loads accepts this; valid JSON does not
        '{"formatVersion": "0.3",',   # malformed
    ])
    def test_manifest_not_valid_json(self, tmp_path, manifest_text):
        pkg = tmp_path / "bad_json.mediapkg"
        with zipfile.ZipFile(pkg, "w") as zf:
            zf.writestr("manifest.jsonld", manifest_text)
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("not valid JSON" in e for e in result.errors)

    @pytest.mark.parametrize("context", [
        "https://example.org/remote-context.jsonld",  # would be fetched
        {"mava": "https://w3id.org/mava/ontology#"},
    ])
    def test_non_canonical_context_rejected(self, tmp_path, context):
        errors = _errors_for(tmp_path, lambda m: m.update({"@context": context}))
        assert any("canonical inline context" in e for e in errors)

    def test_missing_version(self, tmp_path):
        errors = _errors_for(tmp_path, lambda m: m.pop("formatVersion"))
        assert any("formatVersion" in e for e in errors)

    def test_unknown_version(self, tmp_path):
        errors = _errors_for(tmp_path, lambda m: m.update(formatVersion="0.2"))
        assert any("formatVersion" in e and "'0.2'" in e for e in errors)

    def test_bad_created(self, tmp_path):
        errors = _errors_for(tmp_path, lambda m: m.update(created="yesterday"))
        assert any("created must be" in e for e in errors)

    def test_missing_videos(self, tmp_path):
        errors = _errors_for(tmp_path, lambda m: m.pop("videos"))
        assert any("manifest shape" in e for e in errors)

    def test_empty_videos_array(self, tmp_path):
        errors = _errors_for(tmp_path, lambda m: m.update(videos=[]), files={})
        assert any("at least one Video" in e for e in errors)

    def test_missing_columns(self, tmp_path):
        errors = _errors_for(
            tmp_path, lambda m: _series(m, "emotions").pop("columns"))
        assert any("manifest shape" in e for e in errors)

    def test_duplicate_video_ids_merge_and_fail(self, tmp_path):
        def dup(m):
            m["videos"].append({
                "id": f"{PKG}#v001", "type": "Video",
                "src": "https://example.org/v2.mp4", "series": [],
            })
        errors = _errors_for(tmp_path, dup)
        assert any("v001: src is required: exactly one string" in e for e in errors)

    def test_video_id_not_under_package(self, tmp_path):
        errors = _errors_for(
            tmp_path, lambda m: m["videos"][0].update(id="urn:uuid:other#v001"))
        assert any("Video id must be" in e for e in errors)

    def test_series_id_not_matching_name(self, tmp_path):
        errors = _errors_for(
            tmp_path, lambda m: _series(m, "emotions").update(id=f"{PKG}#v001/x"))
        assert any("Series id must be" in e for e in errors)

    def test_file_missing_from_archive(self, tmp_path):
        errors = _errors_for(tmp_path, lambda m: None, files={})
        assert any("not found in archive" in e for e in errors)

    def test_dangling_parent(self, tmp_path):
        errors = _errors_for(
            tmp_path,
            lambda m: _series(m, "emotions").update(parent=f"{PKG}#v001/nope"))
        assert any("v001/emotions: parent must reference one existing series"
                   in e for e in errors)

    def test_derived_from_without_method(self, tmp_path):
        def mutate(m):
            m["videos"][0]["series"].append(_shots_series())
            _series(m, "emotions")["derivedFrom"] = [f"{PKG}#v001/shots"]
        files = {"v001/emotions.parquet": _make_emotions_df(),
                 "v001/shots.parquet": _make_shots_df()}
        errors = _errors_for(tmp_path, mutate, files)
        assert any("method is required" in e for e in errors)

    def test_observation_series_without_dimensions(self, tmp_path):
        errors = _errors_for(
            tmp_path, lambda m: _series(m, "emotions")["columns"].pop())
        assert any("at least one Dimension" in e for e in errors)

    def test_non_dimension_column_in_observation_series(self, tmp_path):
        errors = _errors_for(
            tmp_path,
            lambda m: _series(m, "emotions")["columns"][1].pop("type"))
        assert any("column 'angry' must be a Dimension" in e for e in errors)

    def test_first_column_must_be_start_seconds(self, tmp_path):
        errors = _errors_for(
            tmp_path,
            lambda m: _series(m, "emotions")["columns"].reverse())
        assert any("first column must be start_seconds" in e for e in errors)

    def test_annotation_series_missing_end_seconds_column(self, tmp_path):
        def mutate(m):
            shots = _shots_series()
            del shots["columns"][1]
            m["videos"][0]["series"].append(shots)
        files = {"v001/emotions.parquet": _make_emotions_df(),
                 "v001/shots.parquet": _make_shots_df()}
        errors = _errors_for(tmp_path, mutate, files)
        assert any("v001/shots: missing column end_seconds" in e for e in errors)

    def test_bad_column_datatype(self, tmp_path):
        errors = _errors_for(
            tmp_path,
            lambda m: _series(m, "emotions")["columns"][1].update(datatype="xsd:float"))
        assert any("v001/emotions column 'angry'" in e for e in errors)

    def test_unknown_series_type(self, tmp_path):
        errors = _errors_for(
            tmp_path, lambda m: _series(m, "emotions").update(type="UnknownType"))
        assert any("one of the four series types" in e for e in errors)


# ─────────────────────────────────────────────
# Parquet data errors
# ─────────────────────────────────────────────


def _make_shots_df(start=(0.0,), end=(1.0,)) -> pd.DataFrame:
    return pd.DataFrame({
        "start_seconds": list(start),
        "end_seconds": list(end),
        "annotations": ["shot"] * len(start),
    })


def _with_shots(shots_df: pd.DataFrame, manifest: dict | None = None):
    manifest = manifest or _make_minimal_manifest()
    manifest["videos"][0]["series"].append(_shots_series())
    files = {
        "v001/emotions.parquet": _make_emotions_df(),
        "v001/shots.parquet": shots_df,
    }
    return manifest, files


class TestParquetErrors:

    def test_missing_start_seconds_column(self, tmp_path):
        bad_df = pd.DataFrame({"angry": [0.1, 0.2]})
        pkg = _write_pkg(tmp_path, _make_minimal_manifest(),
                         {"v001/emotions.parquet": bad_df})
        assert not validate_mediapkg(pkg).valid

    def test_missing_declared_column(self, tmp_path):
        bad_df = pd.DataFrame({"start_seconds": [0.0, 0.5]})
        pkg = _write_pkg(tmp_path, _make_minimal_manifest(),
                         {"v001/emotions.parquet": bad_df})
        assert not validate_mediapkg(pkg).valid

    def test_negative_start_seconds(self, tmp_path):
        bad_df = pd.DataFrame({
            "start_seconds": [-1.0, 0.0, 0.5],
            "angry": [0.1, 0.2, 0.3],
        })
        pkg = _write_pkg(tmp_path, _make_minimal_manifest(),
                         {"v001/emotions.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("negative" in e for e in result.errors)

    def test_unordered_start_seconds(self, tmp_path):
        pkg = _write_pkg(tmp_path, _make_minimal_manifest(),
                         {"v001/emotions.parquet": _make_emotions_df(ordered=False)})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("ordered" in e for e in result.errors)

    def test_annotation_series_end_before_start(self, tmp_path):
        manifest, files = _with_shots(_make_shots_df((5.0, 10.0), (3.0, 15.0)))
        result = validate_mediapkg(_write_pkg(tmp_path, manifest, files))
        assert not result.valid
        assert any("end_seconds" in e and "start_seconds" in e
                   for e in result.errors)

    def test_annotation_series_missing_end_seconds(self, tmp_path):
        bad_df = pd.DataFrame({"start_seconds": [0.0], "annotations": ["a"]})
        manifest, files = _with_shots(bad_df)
        result = validate_mediapkg(_write_pkg(tmp_path, manifest, files))
        assert not result.valid

    def test_non_numeric_dimension(self, tmp_path):
        bad_df = pd.DataFrame({
            "start_seconds": [0.0, 0.5],
            "angry": ["high", "low"],
        })
        pkg = _write_pkg(tmp_path, _make_minimal_manifest(),
                         {"v001/emotions.parquet": bad_df})
        result = validate_mediapkg(pkg)
        assert not result.valid
        assert any("not numeric" in e for e in result.errors)


# ─────────────────────────────────────────────
# Strict mode
# ─────────────────────────────────────────────


class TestStrictMode:

    def test_missing_sampling_interval_warns_in_strict(self, tmp_path):
        pkg = _write_pkg(tmp_path, _make_minimal_manifest(),
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg, strict=True)
        assert any("samplingInterval" in w for w in result.warnings)

    def test_missing_sampling_interval_ok_in_normal(self, tmp_path):
        pkg = _write_pkg(tmp_path, _make_minimal_manifest(),
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg, strict=False)
        assert not any("samplingInterval" in w for w in result.warnings)

    def test_missing_description_warns(self, tmp_path):
        manifest = _make_minimal_manifest()
        del _series(manifest, "emotions")["description"]
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        result = validate_mediapkg(pkg)
        assert result.valid
        assert any("v001/emotions: missing description" in w for w in result.warnings)


# ─────────────────────────────────────────────
# Track times vs. video durationSeconds
# ─────────────────────────────────────────────


class TestWithinDuration:
    """Warn when a track's times run past the video's durationSeconds."""

    PAST_DURATION = "past the video's duration_seconds"

    def _validate(self, tmp_path, *, video_fields, shots_end=None, strict=False):
        manifest = _make_minimal_manifest()
        manifest["videos"][0].update(video_fields)
        files = {"v001/emotions.parquet": _make_emotions_df(n=5)}
        if shots_end is not None:
            manifest, files = _with_shots(_make_shots_df(end=(shots_end,)), manifest)
            files["v001/emotions.parquet"] = _make_emotions_df(n=5)
        pkg = _write_pkg(tmp_path, manifest, files)
        return validate_mediapkg(pkg, strict=strict)

    def _duration_warnings(self, result):
        return [w for w in result.warnings if self.PAST_DURATION in w]

    def test_no_warning_within_duration(self, tmp_path):
        result = self._validate(tmp_path, video_fields={"durationSeconds": 2.0},
                                shots_end=2.0)
        assert result.valid
        assert not self._duration_warnings(result)

    def test_warns_when_end_seconds_past_duration(self, tmp_path):
        result = self._validate(tmp_path, video_fields={"durationSeconds": 2.0},
                                shots_end=2.5)
        assert result.valid
        warnings = self._duration_warnings(result)
        assert len(warnings) == 1
        assert "v001/shots.parquet" in warnings[0]
        assert "'end_seconds' runs to 2.5 s" in warnings[0]

    def test_warns_when_start_seconds_past_duration(self, tmp_path):
        result = self._validate(tmp_path, video_fields={"durationSeconds": 1.5})
        assert result.valid
        warnings = self._duration_warnings(result)
        assert len(warnings) == 1
        assert "v001/emotions.parquet" in warnings[0]
        assert "'start_seconds' runs to 2 s" in warnings[0]

    def test_skipped_without_duration(self, tmp_path):
        result = self._validate(tmp_path, video_fields={}, shots_end=1000.0)
        assert not self._duration_warnings(result)

    @pytest.mark.parametrize("duration", ["abc", -1.0])
    def test_duration_must_be_positive_double(self, tmp_path, duration):
        result = self._validate(tmp_path, video_fields={"durationSeconds": duration})
        assert any("durationSeconds must be" in e for e in result.errors)

    @pytest.mark.parametrize("duration", ["2.0", True])
    def test_known_gap_coerced_json_types_pass_shacl(self, tmp_path, duration):
        # The context coerces durationSeconds to xsd:double, so the JSON
        # string "2.0" is a valid double in RDF; rdflib also lets a JSON
        # boolean through. A plain-JSON reader still sees a string/bool.
        result = self._validate(tmp_path, video_fields={"durationSeconds": duration})
        assert result.valid

    def test_no_tolerance(self, tmp_path):
        result = self._validate(tmp_path,
                                video_fields={"durationSeconds": 2.0, "fps": 25.0},
                                shots_end=2.01)
        assert len(self._duration_warnings(result)) == 1


# ─────────────────────────────────────────────
# tools (tool data model)
# ─────────────────────────────────────────────


class TestToolDataModel:

    def _validate(self, tmp_path, tools):
        manifest = _make_minimal_manifest()
        _series(manifest, "emotions")["tools"] = tools
        pkg = _write_pkg(tmp_path, manifest,
                         {"v001/emotions.parquet": _make_emotions_df()})
        return validate_mediapkg(pkg)

    def test_valid_tools(self, tmp_path):
        result = self._validate(tmp_path, [
            {"tool": "tibava", "metadata": {"model": "EmotionDataModel"}},
            {"tool": "other-tool", "metadata": {}},
        ])
        assert result.valid, result.summary()

    @pytest.mark.parametrize("name", ["", " ", "\t\n"])
    def test_error_on_blank_tool_name(self, tmp_path, name):
        result = self._validate(tmp_path, [{"tool": name, "metadata": {}}])
        assert any("v001/emotions: Each tools entry" in e for e in result.errors)

    @pytest.mark.parametrize("metadata", ["EmotionDataModel", ["a"], 1])
    def test_error_when_metadata_not_an_object(self, tmp_path, metadata):
        result = self._validate(tmp_path, [{"tool": "tibava", "metadata": metadata}])
        assert not result.valid

    def test_error_when_tools_not_objects(self, tmp_path):
        result = self._validate(tmp_path, ["tibava"])
        assert not result.valid

    def test_duplicate_tool_name(self, tmp_path):
        result = self._validate(tmp_path, [
            {"tool": "tibava", "metadata": {"a": 1}},
            {"tool": "tibava", "metadata": {"b": 2}},
        ])
        assert any("Tool name 'tibava' appears more than once" in e
                   for e in result.errors)


def test_nested_context_is_refused_without_fetching(tmp_path):
    manifest = _make_minimal_manifest()
    _series(manifest, "emotions")["@context"] = "https://example.invalid/ctx.jsonld"
    pkg = _write_pkg(tmp_path, manifest, {"v001/emotions.parquet": _make_emotions_df()})
    result = validate_mediapkg(pkg)
    assert any("only allowed at the top" in e for e in result.errors)
