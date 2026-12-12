"""
Writer for creating .mediapkg archives.

This module provides the MediaPackageWriter class for building .mediapkg files
incrementally by adding videos and their annotation tracks.

The manifest is ``manifest.jsonld``: a compacted, nested JSON-LD document
(package -> videos -> series -> columns) with the canonical ``@context``
from ``spec/mava.context.jsonld`` inlined.
"""
from __future__ import annotations

import io
import json
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self
from urllib.parse import quote

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ._spec import load_context
from .tracks import (
    AnnotationListSeries,
    AnnotationSeries,
    ObservationSeries,
    RegionSeries,
    Track,
)

MAVA = "https://w3id.org/mava/ontology#"
FORMAT_VERSION = "0.3"
MANIFEST_NAME = "manifest.jsonld"

# Series type -> compact JSON-LD type term (as in the context).
SERIES_TYPES: dict[type, str] = {
    ObservationSeries:    "ObservationSeries",
    AnnotationSeries:     "AnnotationSeries",
    AnnotationListSeries: "AnnotationListSeries",
    RegionSeries:         "RegionSeries",
}

# RegionSeries geometry/score dimensions with a dedicated ontology property.
_REGION_PROPERTIES = {
    "x": "mava:x", "y": "mava:y", "w": "mava:width", "h": "mava:height",
    "det_score": "mava:detectionScore",
}


def _iri_part(value: str) -> str:
    """Percent-encode one id segment (same set as SPARQL ENCODE_FOR_URI)."""
    return quote(value, safe="")


def series_iri(package_iri: str, video_id: str, series_name: str) -> str:
    """IRI of a series: ``<package>#<video_id>/<series_name>``."""
    return f"{package_iri}#{_iri_part(video_id)}/{_iri_part(series_name)}"


def _column(name: str, prop: str, datatype: str) -> dict[str, Any]:
    return {"name": name, "property": prop, "datatype": datatype}


def _columns(track: Track) -> list[dict[str, Any]]:
    """Ordered column nodes for one series."""
    if isinstance(track, AnnotationSeries | AnnotationListSeries):
        value = ("mava:listValue" if isinstance(track, AnnotationListSeries)
                 else "mava:stringValue")
        return [
            _column("start_seconds", "mava:startTime", "xsd:double"),
            _column("end_seconds", "mava:endTime", "xsd:double"),
            _column("annotations", value, "xsd:string"),
        ]
    cols = [_column("start_seconds", "mava:atTime", "xsd:double")]
    for dim in track.dimensions:
        prop = "mava:numericValue"
        if isinstance(track, RegionSeries):
            prop = _REGION_PROPERTIES.get(dim.name, prop)
        col: dict[str, Any] = {
            "name": dim.name, "type": "Dimension",
            "property": prop, "datatype": "xsd:double",
        }
        if dim.description:
            col["description"] = dim.description
        if dim.range:
            col["range"] = dim.range
        cols.append(col)
    if isinstance(track, RegionSeries):
        cols.append(_column("cluster_id", "mava:clusterId", "xsd:integer"))
        cols.append(_column("label", "mava:identityLabel", "xsd:string"))
    return cols


def _series_node(
    track: Track, package_iri: str, video_id: str, path: str
) -> dict[str, Any]:
    """The JSON-LD node for one series of one video."""
    def ref(name: str) -> str:
        return series_iri(package_iri, video_id, name)

    node: dict[str, Any] = {
        "id":   ref(track.name),
        "type": SERIES_TYPES[type(track)],
        "name": track.name,
    }
    if track.description:
        node["description"] = track.description
    node["file"] = path
    interval = getattr(track, "sampling_interval", None)
    if interval is not None:
        node["samplingInterval"] = float(interval)
    if track.parent is not None:
        node["parent"] = ref(track.parent)
    if track.derived_from:
        node["derivedFrom"] = [ref(n) for n in track.derived_from]
    if track.method is not None:
        node["method"] = track.method
    node["columns"] = _columns(track)
    if track.tool_data_model:
        node["tools"] = [
            {"tool": tool, "metadata": meta}
            for tool, meta in track.tool_data_model.items()
        ]
    return node


