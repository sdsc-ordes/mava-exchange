"""
Validate .mediapkg archives against the MAVA specification.

Checks package structure, manifest completeness, and Parquet data integrity.
See spec/SPEC.md for the full specification.
"""

import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, TypeGuard
from urllib.parse import unquote

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from rdflib import Graph
from rdflib.collection import Collection
from rdflib.namespace import SH
from rdflib.term import BNode, Node, URIRef

from .crate import CRATE_METADATA, PROFILE_SHAPES, CrateIndex
from .jsonld import crate_graph

# Relative @ids are resolved against this base for validation only; the result
# does not depend on it, and messages show the ids relative to it again.
_VALIDATION_BASE = "https://example.org/validate/"

KNOWN_VERSIONS = {"0.1", "0.2"}
KNOWN_TRACK_TYPES = {
    "mava:ObservationSeries",
    "mava:AnnotationSeries",
    "mava:AnnotationListSeries",
    "mava:RegionSeries",
}

# Fixed geometry columns of a RegionSeries — always normalized to [0,1] of the
# frame. det_score is also always in [0,1].
REGION_GEOMETRY_COLS = ("x", "y", "w", "h")


@dataclass(frozen=True)
class ProfileFinding:
    """
    One finding of the MAVA profile check of ro-crate-metadata.json.

    Attributes
    ----------
    severity : {"error", "warning"}
        "error" for a MUST rule (sh:Violation), "warning" for a SHOULD rule
        (sh:Warning or sh:Info)
    rule : str
        The rule that found it: the IRI of its shape in the profile, compacted
        (e.g. ``mp:VideoPositionUnique``)
    focus : str
        The @id of the entity at fault, as written in the crate (e.g. ``./``,
        ``#v001``)
    path : str or None
        The property at fault (e.g. ``schema:license``), None for rules
        without one
    value : str or None
        The value at fault, None when the property is missing
    message : str
        The rule's message
    """
    severity: Literal["error", "warning"]
    rule: str
    focus: str
    path: str | None
    value: str | None
    message: str


@dataclass
class ValidationResult:
    """
    Result of package validation.

    Collects errors and warnings during validation. The profile check of
    ro-crate-metadata.json also records each finding in ``findings``.
    """
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    findings: list[ProfileFinding] = field(default_factory=list)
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

def _check_top_level_fields(manifest: dict, result: ValidationResult) -> None:
    """Check required top-level manifest fields are present."""
    for f in ["version", "created", "ontology", "context", "tracks", "videos"]:
        if f not in manifest:
            result.error(f"Missing required field '{f}'")
        else:
            result.ok()

    if manifest.get("version") not in KNOWN_VERSIONS:
        result.warning(f"Unknown version '{manifest.get('version')}'")
    else:
        result.ok()

    if "context" in manifest and "@context" not in manifest["context"]:
        result.error("'context' must contain '@context' key")
    else:
        result.ok()


def _check_observation_series_track(
    track_name: str, track: dict, result: ValidationResult, strict: bool
) -> None:
    """Check ObservationSeries has dimensions matching columns."""
    dims = track.get("dimensions", {})
    if not dims:
        result.error(f"ObservationSeries '{track_name}': must declare at least one dimension")
        return
    result.ok()

    declared_cols = set(track.get("columns", []))
    for dim_name in dims:
        if dim_name not in declared_cols:
            result.error(f"Dimension '{dim_name}' in track '{track_name}' not listed in 'columns'")
        else:
            result.ok()

    if strict and "sampling_interval_seconds" not in track:
        result.warning(f"ObservationSeries '{track_name}': no 'sampling_interval_seconds' declared")


def _check_region_series_track(
    track_name: str, track: dict, result: ValidationResult, strict: bool
) -> None:
    """Check RegionSeries declares dimensions and the cluster_id/label columns."""
    dims = track.get("dimensions", {})
    if not dims:
        result.error(f"RegionSeries '{track_name}': must declare at least one dimension")
    else:
        result.ok()

    declared_cols = set(track.get("columns", []))
    for dim_name in dims:
        if dim_name not in declared_cols:
            result.error(f"Dimension '{dim_name}' in track '{track_name}' not listed in 'columns'")
        else:
            result.ok()

    for col in ("cluster_id", "label"):
        if col not in declared_cols:
            result.error(f"RegionSeries '{track_name}': missing required '{col}' column")
        else:
            result.ok()

    if strict and "sampling_interval_seconds" not in track:
        result.warning(f"RegionSeries '{track_name}': no 'sampling_interval_seconds' declared")


