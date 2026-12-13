"""
Validate .mediapkg archives.

Three layers, all offline:

1. MAVA profile (always): the SHACL shapes in ``spec/profiles/mava/0.3`` run
   with pyshacl on the metadata graph, plus one Python check that SHACL
   cannot express (toolDataModel holds a JSON object).
2. Files (always): Parquet rows, and included video files against their
   sha256 (Python).
3. RO-Crate 1.2 (optional, ``rocrate=True``): roc-validator checks the
   general RO-Crate rules. Needs the ``rocrate`` extra
   (``pip install mava-exchange[rocrate]``). It only runs offline because
   its HTTP session is replaced by one that serves the bundled context.
"""
from __future__ import annotations

import io
import json
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from rdflib import Graph
from rdflib.namespace import SH

from .rdf import BUNDLED_DOCUMENTS, metadata_graph, package_base
from .reader import CrateIndex, parse_duration
from .writer import FORMAT_VERSION, METADATA_FILE, sha256_of

KNOWN_VERSIONS = {FORMAT_VERSION}
PROFILE_TOKEN = f"mava-{FORMAT_VERSION}"
RO_CRATE_PROFILE_TOKEN = "ro-crate-1.2"  # noqa: S105  (a profile name, not a secret)
REGION_GEOMETRY_COLS = ("x", "y", "w", "h")

_HERE = Path(__file__).resolve().parent
#: URLs roc-validator asked for during the last validation (served or refused).
REQUESTED_URLS: list[str] = []


def profiles_path() -> Path:
    """Directory holding the MAVA profile (packaged copy, else the repo's spec/)."""
    for candidate in (_HERE / "profiles", _HERE.parents[1] / "spec" / "profiles"):
        if (candidate / "mava").is_dir():
            return candidate
    raise FileNotFoundError("MAVA profile directory not found")


@dataclass
class ValidationResult:
    """Collected errors and warnings."""
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checks: int = 0

    def error(self, msg: str) -> None:
        self.errors.append(f"  ✗ {msg}")
        self.checks += 1

    def warning(self, msg: str) -> None:
        self.warnings.append(f"  ⚠ {msg}")
        self.checks += 1

    def ok(self) -> None:
        self.checks += 1

    @property
    def valid(self) -> bool:
        return len(self.errors) == 0

    def summary(self) -> str:
        lines = []
        if self.errors:
            lines.append("\nErrors:")
            lines.extend(self.errors)
        if self.warnings:
            lines.append("\nWarnings:")
            lines.extend(self.warnings)
        status = "✓ VALID" if self.valid else "✗ INVALID"
        lines.append(
            f"\n{status}  —  {self.checks} checks, "
            f"{len(self.errors)} errors, {len(self.warnings)} warnings"
        )
        return "\n".join(lines)


# ─────────────────────────────────────────────
# MAVA profile: pyshacl (always)
# ─────────────────────────────────────────────

_SHAPES_CACHE: dict[str, Graph] = {}


def _shapes(level: str) -> Graph:
    """The MAVA shapes of one level ("must" or "should"), parsed once."""
    if level not in _SHAPES_CACHE:
        g = Graph()
        for ttl in sorted((profiles_path() / "mava" / FORMAT_VERSION / level).glob("*.ttl")):
            g.parse(ttl, format="turtle")
        _SHAPES_CACHE[level] = g
    return _SHAPES_CACHE[level]


def _short_node(node: Any, base: str) -> str:
    text = unquote(str(node).removeprefix(base))
    return text or "./"


def _check_mava_profile(metadata: dict, result: ValidationResult, strict: bool) -> None:
    from pyshacl import validate as shacl_validate  # noqa: PLC0415  (slow import)

    data = metadata_graph(metadata)
    base = package_base(metadata)
    levels = [("must", result.error)] + ([("should", result.warning)] if strict else [])
    for level, report in levels:
        shapes = _shapes(level)
        _, report_graph, _ = shacl_validate(
            data, shacl_graph=shapes, advanced=True, allow_warnings=True)
        messages = sorted({
            f"{_short_node(report_graph.value(r, SH.focusNode), base)}: "
            f"{report_graph.value(r, SH.resultMessage)}"
            for r in report_graph.subjects(SH.resultSeverity, None)
        })
        for msg in messages:
            report(f"{msg}  [{PROFILE_TOKEN}]")
        result.checks += len(set(shapes.subjects(SH.path, None))) - len(messages)
    _check_tool_data_model(metadata, result)


