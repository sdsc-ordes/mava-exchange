"""Reader for loading .mediapkg archives.

The manifest is read as plain JSON in its fixed compacted shape
(package -> videos[] -> series[] -> columns[]); no JSON-LD processing is
needed to read data.
"""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

import pandas as pd
import pyarrow.parquet as pq

from .tracks import (
    AnnotationListSeries,
    AnnotationSeries,
    DimensionSpec,
    ObservationSeries,
    RegionSeries,
    Track,
)
from .writer import MANIFEST_NAME

if TYPE_CHECKING:
    from typing import Self

# Manifest video keys -> keys of the dict returned by video_meta().
_VIDEO_META_KEYS = {
    "title": "title", "src": "src", "frameWidth": "width",
    "frameHeight": "height", "fps": "fps", "durationSeconds": "duration_seconds",
}


def file_stats(pkg_path: str | Path) -> list[dict]:
    """Get size and row count for each Parquet file in a .mediapkg archive."""
    stats = []
    with zipfile.ZipFile(Path(pkg_path), "r") as zf:
        for info in zf.infolist():
            if info.filename == MANIFEST_NAME:
                continue
            buf = io.BytesIO(zf.read(info.filename))
            meta = pq.read_metadata(buf)
            stats.append({
                "path": info.filename,
                "rows": meta.num_rows,
                "size_bytes": info.file_size,
                "compressed_bytes": info.compress_size,
            })
    return stats


def _track_from_node(node: dict, video_iri: str) -> Track:
    """Reconstruct a Track from a series node of the video `video_iri`."""
    def name(iri: str) -> str:  # series IRI -> series name (same video)
        prefix = f"{video_iri}/"
        return unquote(iri.removeprefix(prefix)) if iri.startswith(prefix) else iri

    kwargs: dict[str, Any] = {
        "name": node["name"],
        "description": node.get("description", ""),
        "tool_data_model": {t["tool"]: t.get("metadata", {})
                            for t in node.get("tools", [])} or None,
    }
    if "parent" in node:
        kwargs["parent"] = name(node["parent"])
    if "derivedFrom" in node:
        kwargs["derived_from"] = [name(i) for i in node["derivedFrom"]]
    if "method" in node:
        kwargs["method"] = node["method"]
    track_type = node.get("type")
    if track_type == "AnnotationSeries":
        return AnnotationSeries(**kwargs)
    if track_type == "AnnotationListSeries":
        return AnnotationListSeries(**kwargs)
    dims = [
        DimensionSpec(c["name"], c.get("description", ""), c.get("range", ""))
        for c in node["columns"] if c.get("type") == "Dimension"
    ]
    interval = node.get("samplingInterval")
    if track_type == "ObservationSeries":
        return ObservationSeries(dimensions=dims, sampling_interval=interval, **kwargs)
    if track_type == "RegionSeries":
        return RegionSeries(dimensions=dims, sampling_interval=interval, **kwargs)
    raise ValueError(f"Unknown series type '{track_type}' for '{node['name']}'")


