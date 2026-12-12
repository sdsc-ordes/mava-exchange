"""
Validate .mediapkg archives against the MAVA specification.

The manifest (``manifest.jsonld``) is checked in three steps:

1. it is JSON, and its ``@context`` is exactly the canonical inline context
   (so parsing never fetches anything);
2. its JSON has the fixed nested shape that readers navigate;
3. its RDF graph conforms to the SHACL shapes in ``spec/mava.shacl.ttl``
   (run with pyshacl).

Parquet files are then checked row by row in Python.
See spec/SPEC.md for the full specification.
"""

import io
import json
import zipfile
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any, TypeGuard

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from pyshacl import validate as shacl_validate
from rdflib import RDF, BNode, Graph, Namespace, URIRef
from rdflib.namespace import CSVW, SH

from ._spec import load_context, load_shapes_text
from .rdf import manifest_graph
from .writer import MANIFEST_NAME, MAVA

MAVA_NS = Namespace(MAVA)

# Fixed geometry columns of a RegionSeries — always normalized to [0,1] of the
# frame. det_score is also always in [0,1].
REGION_GEOMETRY_COLS = ("x", "y", "w", "h")

@dataclass
class ValidationResult:
    """
    Result of package validation.

    Collects errors and warnings during validation.
    """
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checks: int = 0

    def error(self, msg: str) -> None:
        """Record a validation error."""
        self.errors.append(f"  ✗ {msg}")
        self.checks += 1

    def warning(self, msg: str) -> None:
        """Record a validation warning."""
        self.warnings.append(f"  ⚠ {msg}")
        self.checks += 1

    def ok(self) -> None:
        """Record a passed check."""
        self.checks += 1

    @property
    def valid(self) -> bool:
        """True if no errors were found."""
        return len(self.errors) == 0

    def summary(self) -> str:
        """
        Format validation results as a string.

        Returns
        -------
        str
            Human-readable summary with errors, warnings, and counts

        Example
        -------

            >>> print(result.summary())
            Errors:
               ✗ start_seconds has negative values
               ✗ INVALID  —  42 checks, 1 errors, 0 warnings
        """
        lines = []
        if self.errors:
            lines.append("\nErrors:")
            lines.extend(self.errors)
        if self.warnings:
            lines.append("\nWarnings:")
            lines.extend(self.warnings)
        status = "✓ VALID" if self.valid else "✗ INVALID"
        lines.append(
            f"\n{status}  —  "
            f"{self.checks} checks, "
            f"{len(self.errors)} errors, "
            f"{len(self.warnings)} warnings"
        )
        return "\n".join(lines)




# ─────────────────────────────────────────────
# Manifest checks
# ─────────────────────────────────────────────


def _check_json_shape(manifest: Any, result: ValidationResult) -> bool:
    """Check the fixed nested JSON shape readers rely on.

    SHACL sees only the graph; the same graph could be written in another
    JSON-LD shape that a plain-JSON reader cannot navigate. Returns False
    when the shape is broken badly enough to stop validation.
    """
    def is_list_of_dicts(value: Any) -> bool:
        return isinstance(value, list) and all(isinstance(v, dict) for v in value)

    problems = []
    if not isinstance(manifest, dict) or not isinstance(manifest.get("id"), str):
        problems.append("top level must be an object with a string 'id'")
    elif not is_list_of_dicts(manifest.get("videos")):
        problems.append("'videos' must be a list of objects")
    else:
        for video in manifest["videos"]:
            if not isinstance(video.get("id"), str):
                problems.append("every video needs a string 'id'")
            if not is_list_of_dicts(video.get("series", [])):
                problems.append(f"video {video.get('id')}: 'series' must be a list of objects")
                continue
            for s in video.get("series", []):
                if not (isinstance(s.get("name"), str) and isinstance(s.get("file"), str)
                        and is_list_of_dicts(s.get("columns"))):
                    problems.append(
                        f"series {s.get('id')}: needs string 'name' and 'file' "
                        "and a list of column objects"
                    )
    for p in problems:
        result.error(f"manifest shape: {p}")
    if not problems:
        result.ok()
    return not problems