def _check_track(track_name: str, track: dict, result: ValidationResult, strict: bool) -> None:
    """Check a single track definition is valid."""
    if track.get("type") not in KNOWN_TRACK_TYPES:
        result.error(f"Track '{track_name}': unknown type '{track.get('type')}'")
    else:
        result.ok()

    if "columns" not in track:
        result.error(f"Track '{track_name}': missing 'columns'")
    else:
        result.ok()

    if not track.get("description"):
        result.warning(f"Track '{track_name}': missing 'description'")
    else:
        result.ok()

    _check_tool_data_model(track_name, track, result)

    if track.get("type") == "mava:ObservationSeries":
        _check_observation_series_track(track_name, track, result, strict)

    if track.get("type") == "mava:RegionSeries":
        _check_region_series_track(track_name, track, result, strict)

def _check_tool_data_model(
    track_name: str, track: dict, result: ValidationResult
) -> None:
    """Check the optional tool_data_model is well formed.

    An object keyed by tool name: names must be non-empty, and each value
    must be an object. Value contents are defined by each tool and are not
    checked here.
    """
    if "tool_data_model" not in track:
        return

    tdm = track["tool_data_model"]
    if not isinstance(tdm, dict):
        result.error(
            f"Track '{track_name}': 'tool_data_model' must be an object "
            f"keyed by tool name, got {type(tdm).__name__}"
        )
        return
    if not tdm:
        result.warning(
            f"Track '{track_name}': 'tool_data_model' is empty; omit it instead"
        )
        return
    result.ok()

    for tool, entry in tdm.items():
        if not isinstance(tool, str) or not tool.strip():
            result.error(
                f"Track '{track_name}': 'tool_data_model' has an empty tool name"
            )
        elif not isinstance(entry, dict):
            result.error(
                f"Track '{track_name}': 'tool_data_model[{tool!r}]' must be "
                f"an object, got {type(entry).__name__}"
            )
        else:
            result.ok()


def _check_tracks(manifest: dict, result: ValidationResult, strict: bool) -> None:
    """Check all track definitions in the manifest."""
    for track_name, track in manifest.get("tracks", {}).items():
        _check_track(track_name, track, result, strict)


def _check_acyclic_parents(tracks: dict, result: ValidationResult) -> None:
    """Detect cycles in the parent containment graph (one check per track)."""
    for start in tracks:
        seen: set[str] = set()
        node: str | None = start
        cyclic = False
        while node is not None and node in tracks:
            if node in seen:
                cyclic = True
                break
            seen.add(node)
            node = tracks[node].get("parent")
        if cyclic:
            result.error(f"Track '{start}': parent chain contains a cycle")
        else:
            result.ok()


def _check_relations(manifest: dict, result: ValidationResult) -> None:
    """Check parent / derived_from / method edges between tracks."""
    tracks = manifest.get("tracks", {})
    names = set(tracks)

    for track_name, track in tracks.items():
        parent = track.get("parent")
        if parent is not None:
            if parent not in names:
                result.error(f"Track '{track_name}': parent '{parent}' is not a defined track")
            else:
                result.ok()

        # A non-empty derived_from declares provenance; an absent or empty list
        # declares none, so it must not trigger the 'method is required' error.
        derived = track.get("derived_from")
        if derived:
            for src in derived:
                if src not in names:
                    result.error(
                        f"Track '{track_name}': derived_from '{src}' is not a defined track"
                    )
                else:
                    result.ok()
            if not track.get("method"):
                result.error(f"Track '{track_name}': 'method' is required when 'derived_from' is set")
            else:
                result.ok()

    _check_acyclic_parents(tracks, result)


def _check_video(video: dict, zip_names: set[str], manifest: dict, result: ValidationResult) -> None:
    """Check a single video entry is valid and its files exist."""
    vid = video.get("id", "<unknown>")

    for f in ["id", "src", "files"]:
        if f not in video:
            result.error(f"Video '{vid}': missing required field '{f}'")
        else:
            result.ok()

    for track_name, path in video.get("files", {}).items():
        if path not in zip_names:
            result.error(f"Video '{vid}': file '{path}' not found in archive")
        else:
            result.ok()

        if track_name not in manifest.get("tracks", {}):
            result.error(f"Video '{vid}': track '{track_name}' not defined in manifest 'tracks'")
        else:
            result.ok()


def _check_videos(manifest: dict, zip_names: set[str], result: ValidationResult) -> None:
    """Check videos array is non-empty with unique IDs."""
    videos = manifest.get("videos", [])
    if not videos:
        result.error("'videos' must contain at least one entry")
        return
    result.ok()

    ids = [v.get("id") for v in videos]
    if len(ids) != len(set(ids)):
        result.error("Duplicate video IDs in manifest")
    else:
        result.ok()

    for video in videos:
        _check_video(video, zip_names, manifest, result)