class MediaPackageWriter:
    """
    Write a .mediapkg archive incrementally.

    Use as a context manager (recommended) or call .write() manually.

    Example
    -------
    ::

        with MediaPackageWriter("out.mediapkg") as w:
            w.add_video("v1", "https://example.org/v1.mp4")
            w.add_track("v1", my_track, my_df)
    """

    def __init__(
        self,
        path:        str | Path,
        description: str = "",
        created:     datetime | None = None,
        package_id:  str | uuid.UUID | None = None,
        base_uri:    str | None = None,
    ):
        """
        Initialize writer.

        Parameters
        ----------
        path : str or Path
            Output path for .mediapkg file
        description : str, optional
            Human-readable description of the corpus
        created : datetime, optional
            Creation timestamp recorded in the manifest. When omitted, the
            current UTC time is used at write time.
        package_id : str or UUID, optional
            UUID of the package. A new uuid4 is drawn when omitted. A
            byte-reproducible archive needs both a fixed ``created`` and a
            fixed ``package_id``.
        base_uri : str, optional
            ``http(s)`` prefix that replaces ``urn:uuid:`` in the package IRI,
            e.g. ``"https://example.org/packages/"``.
        """
        self.path        = Path(path)
        self.description = description
        self.created     = created
        pid = uuid.UUID(str(package_id)) if package_id is not None else uuid.uuid4()
        if base_uri is None:
            self.package_iri = f"urn:uuid:{pid}"
        else:
            if not base_uri.startswith(("http://", "https://")) or "#" in base_uri:
                raise ValueError(
                    "base_uri must be an http(s) URI without a '#' fragment"
                )
            self.package_iri = f"{base_uri}{pid}"
        self._videos: dict[str, dict] = {}     # video_id -> video metadata
        self._tracks: dict[str, Track] = {}    # track_name -> Track
        self._data:   dict[str, dict[str, pd.DataFrame]] = {}

    def add_video(  # noqa: PLR0913
        self,
        video_id:         str,
        src:              str,
        title:            str | None = None,
        duration_seconds: float | None = None,
        width:            int | None = None,
        height:           int | None = None,
        fps:              float | None = None,
    ) -> MediaPackageWriter:
        """Register a video. Must be called before add_track for this video."""
        if video_id in self._videos:
            raise ValueError(f"Video '{video_id}' already added")
        if not video_id:
            raise ValueError("video_id must not be empty")
        self._videos[video_id] = {
            "src": src, "title": title, "duration_seconds": duration_seconds,
            "width": width, "height": height, "fps": fps,
        }
        self._data[video_id] = {}
        return self

    def add_track(
        self,
        video_id: str,
        track:    Track,
        df:       pd.DataFrame,
    ) -> MediaPackageWriter:
        """
        Add a DataFrame as a track for a video.

        If the same track name is used across multiple videos, the track
        definition must be identical (checked automatically), so that
        ``MediaPackageReader.track_def(name)`` stays unambiguous.
        """
        if video_id not in self._videos:
            raise ValueError(
                f"Unknown video '{video_id}'. Call add_video() first."
            )

        if track.name in self._tracks:
            existing = self._tracks[track.name]
            if existing.to_dict() != track.to_dict():
                raise ValueError(
                    f"Track '{track.name}' was already added with a different "
                    f"definition. Track definitions must be consistent across videos."
                )
        else:
            self._tracks[track.name] = track

        missing = set(track.columns) - set(df.columns)
        if missing:
            raise ValueError(
                f"DataFrame for track '{track.name}' is missing columns: "
                f"{', '.join(sorted(missing))}"
            )

        self._data[video_id][track.name] = df[track.columns]
        return self

    def _video_node(self, video_id: str, files: dict[str, str]) -> dict[str, Any]:
        meta = self._videos[video_id]
        node: dict[str, Any] = {
            "id":   f"{self.package_iri}#{_iri_part(video_id)}",
            "type": "Video",
        }
        if meta["title"]:
            node["title"] = meta["title"]
        node["src"] = meta["src"]
        if meta["width"] is not None:
            node["frameWidth"] = int(meta["width"])
        if meta["height"] is not None:
            node["frameHeight"] = int(meta["height"])
        if meta["fps"] is not None:
            node["fps"] = float(meta["fps"])
        if meta["duration_seconds"] is not None:
            node["durationSeconds"] = float(meta["duration_seconds"])
        node["series"] = [
            _series_node(self._tracks[name], self.package_iri, video_id, path)
            for name, path in files.items()
        ]
        return node

    def _build_manifest(
        self,
        files_map: dict[str, dict[str, str]],
        created:   datetime,
    ) -> dict:
        manifest: dict[str, Any] = {
            "@context":      load_context(),
            "id":            self.package_iri,
            "type":          "MediaPackage",
            "formatVersion": FORMAT_VERSION,
            "created":       created.isoformat(),
        }
        if self.description:
            manifest["description"] = self.description
        manifest["videos"] = [
            self._video_node(video_id, files_map[video_id])
            for video_id in self._videos
        ]
        return manifest

    def write(self):
        """
        Write the .mediapkg archive to disk.

        Raises
        ------
        ValueError
            If no videos have been added, or if the manifest would contain
            a non-finite number (NaN or infinity)
        """
        if not self._videos:
            raise ValueError("No videos added — nothing to write.")

        created = self.created or datetime.now(UTC)
        zip_date_time = created.timetuple()[:6]

        def _writestr(zf: zipfile.ZipFile, name: str, data: bytes | str) -> None:
            info = zipfile.ZipInfo(name, date_time=zip_date_time)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            zf.writestr(info, data)

        files_map: dict[str, dict[str, str]] = {
            video_id: {
                track_name: f"{video_id}/{track_name}.parquet"
                for track_name in tracks
            }
            for video_id, tracks in self._data.items()
        }

        manifest = self._build_manifest(files_map, created)
        try:
            manifest_json = json.dumps(manifest, indent=2, allow_nan=False) + "\n"
        except ValueError as err:
            raise ValueError(
                "Manifest contains a non-finite number (NaN or infinity), "
                "which JSON cannot represent. Check numeric video metadata "
                "such as fps and duration_seconds."
            ) from err

        with zipfile.ZipFile(
            self.path, "w", compression=zipfile.ZIP_DEFLATED
        ) as zf:
            for video_id, tracks in self._data.items():
                for track_name, df in tracks.items():
                    _writestr(zf, files_map[video_id][track_name],
                              _df_to_parquet_bytes(df))
            _writestr(zf, MANIFEST_NAME, manifest_json)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None:
            self.write()
        return False


def _df_to_parquet_bytes(df: pd.DataFrame) -> bytes:
    table = pa.Table.from_pandas(df, preserve_index=False)
    buf = io.BytesIO()
    pq.write_table(table, buf)
    return buf.getvalue()
