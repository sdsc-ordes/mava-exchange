"""
Tests for validate_mediapkg (validate.py).

MAVA profile rules: SHACL shapes in spec/profiles, run with pyshacl.
General RO-Crate 1.2 rules: roc-validator, only with rocrate=True.
Parquet row checks: Python helpers, tested directly.
"""

import io
import json
import socket
import zipfile

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from mava_exchange import (
    AnnotationSeries,
    DimensionSpec,
    MediaPackageWriter,
    ObservationSeries,
)
from mava_exchange.validate import (
    ValidationResult,
    _check_columns,
    _check_dimensions,
    _check_intervals,
    _check_start_seconds,
    validate_mediapkg,
)

# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

EMOTIONS = ObservationSeries(
    "emotions", "Emotions", [DimensionSpec("angry", "Anger", "[0,1]")],
    sampling_interval=0.5, tool_data_model={"tibava": {"model": "SCALAR"}},
)
SHOTS = AnnotationSeries("shots", "Shots")
SIZES = AnnotationSeries("shot_sizes", "Sizes", parent="shots",
                         derived_from=["shots"], method="argmax")


def _interval_df(end=1.0):
    return pd.DataFrame({"start_seconds": [0.0], "end_seconds": [end], "annotations": ["a"]})


def _valid_pkg(tmp_path, duration=None, shots_end=1.0):
    pkg = tmp_path / "ok.mediapkg"
    with MediaPackageWriter(pkg, "Validation test", license="Test data") as w:
        w.add_video("v1", "https://example.org/v1.mp4", duration_seconds=duration)
        w.add_track("v1", EMOTIONS, pd.DataFrame({"start_seconds": [0.0, 0.5, 2.0],
                                                  "angry": [0.1, 0.2, 0.3]}))
        w.add_track("v1", SHOTS, _interval_df(shots_end))
        w.add_track("v1", SIZES, _interval_df(shots_end))
    return pkg


def _mutate(pkg, edit_metadata=None, replace_files=None):
    """Rewrite a package with edited metadata and/or replaced Parquet files."""
    out = pkg.with_name("mutated.mediapkg")
    with zipfile.ZipFile(pkg) as zin, zipfile.ZipFile(out, "w") as zout:
        md = json.loads(zin.read("ro-crate-metadata.json"))
        by_id = {e["@id"]: e for e in md["@graph"]}
        if edit_metadata:
            edit_metadata(md, by_id)
        for info in zin.infolist():
            if info.filename == "ro-crate-metadata.json":
                data = json.dumps(md)
            elif replace_files and info.filename in replace_files:
                buf = io.BytesIO()
                pq.write_table(pa.Table.from_pandas(replace_files[info.filename],
                                                    preserve_index=False), buf)
                data = buf.getvalue()
            else:
                data = zin.read(info)
            zout.writestr(info.filename, data)
    return out


def _errors(result, needle):
    return [e for e in result.errors if needle in e]


# ─────────────────────────────────────────────
# Parquet helpers (unit)
# ─────────────────────────────────────────────


class TestParquetHelpers:

    def test_columns_missing_is_error_extra_is_warning(self):
        r = ValidationResult()
        _check_columns("f", ["a", "x"], ["a", "b"], r)
        assert any("missing" in e for e in r.errors)
        assert any("unexpected" in w for w in r.warnings)

    def test_index_column_ignored(self):
        r = ValidationResult()
        _check_columns("f", ["a", "__index_level_0__"], ["a"], r)
        assert r.valid
        assert not r.warnings

    @pytest.mark.parametrize(("values", "needle"), [
        ([0.0, None], "null"), ([-0.5, 0.0], "negative"), ([1.0, 0.5], "ordered"),
    ])
    def test_start_seconds_errors(self, values, needle):
        r = ValidationResult()
        _check_start_seconds("f", pd.DataFrame({"start_seconds": values}), r)
        assert any(needle in e for e in r.errors)

    @pytest.mark.parametrize("end", [3.0, 5.0])
    def test_end_not_after_start(self, end):
        r = ValidationResult()
        _check_intervals("f", pd.DataFrame({"start_seconds": [5.0], "end_seconds": [end]}), r)
        assert not r.valid

    def test_dimension_range_and_type(self):
        r = ValidationResult()
        df = pd.DataFrame({"a": [0.5, 1.5], "b": ["x", "y"], "c": [0.1, None]})
        dims = [{"name": "a", "minValue": 0.0, "maxValue": 1.0}, {"name": "b"}, {"name": "c"}]
        _check_dimensions("f", df, dims, r)
        assert _errors(r, "'a' has values outside")
        assert _errors(r, "'b' is not numeric")
        assert any("null" in w for w in r.warnings)


