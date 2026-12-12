"""Package / video / series ids (absolute IRIs) and reproducible builds."""

import uuid
from datetime import UTC, datetime

import pandas as pd
import pytest

from mava_exchange import (
    AnnotationSeries,
    DimensionSpec,
    MediaPackageReader,
    MediaPackageWriter,
    ObservationSeries,
)
from mava_exchange.validate import validate_mediapkg

PID = "6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41"
CREATED = datetime(2025, 1, 1, tzinfo=UTC)


def _write(path, transcript_track, transcript_df, **kwargs):
    with MediaPackageWriter(path, created=CREATED, **kwargs) as w:
        w.add_video("v001", "v1.mp4")
        w.add_track("v001", transcript_track, transcript_df)
    return path


def test_package_id_roundtrip(tmp_path, transcript_track, transcript_df):
    pkg = _write(tmp_path / "a.mediapkg", transcript_track, transcript_df,
                 package_id=PID)
    with MediaPackageReader(pkg) as r:
        assert r.package_id == f"urn:uuid:{PID}"
        assert r.series_id("v001", "transcript") == f"urn:uuid:{PID}#v001/transcript"


def test_new_package_id_by_default(tmp_path, transcript_track, transcript_df):
    a = _write(tmp_path / "a.mediapkg", transcript_track, transcript_df)
    b = _write(tmp_path / "b.mediapkg", transcript_track, transcript_df)
    with MediaPackageReader(a) as ra, MediaPackageReader(b) as rb:
        assert ra.package_id != rb.package_id
        uuid.UUID(ra.package_id.removeprefix("urn:uuid:"))


def test_base_uri_replaces_urn_prefix(tmp_path, transcript_track, transcript_df):
    pkg = _write(tmp_path / "a.mediapkg", transcript_track, transcript_df,
                 package_id=PID, base_uri="https://example.org/pkg/")
    with MediaPackageReader(pkg) as r:
        assert r.package_id == f"https://example.org/pkg/{PID}"
    assert validate_mediapkg(pkg).valid


def test_base_uri_must_be_http(tmp_path):
    with pytest.raises(ValueError, match="base_uri"):
        MediaPackageWriter(tmp_path / "x.mediapkg", base_uri="ftp://x#y")


def test_unsafe_chars_are_percent_encoded(tmp_path, transcript_df):
    track = AnnotationSeries(name="a b/c", description="odd name")
    pkg = tmp_path / "odd.mediapkg"
    with MediaPackageWriter(pkg, package_id=PID) as w:
        w.add_video("vid #1", "v.mp4")
        w.add_track("vid #1", track, transcript_df)
    with MediaPackageReader(pkg) as r:
        assert r.video_ids == ["vid #1"]
        assert r.series_id("vid #1", "a b/c") == f"urn:uuid:{PID}#vid%20%231/a%20b%2Fc"
        assert len(r.read_track("vid #1", "a b/c")) == len(transcript_df)
    result = validate_mediapkg(pkg)
    assert result.valid, result.summary()


def test_series_ids_unique_across_videos(tmp_path, transcript_track, transcript_df):
    pkg = tmp_path / "two.mediapkg"
    with MediaPackageWriter(pkg, package_id=PID) as w:
        for vid in ("v001", "v002"):
            w.add_video(vid, f"{vid}.mp4")
            w.add_track(vid, transcript_track, transcript_df)
    with MediaPackageReader(pkg) as r:
        ids = {r.series_id(v, "transcript") for v in r.video_ids}
    assert len(ids) == 2
    assert validate_mediapkg(pkg).valid


def test_parent_resolves_to_series_of_same_video(tmp_path, transcript_df):
    parent = AnnotationSeries(name="shots", description="Shots")
    child = ObservationSeries(
        name="density", description="Shot density", parent="shots",
        dimensions=[DimensionSpec("d", "Density")], sampling_interval=0.5,
    )
    df = pd.DataFrame({"start_seconds": [0.0, 0.5], "d": [0.1, 0.2]})
    pkg = tmp_path / "rel.mediapkg"
    with MediaPackageWriter(pkg, package_id=PID) as w:
        w.add_video("v001", "v.mp4")
        w.add_track("v001", parent, transcript_df)
        w.add_track("v001", child, df)
    with MediaPackageReader(pkg) as r:
        node = next(s for s in r.manifest["videos"][0]["series"] if s["name"] == "density")
        assert node["parent"] == r.series_id("v001", "shots")
        assert r.track_def("density").parent == "shots"
    assert validate_mediapkg(pkg).valid


def test_byte_reproducible_with_fixed_created_and_package_id(
    tmp_path, transcript_track, transcript_df
):
    a = _write(tmp_path / "a.mediapkg", transcript_track, transcript_df, package_id=PID)
    b = _write(tmp_path / "b.mediapkg", transcript_track, transcript_df, package_id=PID)
    assert a.read_bytes() == b.read_bytes()