@cache
def _shapes_graph() -> Graph:
    return Graph().parse(data=load_shapes_text(), format="turtle")


def _label(g: Graph, node: Any, pkg: str) -> str:
    """Human-readable name for a SHACL focus node or value."""
    if isinstance(node, BNode):
        cell = g.value(predicate=RDF.first, object=node)
        if cell is not None:  # a column node inside the columns list
            while (prev := g.value(predicate=RDF.rest, object=cell)) is not None:
                cell = prev
            series = g.value(predicate=MAVA_NS.hasColumn, object=cell)
            return f"{_label(g, series, pkg)} column '{g.value(node, CSVW.name)}'"
        series = g.value(predicate=MAVA_NS.hasToolDataModel, object=node)
        if series is not None:
            return f"{_label(g, series, pkg)} tool"
        return "(blank node)"
    if isinstance(node, URIRef):
        s = str(node)
        return s.removeprefix(f"{pkg}#") or s
    return repr(str(node))


def _check_shacl(manifest: dict, result: ValidationResult, strict: bool) -> None:
    """Run the SHACL shapes and record each result as error/warning."""
    try:
        g = manifest_graph(manifest)
    except Exception as err:  # noqa: BLE001 (rdflib raises many types)
        result.error(f"manifest is not valid JSON-LD: {err}")
        return
    conforms, report, _ = shacl_validate(g, shacl_graph=_shapes_graph(),
                                         allow_warnings=True, allow_infos=True)
    pkg = str(manifest.get("id", ""))
    lines: list[tuple[str, str]] = []
    for r in report.subjects(RDF.type, SH.ValidationResult):
        severity = report.value(r, SH.resultSeverity)
        focus = _label(g, report.value(r, SH.focusNode), pkg)
        msg = str(report.value(r, SH.resultMessage) or "constraint violated")
        value = report.value(r, SH.value)
        if value is not None and not isinstance(value, BNode):
            msg += f" (value: {_label(g, value, pkg)})"
        lines.append((str(severity), f"{focus}: {msg}"))
    for severity, line in sorted(lines):
        if severity == str(SH.Violation):
            result.error(line)
        elif severity == str(SH.Warning) or strict:
            result.warning(line)
    if conforms:
        result.ok()


def _validate_manifest(manifest: Any, result: ValidationResult, strict: bool) -> bool:
    """Validate the manifest; False when Parquet checks cannot run."""
    if not isinstance(manifest, dict) or manifest.get("@context") != load_context():
        result.error(
            "manifest '@context' must be the canonical inline context "
            "(spec/mava.context.jsonld), copied verbatim"
        )
        return False
    result.ok()
    if not _check_json_shape(manifest, result):
        return False
    _check_shacl(manifest, result, strict)
    return True

# ─────────────────────────────────────────────
# Parquet checks
# ─────────────────────────────────────────────


def _check_columns(path: str, actual_cols: set[str], declared_cols: set[str], result: ValidationResult) -> None:
    """Check Parquet columns match manifest declaration."""
    missing = declared_cols - actual_cols
    extra = actual_cols - declared_cols - {"__index_level_0__"}
    if missing:
        result.error(f"{path}: missing columns: {', '.join(sorted(missing))}")
    else:
        result.ok()
    if extra:
        result.warning(f"{path}: unexpected columns: {', '.join(sorted(extra))}")


def _check_start_seconds(path: str, df: pd.DataFrame, result: ValidationResult) -> None:
    """Check start_seconds is non-null, non-negative, and sorted."""
    if "start_seconds" not in df.columns:
        result.error(f"{path}: missing required column 'start_seconds'")
        return

    if df["start_seconds"].isna().any():
        result.error(f"{path}: 'start_seconds' has null values")
    else:
        result.ok()

    if (df["start_seconds"] < 0).any():
        result.error(f"{path}: 'start_seconds' has negative values")
    else:
        result.ok()

    if not df["start_seconds"].is_monotonic_increasing:
        result.error(f"{path}: rows not ordered by 'start_seconds'")
    else:
        result.ok()


