"""Example-based tests of written .mediapkg packages.

Each test writes a package with MediaPackageWriter and checks what
validate_mediapkg() reports: relationships between tracks the writer accepts
(parent / derived_from / method) and region geometry. Broken references the
writer refuses are tested on hand-made crates in test_validate_profile.py.
"""
from __future__ import annotations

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
    assert {(f.focus, f.rule) for f in result.findings} == {
        ("v1/a.parquet", "mp:SeriesParentNoCycle"), ("v1/b.parquet", "mp:SeriesParentNoCycle")}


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


def test_empty_derived_from_is_accepted(tmp_path):
    """An empty derived_from declares no provenance: no derivedFrom is written,
    so the 'method when derived' rule does not apply."""
    track = AnnotationSeries(name="child", description="No real provenance", derived_from=[])
    pkg = tmp_path / "empty_derived.mediapkg"
    with MediaPackageWriter(pkg, description="Empty derived_from", license=TEST_LICENSE) as w:
        w.add_video("v1", "https://example.org/v1.mp4")
        w.add_track("v1", track, _interval_df())
    result = validate_mediapkg(pkg)
    assert result.valid, result.summary()
