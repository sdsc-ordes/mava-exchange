"""Reader for loading .mediapkg archives."""
from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pandas as pd
import pyarrow.parquet as pq

from .crate import CRATE_METADATA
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


def _track_from_dict(name: str, d: dict) -> Track:
    """Reconstruct Track object from manifest dict."""
    track_type = d.get("type", "")
    # Optional hierarchy / provenance edges, common to every track type.
    rel = {k: d[k] for k in ("parent", "derived_from", "method") if k in d}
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
        raise ValueError(f"Unknown track type '{track_type}' for track '{name}'")


#: The series classes: a series File has one of them in its @type.
_SERIES_CLASSES = ("ObservationSeries", "AnnotationSeries", "AnnotationListSeries", "RegionSeries")

#: An ISO 8601 duration of hours, minutes and seconds, e.g. "PT90S" as the writer writes it.
_DURATION = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?")


def _as_list(value: Any) -> list[Any]:
    """A JSON-LD value as a list: it may be absent, a single item or a list."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _ref(value: Any) -> str:
    """The @id a reference {"@id": ...} points to."""
    return value["@id"] if isinstance(value, dict) else str(value)


def _by_position(entities: list[dict]) -> list[dict]:
    """Entities in the order of their position (without positions: as given)."""
    return sorted(entities, key=lambda entity: entity.get("position", 0))


def _number_text(value: float) -> str:
    """A range bound as text: 0 and 1 rather than 0.0 and 1.0."""
    return str(int(value)) if float(value).is_integer() else repr(float(value))


def _range_text(column: dict) -> str:
    """A dimension's range as text, as the manifest has it ("[0,1]", ">=0", "categorical")."""
    low, high = column.get("minValue"), column.get("maxValue")
    if low is not None and high is not None:
        return f"[{_number_text(low)},{_number_text(high)}]"
    if low is not None:
        return f">={_number_text(low)}"
    if high is not None:
        return f"<={_number_text(high)}"
    return column.get("valueRange", "")


def _seconds(duration: str) -> float:
    """An ISO 8601 duration such as "PT90S" in seconds."""
    match = _DURATION.fullmatch(duration)
    if not match:
        raise ValueError(f"Unsupported duration {duration!r}: expected e.g. 'PT90S'")
    hours, minutes, seconds = (float(part) if part else 0.0 for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


class _Crate:
    """
    ro-crate-metadata.json read as plain JSON.

    An RO-Crate is a flat list of entities that refer to each other by @id,
    so no RDF is needed: the videos are the root's about, the series its
    hasPart, each about one video. Order comes from position.
    """

    def __init__(self, metadata: dict) -> None:
        self.entities = {entity["@id"]: entity for entity in metadata["@graph"]}
        root = self.entities[_ref(self.entities[CRATE_METADATA]["about"])]
        videos = _by_position([self.entities[_ref(r)] for r in _as_list(root.get("about"))])
        parts = [self.entities[_ref(r)] for r in _as_list(root.get("hasPart"))]
        series = [part for part in parts
                  if any(t in _SERIES_CLASSES for t in _as_list(part.get("@type")))]
        #: video id -> VideoObject entity
        self.videos = {video["@id"].removeprefix("#"): video for video in videos}
        #: video id -> track name -> series entity, both in position order
        self.series = {
            video_id: {s["name"]: s for s in _by_position(
                [s for s in series if _ref(s.get("about")) == video["@id"]])}
            for video_id, video in self.videos.items()
        }

    def video_meta(self, video_id: str) -> dict:
        """A VideoObject as the manifest's video entry (without files)."""
        video = self.videos[video_id]
        meta: dict[str, Any] = {"id": video_id, "src": video["contentUrl"]}
        # Without a title the writer names the video after its id.
        if video.get("name", video_id) != video_id:
            meta["title"] = video["name"]
        if "width" in video:
            meta["width"] = int(video["width"])
        if "height" in video:
            meta["height"] = int(video["height"])
        if "frameRate" in video:
            meta["fps"] = float(video["frameRate"])
        if "duration" in video:
            meta["duration_seconds"] = _seconds(video["duration"])
        return meta

    def track_dict(self, series: dict) -> dict:
        """A series entity as the manifest's track entry, for _track_from_dict."""
        series_class = next(
            (t for t in _as_list(series.get("@type")) if t in _SERIES_CLASSES), "")
        columns = _by_position([self.entities[_ref(r)]
                                for r in _as_list(series.get("variableMeasured"))])
        d: dict[str, Any] = {
            "type": f"mava:{series_class}" if series_class else "",
            "description": series.get("description", ""),
            "dimensions": {
                column["name"]: {"description": column.get("description", ""),
                                 "range": _range_text(column)}
                for column in columns if "Dimension" in _as_list(column.get("@type"))
            },
        }
        if "samplingInterval" in series:
            d["sampling_interval_seconds"] = series["samplingInterval"]
        if "hasParent" in series:
            d["parent"] = self.entities[_ref(series["hasParent"])]["name"]
        sources = _as_list(series.get("derivedFrom"))
        if sources:
            d["derived_from"] = [self.entities[_ref(source)]["name"] for source in sources]
        if "derivationMethod" in series:
            d["method"] = series["derivationMethod"]
        models = [self.entities[_ref(r)] for r in _as_list(series.get("hasToolDataModel"))]
        if models:
            d["tool_data_model"] = {
                model["toolName"]: json.loads(model.get("toolDataModelMetadata", "{}"))
                for model in models
            }
        return d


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
        self._crate: _Crate | None = None

    def open(self) -> Self:
        """Open the package for reading."""
        if not self.path.exists():
            raise FileNotFoundError(f"Package not found: {self.path}")
        if not zipfile.is_zipfile(self.path):
            raise ValueError(f"Not a valid ZIP archive: {self.path}")
        self._zf = zipfile.ZipFile(self.path, "r")
        self._manifest = json.loads(self._zf.read("manifest.json"))
        # Videos and tracks come from ro-crate-metadata.json; packages written
        # before it existed are read from manifest.json.
        if CRATE_METADATA in self._zf.namelist():
            self._crate = _Crate(json.loads(self._zf.read(CRATE_METADATA)))
        return self

    def close(self):
        """Close the package file."""
        if self._zf:
            self._zf.close()
            self._zf = None
            self._crate = None

    @property
    def manifest(self) -> dict:
        """The parsed manifest.json dictionary."""
        self._require_open()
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
        """List of all track names across all videos."""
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
        Get track definition object.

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
        """List track names available for a video."""
        return list(self._find_video(video_id)["files"].keys())

    def read_track(self, video_id: str, track_name: str) -> pd.DataFrame:
        """
        Read a track's data into a DataFrame.

        Parameters
        ----------
        video_id : str
            Video identifier
        track_name : str
            Track name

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
            Mapping of track_name → DataFrame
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
        Find a video by ID: its id and files (track name -> path in the ZIP).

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