def _check_annotation_series(path: str, df: pd.DataFrame, result: ValidationResult) -> None:
    """Check AnnotationSeries has valid end_seconds."""
    if "end_seconds" not in df.columns:
        result.error(f"{path}: AnnotationSeries missing 'end_seconds'")
        return
    result.ok()

    if df["end_seconds"].isna().any():
        result.error(f"{path}: 'end_seconds' has null values")
    else:
        result.ok()

    if "start_seconds" in df.columns:
        bad = (df["end_seconds"] <= df["start_seconds"]).sum()
        if bad:
            result.error(f"{path}: {bad} row(s) where end_seconds <= start_seconds")
        else:
            result.ok()


def _check_annotation_list_series(path: str, df: pd.DataFrame, result: ValidationResult) -> None:
    """Check AnnotationListSeries has list-valued annotations."""
    _check_annotation_series(path, df, result)

    if "annotations" not in df.columns:
        result.error(f"{path}: AnnotationListSeries missing 'annotations'")
        return
    result.ok()

    col = df["annotations"]

    for val in col.dropna():
        if not isinstance(val, (list, np.ndarray)):
            result.error(
                f"{path}: 'annotations' column must contain lists, not strings. "
                "Use AnnotationSeries for string-valued annotations."
            )
            return
    result.ok()

    for idx, val in enumerate(col):
        if val is None or (isinstance(val, float) and pd.isna(val)):
            continue
        if not all(isinstance(item, str) for item in val):
            result.error(f"{path}: row {idx} annotations list contains non-string values")
            break
    else:
        result.ok()


def _check_observation_series(path: str, df: pd.DataFrame, dims: list[str], result: ValidationResult) -> None:
    """Check ObservationSeries has numeric dimensions."""
    for dim_name in dims:
        if dim_name not in df.columns:
            continue
        col = df[dim_name]
        if not pd.api.types.is_numeric_dtype(col):
            result.error(f"{path}: dimension '{dim_name}' is not numeric (dtype: {col.dtype})")
        else:
            result.ok()

        null_count = col.isna().sum()
        if null_count:
            result.warning(f"{path}: dimension '{dim_name}' has {null_count} null value(s)")
        else:
            result.ok()


def _check_unit_range(path: str, name: str, col: pd.Series, result: ValidationResult) -> None:
    """Check a numeric column's non-null values lie within [0,1]."""
    valid = col.dropna()
    if ((valid < 0) | (valid > 1)).any():
        result.error(f"{path}: '{name}' has values outside [0,1]")
    else:
        result.ok()


def _check_region_series(path: str, df: pd.DataFrame, dims: list[str], result: ValidationResult) -> None:
    """Check RegionSeries geometry/score dimensions are numeric and in range.

    Geometry columns (x, y, w, h) are normalized to [0,1] of the frame, and
    det_score is a confidence in [0,1]; both are range-checked.
    """
    for dim_name in dims:
        if dim_name not in df.columns:
            continue
        col = df[dim_name]
        if not pd.api.types.is_numeric_dtype(col):
            result.error(f"{path}: dimension '{dim_name}' is not numeric (dtype: {col.dtype})")
            continue
        result.ok()

        if dim_name == "det_score" or dim_name in REGION_GEOMETRY_COLS:
            _check_unit_range(path, dim_name, col, result)