# ─────────────────────────────────────────────
# Whole packages
# ─────────────────────────────────────────────


class TestPackages:

    def test_fixture_packages_valid(self, single_video_pkg, corpus_pkg):
        for pkg in (single_video_pkg, corpus_pkg):
            result = validate_mediapkg(pkg)
            assert result.valid, result.summary()

    def test_relations_and_tools_valid(self, tmp_path):
        result = validate_mediapkg(_valid_pkg(tmp_path))
        assert result.valid, result.summary()

    def test_missing_file(self, tmp_path):
        assert not validate_mediapkg(tmp_path / "nope.mediapkg").valid

    def test_not_a_zip(self, tmp_path):
        p = tmp_path / "x.mediapkg"
        p.write_text("not a zip")
        assert not validate_mediapkg(p).valid

    def test_missing_metadata(self, tmp_path):
        p = tmp_path / "x.mediapkg"
        with zipfile.ZipFile(p, "w") as zf:
            zf.writestr("manifest.json", "{}")
        assert _errors(validate_mediapkg(p), "ro-crate-metadata.json not found")

    @pytest.mark.parametrize("text", ["{not json", '{"a": NaN}'])
    def test_metadata_not_valid_json(self, tmp_path, text):
        p = tmp_path / "x.mediapkg"
        with zipfile.ZipFile(p, "w") as zf:
            zf.writestr("ro-crate-metadata.json", text)
        assert _errors(validate_mediapkg(p), "not valid JSON")


class TestProfileRules:
    """Each MAVA-profile MUST rule fires (via pyshacl)."""

    def _check(self, tmp_path, edit, needle):
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, needle), result.summary()

    def test_missing_end_seconds_column(self, tmp_path):
        def edit(md, by_id):
            s = by_id["v1/shots.parquet"]
            s["variableMeasured"] = [r for r in s["variableMeasured"]
                                     if not r["@id"].endswith("end_seconds")]
        self._check(tmp_path, edit, "MUST declare an end_seconds column")

    def test_dangling_parent(self, tmp_path):
        def edit(md, by_id):
            by_id["v1/shot_sizes.parquet"]["hasParent"] = "v1/missing.parquet"
        self._check(tmp_path, edit, "hasParent MUST reference one series File")

    def test_parent_cycle(self, tmp_path):
        def edit(md, by_id):
            by_id["v1/shots.parquet"]["hasParent"] = "v1/shot_sizes.parquet"
        self._check(tmp_path, edit, "MUST NOT contain a cycle")

    def test_derivation_without_method(self, tmp_path):
        def edit(md, by_id):
            del by_id["#create/v1/shot_sizes"]["derivationMethod"]
        self._check(tmp_path, edit, "MUST state mava:derivationMethod")

    def test_first_column_not_start_seconds(self, tmp_path):
        def edit(md, by_id):
            by_id["#v1/emotions/start_seconds"]["position"] = 7
        self._check(tmp_path, edit, "start_seconds as its first column")

    def test_tool_data_model_not_object(self, tmp_path):
        def edit(md, by_id):
            by_id["v1/emotions.parquet"]["toolDataModel"] = "[1, 2]"
        self._check(tmp_path, edit, "toolDataModel MUST be a string holding a JSON object")

    def test_missing_license(self, tmp_path):
        def edit(md, by_id):
            del by_id["./"]["license"]
        self._check(tmp_path, edit, "MUST have a license")

    def test_wrong_profile(self, tmp_path):
        def edit(md, by_id):
            by_id["./"]["conformsTo"] = {"@id": "https://example.org/other"}
        self._check(tmp_path, edit, "MUST conform to https://w3id.org/mava/profile/0.3")

    def test_bad_uuid(self, tmp_path):
        def edit(md, by_id):
            by_id["#package-id"]["value"] = "not-a-uuid"
        self._check(tmp_path, edit, "urn:uuid:<uuid>")

    def test_missing_sampling_interval_warns_only_in_strict(self, tmp_path):
        def edit(md, by_id):
            del by_id["v1/emotions.parquet"]["samplingInterval"]
        pkg = _mutate(_valid_pkg(tmp_path), edit)
        assert not validate_mediapkg(pkg).warnings
        strict = validate_mediapkg(pkg, strict=True)
        assert any("SHOULD declare samplingInterval" in w for w in strict.warnings)