def _check_tool_data_model(metadata: dict, result: ValidationResult) -> None:
    """toolDataModel MUST be a string holding a JSON object (SHACL cannot parse JSON)."""
    for entity in metadata.get("@graph", []):
        value = entity.get("toolDataModel")
        if value is None:
            continue
        try:
            parsed = json.loads(value) if isinstance(value, str) else None
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            result.ok()
        else:
            result.error(f"{unquote(entity['@id'])}: toolDataModel MUST be a string "
                         f"holding a JSON object  [{PROFILE_TOKEN}]")


# ─────────────────────────────────────────────
# RO-Crate 1.2: roc-validator (optional extra), offline
# ─────────────────────────────────────────────


def _bundled_only_session() -> Any:
    """A requests session that serves bundled documents and never goes online."""
    import requests  # noqa: PLC0415  (comes with the rocrate extra)

    class _BundledOnlySession(requests.Session):
        def request(self, method, url, *args, **kwargs):  # type: ignore[override]
            REQUESTED_URLS.append(url)
            resp = requests.Response()
            resp.url = url
            resp.request = requests.Request(method, url).prepare()
            path = BUNDLED_DOCUMENTS.get(url)
            if path is not None:
                resp.status_code = 200
                resp._content = path.read_bytes()
                resp.headers["Content-Type"] = "application/ld+json"
            else:
                resp.status_code = 504  # roc-validator's "offline cache miss"
                resp._content = b""
            return resp

    return _BundledOnlySession()


def _run_roc_validator(crate_dir: Path, strict: bool) -> tuple[list[Any], int]:
    from rocrate_validator import services  # noqa: PLC0415  (slow import)
    from rocrate_validator.models import Severity, ValidationSettings  # noqa: PLC0415
    from rocrate_validator.utils.http import HttpRequester  # noqa: PLC0415

    settings = ValidationSettings(
        rocrate_uri=str(crate_dir),
        profile_identifier=RO_CRATE_PROFILE_TOKEN,  # MAVA rules run with pyshacl
        requirement_severity=Severity.RECOMMENDED if strict else Severity.REQUIRED,
        offline=True,  # also disables roc-validator's network cache warm-up
        cache_path=crate_dir.parent / "http-cache",
        skip_availability_check=True,
    )
    # Settings (re)built the HttpRequester singleton; swap in a session that
    # serves bundled contexts and refuses everything else.
    HttpRequester().session = _bundled_only_session()
    result = services.validate(settings)
    issues = result.get_issues(Severity.RECOMMENDED if strict else Severity.REQUIRED)
    return issues, len(result.executed_checks)


def _short_entity(entity: str | None, crate_dir: Path) -> str:
    if not entity:
        return "<crate>"
    for prefix in (crate_dir.as_uri() + "/", str(crate_dir) + "/"):
        entity = entity.removeprefix(prefix)
    entity = unquote(entity) or "./"
    return entity[2:] if entity.startswith("./") and entity != "./" else entity


def _check_rocrate(zf: zipfile.ZipFile, result: ValidationResult, strict: bool) -> None:
    try:
        import rocrate_validator  # noqa: F401, PLC0415
    except ImportError:
        result.error("RO-Crate check needs roc-validator: pip install 'mava-exchange[rocrate]'")
        return
    with tempfile.TemporaryDirectory() as tmp:
        crate_dir = Path(tmp) / "crate"
        zf.extractall(crate_dir)
        issues, executed = _run_roc_validator(crate_dir, strict)
    result.checks += executed
    for issue in issues:
        check = issue.check
        msg = (
            f"{_short_entity(issue.violatingEntity, crate_dir)}: {issue.message.strip()}"
            f"  [{check.requirement.profile.identifier}: {check.name}]"
        )
        if issue.severity.name == "REQUIRED":
            result.error(msg)
        else:
            result.warning(msg)