class MediaPackageReader:
    """
    Read .mediapkg archive files.

    Example::

        with MediaPackageReader("corpus.mediapkg") as r:
            print(r.video_ids)
            df = r.read_track("v001", "emotions")
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._zf: zipfile.ZipFile | None = None
        self._manifest: dict | None = None
        # video_id -> video node; (video_id, name) -> series node
        self._videos: dict[str, dict] = {}
        self._series: dict[tuple[str, str], dict] = {}

    def open(self) -> Self:
        """Open the package for reading."""
        if not self.path.exists():
            raise FileNotFoundError(f"Package not found: {self.path}")
        if not zipfile.is_zipfile(self.path):
            raise ValueError(f"Not a valid ZIP archive: {self.path}")
        self._zf = zipfile.ZipFile(self.path, "r")
        if MANIFEST_NAME not in self._zf.namelist():
            self.close()
            raise ValueError(
                f"{MANIFEST_NAME} not found (format 0.2 packages are not supported)"
            )
        self._manifest = json.loads(self._zf.read(MANIFEST_NAME))
        prefix = f"{self._manifest['id']}#"
        for video in self._manifest["videos"]:
            video_id = unquote(video["id"].removeprefix(prefix))
            self._videos[video_id] = video
            for series in video.get("series", []):
                self._series[(video_id, series["name"])] = series
        return self

    def close(self):
        """Close the package file."""
        if self._zf:
            self._zf.close()
            self._zf = None

    @property
    def manifest(self) -> dict:
        """The parsed manifest.jsonld document (plain JSON)."""
        self._require_open()
        assert self._manifest is not None
        return self._manifest

    @property
    def package_id(self) -> str:
        """The package IRI, e.g. ``urn:uuid:...``."""
        return self.manifest["id"]

    @property
    def video_ids(self) -> list[str]:
        """List of video IDs in the package."""
        self._require_open()
        return list(self._videos)

    @property
    def track_names(self) -> list[str]:
        """Unique series names across all videos, in order of appearance."""
        self._require_open()
        return list(dict.fromkeys(name for _, name in self._series))

    def video_meta(self, video_id: str) -> dict:
        """Video metadata: id, src, title, width, height, fps, duration_seconds."""
        video = self._find_video(video_id)
        meta = {"id": video_id}
        meta.update({_VIDEO_META_KEYS[k]: v for k, v in video.items()
                     if k in _VIDEO_META_KEYS})
        return meta

    def series_id(self, video_id: str, track_name: str) -> str:
        """The IRI of one series of one video."""
        return self._find_series(video_id, track_name)["id"]

    def track_def(self, track_name: str, video_id: str | None = None) -> Track:
        """
        Get a track definition object.

        Without ``video_id`` the first video that has the track is used
        (the writer keeps definitions identical across videos).
        """
        if video_id is None:
            video_id = next((v for v, n in self._series if n == track_name), None)
            if video_id is None:
                raise KeyError(
                    f"Track '{track_name}' not found. "
                    f"Available: {', '.join(self.track_names)}"
                )
        video_iri = self._find_video(video_id)["id"]
        return _track_from_node(self._find_series(video_id, track_name), video_iri)

    def tracks_for_video(self, video_id: str) -> list[str]:
        """List track names available for a video."""
        return [s["name"] for s in self._find_video(video_id).get("series", [])]

    def read_track(self, video_id: str, track_name: str) -> pd.DataFrame:
        """Read a track's data into a DataFrame."""
        self._require_open()
        assert self._zf is not None
        path = self._find_series(video_id, track_name)["file"]
        buf = io.BytesIO(self._zf.read(path))
        return pq.read_table(buf).to_pandas()

    def read_video(self, video_id: str) -> dict[str, pd.DataFrame]:
        """Read all tracks for a video (track_name -> DataFrame)."""
        return {
            track_name: self.read_track(video_id, track_name)
            for track_name in self.tracks_for_video(video_id)
        }

    def _require_open(self):
        if self._zf is None:
            raise RuntimeError(
                "Reader is not open. Use 'with MediaPackageReader(...) as r:' "
                "or call reader.open() first."
            )

    def _find_video(self, video_id: str) -> dict:
        self._require_open()
        if video_id not in self._videos:
            raise KeyError(
                f"Video '{video_id}' not found. "
                f"Available: {', '.join(self.video_ids)}"
            )
        return self._videos[video_id]

    def _find_series(self, video_id: str, track_name: str) -> dict:
        self._find_video(video_id)
        if (video_id, track_name) not in self._series:
            raise KeyError(
                f"Track '{track_name}' not available for video '{video_id}'. "
                f"Available: {', '.join(self.tracks_for_video(video_id))}"
            )
        return self._series[(video_id, track_name)]

    def __enter__(self) -> Self:
        return self.open()

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False
