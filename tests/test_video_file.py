"""
Tests for putting the video file inside the package (optional).

The video is a File data entity that encodes the VideoObject: stored
uncompressed, with sha256 and contentSize, optionally with its own license.
"""

import hashlib
import json
import zipfile

import pandas as pd
import pytest

from mava_exchange import AnnotationSeries, MediaPackageReader, MediaPackageWriter
from mava_exchange.validate import validate_mediapkg

SHOTS = AnnotationSeries("shots", "Shots")
SHOTS_DF = pd.DataFrame({"start_seconds": [0.0], "end_seconds": [1.0], "annotations": ["a"]})
VIDEO_BYTES = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 40  # fake mp4 bytes


def _video(tmp_path, data=VIDEO_BYTES):
    path = tmp_path / "clip.mp4"
    path.write_bytes(data)
    return path


def _write(tmp_path, file=None, file_license=None):
    pkg = tmp_path / "v.mediapkg"
    with MediaPackageWriter(pkg, license="Internal research use") as w:
        w.add_video("v1", "clip.mp4", file=file, file_license=file_license)
        w.add_track("v1", SHOTS, SHOTS_DF)
    return pkg


def _by_id(pkg):
    with zipfile.ZipFile(pkg) as zf:
        md = json.loads(zf.read("ro-crate-metadata.json"))
    return {e["@id"]: e for e in md["@graph"]}


class TestWriteVideoFile:

    def test_default_keeps_video_outside(self, tmp_path):
        pkg = _write(tmp_path)
        by_id = _by_id(pkg)
        assert "encoding" not in by_id["#v1"]
        with zipfile.ZipFile(pkg) as zf:
            assert not any(n.endswith(".mp4") for n in zf.namelist())

    def test_included_file_entity(self, tmp_path):
        pkg = _write(tmp_path, file=_video(tmp_path))
        by_id = _by_id(pkg)
        assert by_id["#v1"]["encoding"] == {"@id": "v1/clip.mp4"}
        entity = by_id["v1/clip.mp4"]
        assert entity["@type"] == "File"
        assert entity["sha256"] == hashlib.sha256(VIDEO_BYTES).hexdigest()
        assert entity["contentSize"] == str(len(VIDEO_BYTES))
        assert entity["encodingFormat"] == "video/mp4"
        assert {"@id": "v1/clip.mp4"} in by_id["./"]["hasPart"]

    def test_stored_uncompressed(self, tmp_path):
        pkg = _write(tmp_path, file=_video(tmp_path))
        with zipfile.ZipFile(pkg) as zf:
            assert zf.getinfo("v1/clip.mp4").compress_type == zipfile.ZIP_STORED

    def test_own_license_for_video_file(self, tmp_path):
        pkg = _write(tmp_path, file=_video(tmp_path),
                     file_license="(c) broadcaster, research use only")
        by_id = _by_id(pkg)
        assert by_id["v1/clip.mp4"]["license"] == {"@id": "#license/v1"}
        assert by_id["#license/v1"]["description"] == "(c) broadcaster, research use only"
        assert by_id["./"]["license"] == {"@id": "#license"}

    def test_file_license_without_file_raises(self, tmp_path):
        w = MediaPackageWriter(tmp_path / "x.mediapkg", license="Test data")
        with pytest.raises(ValueError, match="file_license needs file"):
            w.add_video("v1", "clip.mp4", file_license="x")

    def test_missing_file_raises(self, tmp_path):
        w = MediaPackageWriter(tmp_path / "x.mediapkg", license="Test data")
        with pytest.raises(FileNotFoundError):
            w.add_video("v1", "clip.mp4", file=tmp_path / "nope.mp4")

    def test_zip64_for_large_files(self, tmp_path, monkeypatch):
        """Files over the ZIP64 limit get a ZIP64 entry (limit lowered for the test)."""
        monkeypatch.setattr(zipfile, "ZIP64_LIMIT", 1024)
        pkg = _write(tmp_path, file=_video(tmp_path))
        with zipfile.ZipFile(pkg) as zf:
            info = zf.getinfo("v1/clip.mp4")
            assert info.extra[:2] == b"\x01\x00"  # ZIP64 extra field header id
            assert zf.read("v1/clip.mp4") == VIDEO_BYTES


class TestReadVideoFile:

    def test_video_meta_and_stream(self, tmp_path):
        pkg = _write(tmp_path, file=_video(tmp_path))
        with MediaPackageReader(pkg) as r:
            meta = r.video_meta("v1")
            assert meta["file"] == "v1/clip.mp4"
            assert meta["sha256"] == hashlib.sha256(VIDEO_BYTES).hexdigest()
            assert meta["size_bytes"] == len(VIDEO_BYTES)
            with r.open_video("v1") as f:
                assert f.read() == VIDEO_BYTES

    def test_open_video_not_included_raises(self, tmp_path):
        with MediaPackageReader(_write(tmp_path)) as r:
            assert "file" not in r.video_meta("v1")
            with pytest.raises(KeyError, match="not in the package"):
                r.open_video("v1")


class TestValidateVideoFile:

    def test_valid(self, tmp_path):
        result = validate_mediapkg(_write(tmp_path, file=_video(tmp_path)))
        assert result.valid, result.summary()

    def test_sha256_mismatch(self, tmp_path):
        pkg = _write(tmp_path, file=_video(tmp_path))
        out = tmp_path / "bad.mediapkg"
        with zipfile.ZipFile(pkg) as zin, zipfile.ZipFile(out, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info)
                if info.filename == "v1/clip.mp4":
                    data = data[:-1] + b"X"
                zout.writestr(info.filename, data)
        result = validate_mediapkg(out)
        assert any("sha256 does not match" in e for e in result.errors), result.summary()