# ─────────────────────────────────────────────
# Parquet checks (unchanged in spirit)
# ─────────────────────────────────────────────


def _check_columns(path: str, actual: list[str], declared: list[str], result: ValidationResult) -> None:
    missing = set(declared) - set(actual)
    extra = set(actual) - set(declared) - {"__index_level_0__"}
    if missing:
        result.error(f"{path}: missing columns: {', '.join(sorted(missing))}")
    else:
        result.ok()
    if extra:
        result.warning(f"{path}: unexpected columns: {', '.join(sorted(extra))}")


def _check_start_seconds(path: str, df: pd.DataFrame, result: ValidationResult) -> None:
    if "start_seconds" not in df.columns:
        result.error(f"{path}: missing required column 'start_seconds'")
        return
    col = df["start_seconds"]
    if col.isna().any():
        result.error(f"{path}: 'start_seconds' has null values")
    if (col < 0).any():
        result.error(f"{path}: 'start_seconds' has negative values")
    if not col.is_monotonic_increasing:
        result.error(f"{path}: rows not ordered by 'start_seconds'")
    result.ok()


def _check_intervals(path: str, df: pd.DataFrame, result: ValidationResult) -> None:
    if "end_seconds" not in df.columns:
        return  # reported as a missing column
    if df["end_seconds"].isna().any():
        result.error(f"{path}: 'end_seconds' has null values")
    if "start_seconds" in df.columns:
        bad = (df["end_seconds"] <= df["start_seconds"]).sum()
        if bad:
            result.error(f"{path}: {bad} row(s) where end_seconds <= start_seconds")
    result.ok()


def _check_list_annotations(path: str, df: pd.DataFrame, result: ValidationResult) -> None:
    if "annotations" not in df.columns:
        return
    for idx, val in enumerate(df["annotations"]):
        if val is None or (isinstance(val, float) and pd.isna(val)):
            continue
        if not isinstance(val, (list, np.ndarray)):
            result.error(
                f"{path}: 'annotations' column must contain lists, not strings. "
                "Use AnnotationSeries for string-valued annotations."
            )
            return
        if not all(isinstance(item, str) for item in val):
            result.error(f"{path}: row {idx} annotations list contains non-string values")
            return
    result.ok()


def _check_dimensions(path: str, df: pd.DataFrame, dims: list[dict], result: ValidationResult) -> None:
    """Dimensions are numeric, and within the declared minValue/maxValue."""
    for dim in dims:
        name = dim.get("name")
        if name not in df.columns:
            continue
        col = df[name]
        if not pd.api.types.is_numeric_dtype(col):
            result.error(f"{path}: dimension '{name}' is not numeric (dtype: {col.dtype})")
            continue
        valid = col.dropna()
        lo, hi = dim.get("minValue"), dim.get("maxValue")
        if (lo is not None and (valid < lo).any()) or (hi is not None and (valid > hi).any()):
            result.error(f"{path}: '{name}' has values outside [{lo}, {hi}]")
        if len(valid) < len(col):
            result.warning(f"{path}: dimension '{name}' has {len(col) - len(valid)} null value(s)")
        result.ok()


def _check_region_geometry(path: str, df: pd.DataFrame, result: ValidationResult) -> None:
    for name in (*REGION_GEOMETRY_COLS, "det_score"):
        if name in df.columns and pd.api.types.is_numeric_dtype(df[name]):
            valid = df[name].dropna()
            if ((valid < 0) | (valid > 1)).any():
                result.error(f"{path}: '{name}' has values outside [0,1]")
            else:
                result.ok()


def _check_within_duration(path: str, df: pd.DataFrame, duration: float | None, result: ValidationResult) -> None:
    if duration is None:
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
            f"duration ({duration:g} s)"
        )
    else:
        result.ok()