def _is_number(value: object) -> TypeGuard[int | float]:
    """True for int/float JSON values, excluding booleans."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_within_duration(path: str, df: pd.DataFrame, video: dict, result: ValidationResult) -> None:
    """Warn when a track's times run past the video's declared duration.

    Compares the latest moment the track describes — the largest
    ``end_seconds``, or the largest ``start_seconds`` for tracks without
    ``end_seconds`` — with ``duration_seconds``, without tolerance. Skipped
    when the video declares no ``duration_seconds``.
    """
    duration = video.get("durationSeconds")
    if not _is_number(duration):
        return

    time_col = "end_seconds" if "end_seconds" in df.columns else "start_seconds"
    if time_col not in df.columns:
        return
    times = pd.to_numeric(df[time_col], errors="coerce")
    if times.isna().all():
        return
    latest = float(times.max())

    if latest > duration:
        result.warning(
            f"{path}: '{time_col}' runs to {latest:g} s, past the video's "
            f"duration_seconds ({duration:g} s)"
        )
    else:
        result.ok()


def _validate_parquet(
    zf: zipfile.ZipFile, path: str, series: dict, video: dict, result: ValidationResult
) -> None:
    """Validate a Parquet file against its track definition."""
    print(f"  {path}...")

    buf = io.BytesIO(zf.read(path))
    pf = pq.ParquetFile(buf)
    actual_cols = set(pf.schema_arrow.names)
    declared_cols = {c.get("name") for c in series["columns"]}
    dims = [c.get("name") for c in series["columns"] if c.get("type") == "Dimension"]
    track_type = series.get("type", "")

    _check_columns(path, actual_cols, declared_cols, result)

    df = pf.read().to_pandas()
    if len(df) == 0:
        result.warning(f"{path}: 0 rows")
        return

    _check_start_seconds(path, df, result)
    _check_within_duration(path, df, video, result)

    if track_type == "AnnotationSeries":
        _check_annotation_series(path, df, result)

    if track_type == "AnnotationListSeries":
        _check_annotation_list_series(path, df, result)

    if track_type == "ObservationSeries":
        _check_observation_series(path, df, dims, result)

    if track_type == "RegionSeries":
        _check_region_series(path, df, dims, result)




def _reject_non_json_constant(token: str) -> None:
    """Reject non-standard JSON constants (NaN, Infinity, -Infinity)."""
    raise ValueError(f"non-standard JSON constant {token!r} is not allowed")


# ─────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────


def validate_mediapkg(pkg_path: str | Path, strict: bool = False) -> ValidationResult:
    """
    Validate a .mediapkg archive.

    Parameters
    ----------
    pkg_path : str or Path
        Path to the .mediapkg file
    strict : bool, optional
        If True, also report informational SHACL results (recommended but
        optional fields) as warnings

    Returns
    -------
    ValidationResult
        Check result.valid for pass/fail.
    """
    result = ValidationResult()

    print(f"\n{'═' * 60}")
    print(f"  Validating: {pkg_path}")
    print("═" * 60)

    pkg_path = Path(pkg_path)

    if not pkg_path.exists():
        result.error(f"File not found: {pkg_path}")
        return result

    if not zipfile.is_zipfile(pkg_path):
        result.error(f"Not a valid ZIP archive: {pkg_path}")
        return result

    with zipfile.ZipFile(pkg_path, "r") as zf:
        zip_names = set(zf.namelist())

        if MANIFEST_NAME not in zip_names:
            hint = (" (found manifest.json: format 0.2 packages are not supported)"
                    if "manifest.json" in zip_names else "")
            result.error(f"{MANIFEST_NAME} not found at root of archive{hint}")
            return result
        result.ok()

        try:
            manifest = json.loads(zf.read(MANIFEST_NAME),
                                  parse_constant=_reject_non_json_constant)
        except ValueError as err:
            result.error(f"{MANIFEST_NAME} is not valid JSON: {err}")
            return result
        result.ok()

        print("\nManifest (SHACL)...")
        if not _validate_manifest(manifest, result, strict):
            return result

        print("\nParquet files:")
        seen: set[str] = set()
        for video in manifest["videos"]:
            for series in video.get("series", []):
                path = series["file"]
                if path not in zip_names:
                    result.error(f"{series.get('id')}: file '{path}' not found in archive")
                    continue
                if path in seen:
                    continue
                seen.add(path)
                _validate_parquet(zf, path, series, video, result)

    return result