def _validate_manifest(manifest: dict, zip_names: set[str], result: ValidationResult, strict: bool) -> None:
    """Validate manifest structure and contents."""
    print("  Top-level fields...")
    _check_top_level_fields(manifest, result)
    print("  Tracks...")
    _check_tracks(manifest, result, strict)
    print("  Relations...")
    _check_relations(manifest, result)
    print("  Videos...")
    _check_videos(manifest, zip_names, result)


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


def _check_observation_series(path: str, df: pd.DataFrame, track_def: dict, result: ValidationResult) -> None:
    """Check ObservationSeries has numeric dimensions."""
    for dim_name in track_def.get("dimensions", {}):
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


def _check_region_series(path: str, df: pd.DataFrame, track_def: dict, result: ValidationResult) -> None:
    """Check RegionSeries geometry/score dimensions are numeric and in range.

    Geometry columns (x, y, w, h) are normalized to [0,1] of the frame, and
    det_score is a confidence in [0,1]; both are range-checked.
    """
    for dim_name in track_def.get("dimensions", {}):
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
    duration = video.get("duration_seconds")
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
    zf: zipfile.ZipFile, path: str, track_def: dict, video: dict, result: ValidationResult
) -> None:
    """Validate a Parquet file against its track definition."""
    print(f"  {path}...")

    buf = io.BytesIO(zf.read(path))
    pf = pq.ParquetFile(buf)
    actual_cols = set(pf.schema_arrow.names)
    declared_cols = set(track_def.get("columns", []))
    track_type = track_def.get("type", "")

    _check_columns(path, actual_cols, declared_cols, result)

    df = pf.read().to_pandas()
    if len(df) == 0:
        result.warning(f"{path}: 0 rows")
        return

    _check_start_seconds(path, df, result)
    _check_within_duration(path, df, video, result)

    if track_type == "mava:AnnotationSeries":
        _check_annotation_series(path, df, result)

    if track_type == "mava:AnnotationListSeries":
        _check_annotation_list_series(path, df, result)

    if track_type == "mava:ObservationSeries":
        _check_observation_series(path, df, track_def, result)

    if track_type == "mava:RegionSeries":
        _check_region_series(path, df, track_def, result)


def _reject_non_json_constant(token: str) -> None:
    """
    Reject non-standard JSON constants (NaN, Infinity, -Infinity) with a ValueError.
    """
    raise ValueError(f"non-standard JSON constant {token!r} is not allowed")


# ─────────────────────────────────────────────
# RO-Crate metadata: MAVA profile shapes
# ─────────────────────────────────────────────


def _validate_crate(zf: zipfile.ZipFile, result: ValidationResult, strict: bool) -> dict | None:
    """
    Check ro-crate-metadata.json against the MAVA profile shapes (pyshacl).

    MUST rules give errors. SHOULD rules give warnings, only when strict.
    Returns the parsed crate, or None when it is not a JSON-LD object.
    """
    from pyshacl import validate as shacl_validate  # noqa: PLC0415  (slow import)
    from pyshacl.errors import ValidationFailure  # noqa: PLC0415

    try:
        metadata = json.loads(zf.read(CRATE_METADATA), parse_constant=_reject_non_json_constant)
    except ValueError as err:
        result.error(f"{CRATE_METADATA} is not valid JSON: {err}")
        return None
    if not isinstance(metadata, dict):
        result.error(f"{CRATE_METADATA}: must be a JSON object")
        return None
    try:
        graph = crate_graph(metadata, _VALIDATION_BASE)
    except ValueError as err:
        result.error(f"{CRATE_METADATA}: {err}")
        return None

    # Only the prefixes shapes.ttl declares, so findings compact to schema:, mp:.
    shapes = Graph(bind_namespaces="none").parse(PROFILE_SHAPES, format="turtle")
    # Each finding is read with its severity below, so pyshacl's conforms flag
    # is not used; allow_warnings only keeps SHOULD findings out of it.
    _, report, _ = shacl_validate(graph, shacl_graph=shapes, advanced=True, allow_warnings=True)
    if isinstance(report, ValidationFailure):
        # pyshacl returns a ValidationFailure instead of a report when the
        # shapes themselves are broken: a bug in this library, not in the package.
        raise RuntimeError(  # noqa: TRY004  (not a type error: pyshacl signals broken shapes)
            f"MAVA profile shapes are broken: {report}") from report
    findings = sorted(
        {_finding(report, r, shapes) for r in report.subjects(SH.resultSeverity, None)},
        key=lambda f: (f.focus, f.rule, f.path or "", f.value or ""),
    )
    if not strict:
        findings = [f for f in findings if f.severity == "error"]
    if not findings:
        result.ok()
        return metadata
    result.findings.extend(findings)
    for severity, record in (("error", result.error), ("warning", result.warning)):
        for msg in sorted({f"{f.focus}: {f.message}" for f in findings if f.severity == severity}):
            record(msg)
    return metadata


