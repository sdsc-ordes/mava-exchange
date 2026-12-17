"""Example-based tests of written .mediapkg packages.

Each test writes a package with MediaPackageWriter (and, where the writer
refuses a broken input, edits it afterwards) and checks what validate_mediapkg()
reports: relationships between tracks (parent / derived_from / method) and
region geometry.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pandas as pd

from mava_exchange import (
    AnnotationSeries,
    DimensionSpec,
    MediaPackageWriter,
    ObservationSeries,
    RegionSeries,
)
from mava_exchange.validate import validate_mediapkg
from tests.conftest import TEST_LICENSE

# ─────────────────────────────────────────────
# Relationship validation (parent / derived_from / method)
# Where the writer refuses a broken edge (a parent or source missing from the
# video), the test writes a valid package and edits its manifest afterwards.
# ─────────────────────────────────────────────


def _interval_df():
    return pd.DataFrame({
        "start_seconds": [0.0, 2.0],
        "end_seconds": [2.0, 4.0],
        "annotations": ["a", "b"],
    })


def test_valid_relationship_graph_passes(tmp_path):
    """A well-formed parent + derived_from + method graph validates clean."""
    shots = AnnotationSeries(name="shots", description="Shot segmentation")
    close_up = ObservationSeries(
        name="close_up", description="Close-up score", sampling_interval=0.5,
        dimensions=[DimensionSpec("score", "Score", "[0,1]")], parent="shots",
    )
    shot_sizes = AnnotationSeries(
        name="shot_sizes", description="Dominant shot size", parent="shots",
        derived_from=["close_up"], method="argmax",
    )
    score_df = pd.DataFrame({"start_seconds": [0.0, 0.5], "score": [0.6, 0.4]})
    pkg = tmp_path / "ok.mediapkg"
    with MediaPackageWriter(pkg, description="Relations", license=TEST_LICENSE) as w:
        w.add_video("v1", "https://example.org/v1.mp4")
        w.add_track("v1", shots, _interval_df())
        w.add_track("v1", close_up, score_df)
        w.add_track("v1", shot_sizes, _interval_df())
    result = validate_mediapkg(pkg)
    assert result.valid, result.summary()


def test_dangling_parent_is_rejected(tmp_path):
    # The writer refuses a parent that is not in the package (see test_writer),
    # so the manifest of a written package is edited to name one.
    track = AnnotationSeries(name="child", description="Orphan")
    pkg = tmp_path / "bad.mediapkg"
    with MediaPackageWriter(pkg, description="Bad parent", license=TEST_LICENSE) as w:
        w.add_video("v1", "https://example.org/v1.mp4")
        w.add_track("v1", track, _interval_df())
    _rewrite_manifest(pkg, lambda m: m["tracks"]["child"].update(parent="ghost"))
    result = validate_mediapkg(pkg)
    assert not result.valid
    assert any("parent 'ghost'" in e for e in result.errors)


def test_dangling_derived_from_is_rejected(tmp_path):
    # The writer refuses a source that is not in the package (see test_writer),
    # so the manifest of a written package is edited to name one.
    track = AnnotationSeries(name="child", description="Bad provenance", method="argmax")
    pkg = tmp_path / "bad.mediapkg"
    with MediaPackageWriter(pkg, description="Bad derived_from", license=TEST_LICENSE) as w:
        w.add_video("v1", "https://example.org/v1.mp4")
        w.add_track("v1", track, _interval_df())
    _rewrite_manifest(pkg, lambda m: m["tracks"]["child"].update(derived_from=["ghost"]))
    result = validate_mediapkg(pkg)
    assert not result.valid
    assert any("derived_from 'ghost'" in e for e in result.errors)


def test_derived_from_without_method_is_rejected(tmp_path):
    base = AnnotationSeries(name="base", description="Base")
    track = AnnotationSeries(
        name="child", description="Missing method", derived_from=["base"],
    )
    pkg = tmp_path / "bad.mediapkg"
    with MediaPackageWriter(pkg, description="No method", license=TEST_LICENSE) as w:
        w.add_video("v1", "https://example.org/v1.mp4")
        w.add_track("v1", base, _interval_df())
        w.add_track("v1", track, _interval_df())
    result = validate_mediapkg(pkg)
    assert not result.valid
    assert any("'method' is required" in e for e in result.errors)
    assert ("v1/child.parquet", "mp:SeriesMethod") in {(f.focus, f.rule) for f in result.findings}


def test_parent_cycle_is_rejected(tmp_path):
    a = AnnotationSeries(name="a", description="A", parent="b")
    b = AnnotationSeries(name="b", description="B", parent="a")
    pkg = tmp_path / "cycle.mediapkg"
    with MediaPackageWriter(pkg, description="Cycle", license=TEST_LICENSE) as w:
        w.add_video("v1", "https://example.org/v1.mp4")
        w.add_track("v1", a, _interval_df())
        w.add_track("v1", b, _interval_df())
    result = validate_mediapkg(pkg)
    assert not result.valid
    assert any("cycle" in e for e in result.errors)


def test_out_of_range_geometry_is_rejected(tmp_path):
    """RegionSeries with normalized geometry outside [0,1] fails validation."""
    track = RegionSeries(
        name="face_regions", description="Boxes", sampling_interval=0.5,
        dimensions=[
            DimensionSpec("x", "left", "[0,1]"),
            DimensionSpec("y", "top", "[0,1]"),
            DimensionSpec("w", "width", "[0,1]"),
            DimensionSpec("h", "height", "[0,1]"),
            DimensionSpec("det_score", "score", "[0,1]"),
        ],
    )
    df = pd.DataFrame({
        "start_seconds": [0.0, 0.0],
        "x": [0.1, 1.5],          # 1.5 is out of range
        "y": [0.2, 0.2],
        "w": [0.1, 0.1],
        "h": [0.1, 0.1],
        "det_score": [0.9, 0.8],
        "cluster_id": pd.array([0, 1], dtype="Int64"),
        "label": ["Alice", None],
    })
    pkg = tmp_path / "oob.mediapkg"
    with MediaPackageWriter(pkg, description="Out of range", license=TEST_LICENSE) as w:
        w.add_video("v1", "https://example.org/v1.mp4")
        w.add_track("v1", track, df)
    result = validate_mediapkg(pkg)
    assert not result.valid
    assert any("'x' has values outside [0,1]" in e for e in result.errors)


def _rewrite_manifest(pkg: Path, mutate) -> None:
    """Rewrite a .mediapkg in place, applying `mutate` to the parsed manifest.

    The writer never emits some shapes a hand-authored or older manifest could
    contain (e.g. an empty derived_from list), so tests inject them by editing
    the manifest of an already-written package.
    """
    with zipfile.ZipFile(pkg, "r") as zf:
        entries = {name: zf.read(name) for name in zf.namelist()}
    manifest = json.loads(entries["manifest.json"])
    mutate(manifest)
    entries["manifest.json"] = json.dumps(manifest, indent=2).encode()
    with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


def test_empty_derived_from_is_accepted(tmp_path):
    """An empty derived_from list declares no provenance, so it must not trigger
    the 'method is required' error (that is only for real source tracks)."""
    track = AnnotationSeries(name="child", description="No real provenance")
    df = pd.DataFrame(
        {"start_seconds": [0.0], "end_seconds": [1.0], "annotations": ["x"]}
    )
    pkg = tmp_path / "empty_derived.mediapkg"
    with MediaPackageWriter(pkg, description="Empty derived_from", license=TEST_LICENSE) as w:
        w.add_video("v1", "https://example.org/v1.mp4")
        w.add_track("v1", track, df)

    # The writer drops a falsy derived_from; inject the empty list a hand-authored
    # manifest could carry (with no method).
    _rewrite_manifest(pkg, lambda m: m["tracks"]["child"].update(derived_from=[]))

    result = validate_mediapkg(pkg)
    assert result.valid, result.summary()
    assert not any("method" in e for e in result.errors)