class TestParquetRules:

    def test_unordered_start_seconds(self, tmp_path):
        bad = pd.DataFrame({"start_seconds": [1.0, 0.0], "angry": [0.1, 0.2]})
        pkg = _mutate(_valid_pkg(tmp_path), replace_files={"v1/emotions.parquet": bad})
        assert _errors(validate_mediapkg(pkg), "not ordered")

    def test_out_of_declared_range(self, tmp_path):
        bad = pd.DataFrame({"start_seconds": [0.0], "angry": [1.5]})
        pkg = _mutate(_valid_pkg(tmp_path), replace_files={"v1/emotions.parquet": bad})
        assert _errors(validate_mediapkg(pkg), "outside")

    def test_missing_declared_column(self, tmp_path):
        bad = pd.DataFrame({"start_seconds": [0.0], "annotations": ["a"]})
        pkg = _mutate(_valid_pkg(tmp_path), replace_files={"v1/shots.parquet": bad})
        assert _errors(validate_mediapkg(pkg), "missing columns: end_seconds")


class TestWithinDuration:

    def test_no_warning_within_duration(self, tmp_path):
        result = validate_mediapkg(_valid_pkg(tmp_path, duration=2.0, shots_end=2.0))
        assert result.valid
        assert not result.warnings

    def test_warns_past_duration(self, tmp_path):
        result = validate_mediapkg(_valid_pkg(tmp_path, duration=1.5, shots_end=1.0))
        assert result.valid
        assert any("past the video's duration" in w for w in result.warnings)


class TestRoCrateCheck:
    """General RO-Crate 1.2 rules run only with rocrate=True (roc-validator)."""

    def test_valid_package_passes_rocrate(self, tmp_path):
        result = validate_mediapkg(_valid_pkg(tmp_path), rocrate=True)
        assert result.valid, result.summary()

    def test_rocrate_rule_only_with_flag(self, tmp_path):
        def edit(md, by_id):
            del by_id["./"]["datePublished"]
        pkg = _mutate(_valid_pkg(tmp_path), edit)
        assert validate_mediapkg(pkg).valid
        result = validate_mediapkg(pkg, rocrate=True)
        assert _errors(result, "datePublished"), result.summary()