def _parquet_files_in_crate(
    metadata: dict, zip_names: set[str], result: ValidationResult,
) -> list[tuple[str, dict, dict]]:
    """
    The Parquet files the crate describes, each with its track and video.

    Track and video come as the manifest has them, so the Parquet checks are
    the same for both. A crate that cannot be read (e.g. a reference to an
    entity it does not describe) gives one error and no files: the profile
    findings say what is wrong. A series without its file is an error.
    """
    try:
        crate = CrateIndex(metadata)
        files = [(series["@id"], crate.track_dict(series), crate.video_meta(video_id))
                 for video_id, by_name in crate.series.items()
                 for series in by_name.values()]
    except (KeyError, TypeError, ValueError) as err:
        result.error(f"{CRATE_METADATA}: cannot be read to check the Parquet files ({err!r})")
        return []
    present = []
    for path, track_def, video in files:
        if path in zip_names:
            result.ok()
            present.append((path, track_def, video))
        else:
            result.error(f"{CRATE_METADATA}: series '{path}' has no file in the archive")
    return present


def _finding(report: Graph, node: Node, shapes: Graph) -> ProfileFinding:
    """One SHACL validation result as a ProfileFinding."""
    path = report.value(node, SH.resultPath)
    value = report.value(node, SH.value)
    return ProfileFinding(
        severity="error" if report.value(node, SH.resultSeverity) == SH.Violation else "warning",
        rule=_rule(report.value(node, SH.sourceShape), shapes),
        focus=_short_id(report.value(node, SH.focusNode)),
        path=None if path is None else _path(path, report, shapes),
        value=None if value is None else _short_id(value) if isinstance(value, URIRef) else str(value),
        message=str(report.value(node, SH.resultMessage)),
    )


def _rule(shape: Node | None, shapes: Graph) -> str:
    """
    The rule a result comes from: its named NodeShape, compacted (mp:...).

    A property shape inside a rule has no name of its own; its rule is the
    NodeShape that holds it.
    """
    if isinstance(shape, BNode):
        shape = shapes.value(None, SH.property, shape) or shape
    return shapes.namespace_manager.normalizeUri(shape) if isinstance(shape, URIRef) else str(shape)


def _path(path: Node, report: Graph, shapes: Graph) -> str:
    """A result path, compacted; a sequence path as SPARQL does (a/b)."""
    if isinstance(path, BNode):
        return "/".join(_path(step, report, shapes) for step in Collection(report, path))
    return shapes.namespace_manager.normalizeUri(path) if isinstance(path, URIRef) else str(path)


def _short_id(node: object) -> str:
    """The @id as written in the crate: strip the validation base again."""
    return unquote(str(node).removeprefix(_VALIDATION_BASE)) or "./"


# ─────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────


def validate_mediapkg(pkg_path: str | Path, strict: bool = False) -> ValidationResult:
    """
    Validate a .mediapkg archive.

    Checks package structure, manifest completeness, and Parquet data integrity
    against the MAVA specification.

    Parameters
    ----------
    pkg_path : str or Path
        Path to the .mediapkg file
    strict : bool, optional
        If True, warn about recommended but optional fields

    Returns
    -------
    ValidationResult
        Validation result with errors, warnings, and summary.
        Check result.valid for pass/fail.

    Example::

        from mava_exchange.validate import validate_mediapkg

        result = validate_mediapkg("corpus.mediapkg")

        if result.valid:
            print(f"✓ Package is valid ({result.checks} checks passed)")
        else:
            print(result.summary())
            # Shows errors and exit with error code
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

        if "manifest.json" not in zip_names:
            result.error("manifest.json not found at root of archive")
            return result
        result.ok()

        try:
            manifest = json.loads(zf.read("manifest.json"),
                                  parse_constant=_reject_non_json_constant)
        except ValueError as err:
            result.error(f"manifest.json is not valid JSON: {err}")
            return result
        result.ok()

        print("\nManifest:")
        _validate_manifest(manifest, zip_names, result, strict)

        crate = None
        if CRATE_METADATA in zip_names:
            print(f"\n{CRATE_METADATA} (MAVA profile):")
            crate = _validate_crate(zf, result, strict)

        print("\nParquet files:")
        if CRATE_METADATA in zip_names:
            # Packages with a crate: its series say which files to check, and how.
            files = [] if crate is None else _parquet_files_in_crate(crate, zip_names, result)
        else:
            # Packages written before the crate existed: the manifest says.
            files = []
            seen: set[str] = set()
            for video in manifest.get("videos", []):
                for track_name, path in video.get("files", {}).items():
                    if path in seen or path not in zip_names:
                        continue
                    seen.add(path)
                    files.append((path, manifest.get("tracks", {}).get(track_name, {}), video))
        for path, track_def, video in files:
            _validate_parquet(zf, path, track_def, video, result)

    return result