def _validate_series(zf: zipfile.ZipFile, index: CrateIndex, series: dict, result: ValidationResult) -> None:
    path = unquote(series["@id"])
    if path not in zf.namelist():
        result.error(f"{path}: series file listed in the metadata is not in the package")
        return
    print(f"  {path}...")
    cols = index.columns(series)
    pf = pq.ParquetFile(io.BytesIO(zf.read(path)))
    _check_columns(path, pf.schema_arrow.names, [c.get("name", "") for c in cols], result)
    df = pf.read().to_pandas()
    if len(df) == 0:
        result.warning(f"{path}: 0 rows")
        return
    stype = index.series_type(series)
    _check_start_seconds(path, df, result)
    duration = parse_duration(index.get(series.get("about")).get("duration", ""))
    _check_within_duration(path, df, duration, result)
    if stype in ("AnnotationSeries", "AnnotationListSeries"):
        _check_intervals(path, df, result)
    if stype == "AnnotationListSeries":
        _check_list_annotations(path, df, result)
    if stype in ("ObservationSeries", "RegionSeries"):
        dims = [c for c in cols if "Dimension" in c.get("@type", [])]
        _check_dimensions(path, df, dims, result)
    if stype == "RegionSeries":
        _check_region_geometry(path, df, result)


def _reject_non_json_constant(token: str) -> None:
    raise ValueError(f"non-standard JSON constant {token!r} is not allowed")


# ─────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────


def validate_mediapkg(
    pkg_path: str | Path, strict: bool = False, rocrate: bool = False
) -> ValidationResult:
    """
    Validate a .mediapkg archive: MAVA profile, Parquet rows, video files.

    ``strict`` also reports SHOULD-level issues as warnings. ``rocrate``
    additionally runs the general RO-Crate 1.2 rules with roc-validator
    (needs the ``rocrate`` extra; slower).
    """
    result = ValidationResult()
    print(f"\n{'═' * 60}\n  Validating: {pkg_path}\n{'═' * 60}")
    pkg_path = Path(pkg_path)
    if not pkg_path.exists():
        result.error(f"File not found: {pkg_path}")
        return result
    if not zipfile.is_zipfile(pkg_path):
        result.error(f"Not a valid ZIP archive: {pkg_path}")
        return result

    with zipfile.ZipFile(pkg_path, "r") as zf:
        if METADATA_FILE not in zf.namelist():
            result.error(f"{METADATA_FILE} not found at root of archive")
            return result
        try:
            metadata = json.loads(zf.read(METADATA_FILE),
                                  parse_constant=_reject_non_json_constant)
        except ValueError as err:
            result.error(f"{METADATA_FILE} is not valid JSON: {err}")
            return result
        result.ok()

        print(f"\nMetadata ({PROFILE_TOKEN} profile, pyshacl)...")
        _check_mava_profile(metadata, result, strict)
        if rocrate:
            print(f"\nMetadata ({RO_CRATE_PROFILE_TOKEN}, roc-validator)...")
            _check_rocrate(zf, result, strict)

        print("\nParquet files:")
        index = CrateIndex(metadata)
        for series in index.series():
            _validate_series(zf, index, series, result)

        _check_video_files(zf, index, result)
    return result


def _check_video_files(zf: zipfile.ZipFile, index: CrateIndex, result: ValidationResult) -> None:
    """Included video files exist and match their sha256 (read in chunks)."""
    for video in index.videos():
        vf = index.get(video.get("encoding"))
        if not vf:
            continue
        path = unquote(vf["@id"])
        print(f"\nVideo file: {path}...")
        if path not in zf.namelist():
            result.error(f"{path}: video file listed in the metadata is not in the package")
            continue
        with zf.open(path) as f:
            actual = sha256_of(f)
        if vf.get("sha256") and actual != vf["sha256"]:
            result.error(f"{path}: sha256 does not match the file (metadata {vf['sha256']}, file {actual})")
        else:
            result.ok()
