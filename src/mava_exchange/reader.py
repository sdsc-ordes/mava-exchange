"""Reader for loading .mediapkg archives."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd
import pyarrow.parquet as pq

from .crate import CRATE_METADATA, CrateIndex
from .tracks import (
    AnnotationListSeries,
    AnnotationSeries,
    DimensionSpec,
    ObservationSeries,
    RegionSeries,
    Track,
)

if TYPE_CHECKING:
    from typing import Self


def file_stats(pkg_path: str | Path) -> list[dict]:
    """
    Get size and row count for each Parquet file in a .mediapkg archive.

    Reads metadata only, does not load data.

    Parameters
    ----------
    pkg_path : str or Path
        Path to the .mediapkg archive.

    Returns
    -------
    list[dict]
        List of {path, rows, size_bytes, compressed_bytes}
    """
    stats = []
    with zipfile.ZipFile(Path(pkg_path), "r") as zf:
        for info in zf.infolist():
            if not info.filename.endswith(".parquet"):
                continue  # manifest.json, ro-crate-metadata.json
            buf = io.BytesIO(zf.read(info.filename))
            meta = pq.read_metadata(buf)
            stats.append({
                "path": info.filename,
                "rows": meta.num_rows,
                "size_bytes": info.file_size,
                "compressed_bytes": info.compress_size,
            })
    return stats


def _dims_from_dict(d: dict) -> list[DimensionSpec]:
    return [
        DimensionSpec(
            name=dim_name,
            description=dim_meta.get("description", ""),
            range=dim_meta.get("range", ""),
        )
        for dim_name, dim_meta in d.get("dimensions", {}).items()
    ]


def _track_from_dict(file_name: str, d: dict) -> Track:
    """
    Reconstruct Track object from manifest dict, keyed by its file name.

    The name comes from the entry; manifest.json (0.3.0 or earlier) has none:
    there the key is the track name, and also its file name.
    """
    track_type = d.get("type", "")
    name = d.get("name", file_name)
    # Optional hierarchy / provenance edges, common to every track type.
    rel = {k: d[k] for k in ("parent", "derived_from", "method") if k in d}
    rel["file_name"] = file_name
    if track_type == "mava:ObservationSeries":
        return ObservationSeries(
            name=name,
            description=d.get("description", ""),
            dimensions=_dims_from_dict(d),
            sampling_interval=d.get("sampling_interval_seconds"),
            tool_data_model=d.get("tool_data_model"),
            **rel,
        )
    elif track_type == "mava:AnnotationSeries":
        return AnnotationSeries(
            name=name,
            description=d.get("description", ""),
            tool_data_model=d.get("tool_data_model"),
            **rel,
        )
    elif track_type == "mava:AnnotationListSeries":
        return AnnotationListSeries(
            name=name,
            description=d.get("description", ""),
            tool_data_model=d.get("tool_data_model"),
            **rel,
        )
    elif track_type == "mava:RegionSeries":
        return RegionSeries(
            name=name,
            description=d.get("description", ""),
            dimensions=_dims_from_dict(d),
            sampling_interval=d.get("sampling_interval_seconds"),
            tool_data_model=d.get("tool_data_model"),
            **rel,
        )
    else:
        raise ValueError(f"Unknown track type '{track_type}' for track '{file_name}'")


class MediaPackageReader:
    """
    Read .mediapkg archive files.

    Use as a context manager or call open()/close() manually.

    Example::

        with MediaPackageReader("corpus.mediapkg") as r:
            print(r.video_ids)
            print(r.track_names)
            df = r.read_track("v001", "emotions")
    """

    def __init__(self, path: str | Path):
        """
        Initialize reader.

        Parameters
        ----------
        path : str or Path
            Path to .mediapkg file
        """
        self.path = Path(path)
        self._zf: zipfile.ZipFile | None = None
        self._manifest: dict | None = None
        self._crate: CrateIndex | None = None

    def open(self) -> Self:
        """Open the package for reading."""
        if not self.path.exists():
            raise FileNotFoundError(f"Package not found: {self.path}")
        if not zipfile.is_zipfile(self.path):
            raise ValueError(f"Not a valid ZIP archive: {self.path}")
        self._zf = zipfile.ZipFile(self.path, "r")
        # Videos and tracks come from ro-crate-metadata.json; packages written
        # before it existed (0.3.0 or earlier) are read from manifest.json.
        if CRATE_METADATA in self._zf.namelist():
            self._crate = CrateIndex(json.loads(self._zf.read(CRATE_METADATA)))
        else:
            self._manifest = json.loads(self._zf.read("manifest.json"))
        return self

    def close(self):
        """Close the package file."""
        if self._zf:
            self._zf.close()
            self._zf = None
            self._crate = None

    @property
    def metadata(self) -> dict:
        """
        The parsed ro-crate-metadata.json.

        Raises
        ------
        ValueError
            If the package has none (written by mava-exchange 0.3.0 or earlier)
        """
        self._require_open()
        if self._crate is None:
            raise ValueError(
                f"{self.path} has no {CRATE_METADATA}: it was written by "
                "mava-exchange 0.3.0 or earlier"
            )
        return self._crate.metadata

    @property
    def manifest(self) -> dict:
        """
        The package's metadata in the shape of manifest.json.

        Built from ro-crate-metadata.json (the version is the MAVA profile
        version); packages without it give their manifest.json as it is.
        """
        self._require_open()
        if self._crate is not None:
            return self._crate.manifest()
        assert self._manifest is not None
        return self._manifest

    @property
    def video_ids(self) -> list[str]:
        """List of video IDs in the package."""
        if self._crate is not None:
            return list(self._crate.videos)
        return [v["id"] for v in self.manifest["videos"]]

    @property
    def track_names(self) -> list[str]:
        """
        The file names of all tracks across all videos: their keys.

        A track's name is free text and need not be unique; ``track_def``
        gives it. In packages without free-text names, file name and name are
        the same.
        """
        if self._crate is not None:
            return list(dict.fromkeys(
                name for series in self._crate.series.values() for name in series))
        return list(self.manifest["tracks"].keys())

    def video_meta(self, video_id: str) -> dict:
        """
        Get video metadata.

        Returns src, title, duration etc. (excludes file paths).
        """
        video = self._find_video(video_id)
        if self._crate is not None:
            return self._crate.video_meta(video_id)
        return {k: v for k, v in video.items() if k != "files"}

    def track_def(self, track_name: str) -> Track:
        """
        Get track definition object by its file name (see ``track_names``).

        Returns
        -------
        Track
            ObservationSeries, AnnotationSeries, or AnnotationListSeries
        """
        if track_name not in self.track_names:
            raise KeyError(
                f"Track '{track_name}' not found. "
                f"Available: {', '.join(self.track_names)}"
            )
        if self._crate is not None:
            # A track has the same definition in every video: take the first.
            series = next(s[track_name] for s in self._crate.series.values()
                          if track_name in s)
            return _track_from_dict(track_name, self._crate.track_dict(series))
        return _track_from_dict(track_name, self.manifest["tracks"][track_name])

    def tracks_for_video(self, video_id: str) -> list[str]:
        """List the file names of the tracks available for a video."""
        return list(self._find_video(video_id)["files"].keys())

    def read_track(self, video_id: str, track_name: str) -> pd.DataFrame:
        """
        Read a track's data into a DataFrame.

        Parameters
        ----------
        video_id : str
            Video identifier
        track_name : str
            The track's file name (see ``track_names``)

        Returns
        -------
        pd.DataFrame
            Track data with columns matching the track definition
        """
        self._require_open()
        assert self._zf is not None
        video = self._find_video(video_id)

        if track_name not in video["files"]:
            available = ", ".join(video["files"].keys())
            raise KeyError(
                f"Track '{track_name}' not available for video '{video_id}'. "
                f"Available: {available}"
            )

        path = video["files"][track_name]
        buf = io.BytesIO(self._zf.read(path))
        return pq.read_table(buf).to_pandas()

    def read_video(self, video_id: str) -> dict[str, pd.DataFrame]:
        """
        Read all tracks for a video.

        Returns
        -------
        dict[str, pd.DataFrame]
            Mapping of file name → DataFrame
        """
        return {
            track_name: self.read_track(video_id, track_name)
            for track_name in self.tracks_for_video(video_id)
        }

    def _require_open(self):
        """Check that package is open."""
        if self._zf is None:
            raise RuntimeError(
                "Reader is not open. Use 'with MediaPackageReader(...) as r:' "
                "or call reader.open() first."
            )

    def _find_video(self, video_id: str) -> dict:
        """
        Find a video by ID: its id and files (file name -> path in the ZIP).

        From the crate, the files are the series about that video.
        """
        if self._crate is not None:
            if video_id in self._crate.videos:
                return {"id": video_id, "files": {
                    name: series["@id"]
                    for name, series in self._crate.series[video_id].items()}}
        else:
            for video in self.manifest["videos"]:
                if video["id"] == video_id:
                    return video
        raise KeyError(
            f"Video '{video_id}' not found. "
            f"Available: {', '.join(self.video_ids)}"
        )

    def __enter__(self) -> Self:
        return self.open()

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False