class TestFilesAndOffline:

    def test_missing_series_file(self, tmp_path):
        pkg = _valid_pkg(tmp_path)
        out = tmp_path / "missing.mediapkg"
        with zipfile.ZipFile(pkg) as zin, zipfile.ZipFile(out, "w") as zout:
            for info in zin.infolist():
                if info.filename != "v1/shots.parquet":
                    zout.writestr(info.filename, zin.read(info))
        assert _errors(validate_mediapkg(out), "v1/shots.parquet: series file listed")

    def test_no_network(self, tmp_path, monkeypatch):
        pkg = _valid_pkg(tmp_path)

        def refuse(*args, **kwargs):
            raise AssertionError("network access attempted")
        monkeypatch.setattr(socket, "getaddrinfo", refuse)
        assert validate_mediapkg(pkg).valid
        assert validate_mediapkg(pkg, rocrate=True).valid


class TestPositions:
    """Order is carried by `position`: required, 0..n-1, unique, no gaps."""

    def test_written_package_is_valid(self, tmp_path):
        result = validate_mediapkg(_valid_pkg(tmp_path))
        assert result.valid, result.summary()

    def test_missing_series_position(self, tmp_path):
        def edit(md, by_id):
            del by_id["v1/shots.parquet"]["position"]
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "A series MUST have exactly one integer position"), result.summary()

    def test_missing_video_position(self, tmp_path):
        def edit(md, by_id):
            del by_id["#v1"]["position"]
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "A VideoObject MUST have exactly one integer position"), result.summary()

    def test_duplicate_series_position(self, tmp_path):
        def edit(md, by_id):
            by_id["v1/shots.parquet"]["position"] = by_id["v1/emotions.parquet"]["position"]
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "Series positions MUST be 0, 1, ... n-1"), result.summary()

    def test_gap_in_series_positions(self, tmp_path):
        def edit(md, by_id):
            by_id["v1/shot_sizes.parquet"]["position"] = 7
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "Series positions MUST be 0, 1, ... n-1"), result.summary()

    def test_gap_in_video_positions(self, tmp_path):
        def edit(md, by_id):
            by_id["#v1"]["position"] = 1
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "Video positions MUST be 0, 1, ... n-1"), result.summary()

    def test_gap_in_column_positions(self, tmp_path):
        def edit(md, by_id):
            by_id["#v1/emotions/angry"]["position"] = 5
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "Column positions MUST be 0, 1, ... n-1"), result.summary()


class TestLayout:
    """The JSON layout the profile reads; SHACL alone cannot see these."""

    def test_other_key_for_the_same_property(self, tmp_path):
        def edit(md, by_id):
            by_id["#v1"]["path"] = by_id["#v1"].pop("contentUrl")
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "key 'path': use 'contentUrl'"), result.summary()

    def test_compact_iri_instead_of_term(self, tmp_path):
        def edit(md, by_id):
            by_id["v1/emotions.parquet"]["mava:samplingInterval"] = (
                by_id["v1/emotions.parquet"].pop("samplingInterval"))
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "key 'mava:samplingInterval': use the term 'samplingInterval'"), \
            result.summary()

    def test_unknown_key_would_be_dropped(self, tmp_path):
        def edit(md, by_id):
            by_id["#v1"]["colour"] = "blue"
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "key 'colour' is not a term of the context"), result.summary()

    def test_value_object_instead_of_integer_is_reported_not_crashed_on(self, tmp_path):
        xsd_integer = "http://www.w3.org/2001/XMLSchema#integer"

        def edit(md, by_id):
            for e in md["@graph"]:
                if "position" in e:
                    e["position"] = {"@value": str(e["position"]), "@type": xsd_integer}
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "'position' MUST be a JSON integer"), result.summary()

    def test_number_as_string(self, tmp_path):
        def edit(md, by_id):
            by_id["v1/emotions.parquet"]["samplingInterval"] = "0.5"
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "'samplingInterval' MUST be a JSON number"), result.summary()

    def test_other_context(self, tmp_path):
        def edit(md, by_id):
            md["@context"] = md["@context"][0]
        result = validate_mediapkg(_mutate(_valid_pkg(tmp_path), edit))
        assert _errors(result, "@context: MUST be the RO-Crate 1.2 context"), result.summary()
