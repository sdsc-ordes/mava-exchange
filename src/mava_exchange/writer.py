"""
Writer for creating .mediapkg archives.

A .mediapkg is an attached RO-Crate 1.2 (ZIP) conforming to the MAVA profile:
``ro-crate-metadata.json`` at the root plus one Parquet file per series.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import mimetypes
import shutil
import uuid
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, Self
from urllib.parse import quote, unquote

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .tracks import Track

MAVA = "https://w3id.org/mava/ontology#"
FORMAT_VERSION = "0.3"
PROFILE_ID = f"https://w3id.org/mava/profile/{FORMAT_VERSION}"
RO_CRATE_CONTEXT = "https://w3id.org/ro/crate/1.2/context"
METADATA_FILE = "ro-crate-metadata.json"
PARQUET_MEDIA_TYPE = "application/vnd.apache.parquet"

#: Small MAVA additions on top of the RO-Crate 1.2 context.
MAVA_CONTEXT: dict[str, Any] = {
    "mava": MAVA,
    "csvw": "http://www.w3.org/ns/csvw#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "AnnotationSeries": "mava:AnnotationSeries",
    "AnnotationListSeries": "mava:AnnotationListSeries",
    "ObservationSeries": "mava:ObservationSeries",
    "RegionSeries": "mava:RegionSeries",
    "Dimension": "mava:Dimension",
    "frameRate": {"@id": "mava:frameRate", "@type": "xsd:double"},
    "samplingInterval": {"@id": "mava:samplingInterval", "@type": "xsd:double"},
    "hasParent": {"@id": "mava:hasParent", "@type": "@id"},
    "derivationMethod": "mava:derivationMethod",
    "datatype": {"@id": "csvw:datatype", "@type": "@id"},
    "toolDataModel": "mava:toolDataModelMetadata",
}
CONTEXT: list[Any] = [RO_CRATE_CONTEXT, MAVA_CONTEXT]

# Fixed columns per series type: column -> (row-level property, datatype).
# Any other column is a Dimension -> (mava:numericValue, xsd:double).
_FIXED_COLUMNS: dict[str, dict[str, tuple[str, str]]] = {
    "AnnotationSeries": {
        "start_seconds": ("mava:startTime", "xsd:double"),
        "end_seconds": ("mava:endTime", "xsd:double"),
        "annotations": ("mava:stringValue", "xsd:string"),
    },
    "AnnotationListSeries": {
        "start_seconds": ("mava:startTime", "xsd:double"),
        "end_seconds": ("mava:endTime", "xsd:double"),
        "annotations": ("mava:listValue", "xsd:string"),
    },
    "ObservationSeries": {"start_seconds": ("mava:atTime", "xsd:double")},
    "RegionSeries": {
        "start_seconds": ("mava:atTime", "xsd:double"),
        "x": ("mava:x", "xsd:double"),
        "y": ("mava:y", "xsd:double"),
        "w": ("mava:width", "xsd:double"),
        "h": ("mava:height", "xsd:double"),
        "det_score": ("mava:detectionScore", "xsd:double"),
        "cluster_id": ("mava:clusterId", "xsd:integer"),
        "label": ("mava:identityLabel", "xsd:string"),
    },
}
_NUMERIC = ("mava:numericValue", "xsd:double")


def _ref(entity_id: str) -> dict[str, str]:
    return {"@id": entity_id}


def _one_or_many(refs: list[dict[str, str]]) -> Any:
    return refs[0] if len(refs) == 1 else refs


def _license_entity(value: str, local_id: str) -> tuple[dict[str, str], dict[str, Any]]:
    """A license as (reference, CreativeWork entity).

    A URL becomes an entity with that URL as @id. Free text becomes a local
    entity ``local_id`` whose description holds the terms of use.
    """
    if value.startswith(("http://", "https://")):
        return _ref(value), {"@id": value, "@type": "CreativeWork", "name": value}
    return _ref(local_id), {"@id": local_id, "@type": "CreativeWork",
                            "name": "Terms of use", "description": value}


def parse_range(text: str) -> tuple[float | None, float | None]:
    """'[0,1]' -> (0.0, 1.0); '>=0' -> (0.0, None); '<=5' -> (None, 5.0)."""
    s = text.replace(" ", "")
    try:
        if s.startswith(">="):
            return float(s[2:]), None
        if s.startswith("<="):
            return None, float(s[2:])
        if s.startswith("[") and s.endswith("]"):
            lo, hi = s[1:-1].split(",")
            return float(lo), float(hi)
    except ValueError:
        pass
    raise ValueError(
        f"Unsupported dimension range {text!r}: use '[lo,hi]', '>=lo' or '<=hi'"
    )


def _duration(seconds: float) -> str:
    if not math.isfinite(seconds):
        raise ValueError(f"duration_seconds is a non-finite number: {seconds}")
    return f"PT{float(seconds)!r}S"


class MediaPackageWriter:
    """
    Write a .mediapkg archive (an RO-Crate 1.2 with the MAVA profile).

    Example
    -------
    ::

        with MediaPackageWriter("out.mediapkg", license="Internal research use") as w:
            w.add_video("v1", "https://example.org/v1.mp4")
            w.add_track("v1", my_track, my_df)
    """

    def __init__(  # noqa: PLR0913
        self,
        path:        str | Path,
        description: str = "",
        created:     datetime | None = None,
        *,
        license:     str,
        name:        str = "MAVA media package",
        package_id:  uuid.UUID | str | None = None,
        publisher:   dict[str, str] | None = None,
    ):
        """
        Initialize writer.

        ``license`` is required and has no default: it states how the package
        may be used. Give a license URL (e.g. a Creative Commons URL) or a
        free-text description of the terms (e.g. "Internal research use,
        departments X and Y, no redistribution"). Free text is written as a
        local ``CreativeWork`` entity, which RO-Crate 1.2 allows.

        ``created`` and ``package_id`` together make the archive
        byte-reproducible. ``package_id`` defaults to a fresh uuid4.
        ``publisher`` is ``{"@id": url, "name": ...}``.
        """
        if not license or not license.strip():
            raise ValueError("license must not be empty: state how the package may be used")
        self.path        = Path(path)
        self.description = description
        self.created     = created
        self.name        = name
        self.package_id  = str(uuid.UUID(str(package_id))) if package_id else str(uuid.uuid4())
        self.license     = license
        self.publisher   = publisher
        self._videos: dict[str, dict] = {}
        self._tracks: dict[str, Track] = {}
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
        *,
        file:             str | Path | None = None,
        file_license:     str | None = None,
    ) -> MediaPackageWriter:
        """Register a video. Must be called before add_track for this video.

        By default the video file stays outside the package and ``src`` says
        where it is. Pass ``file`` to put the video file inside the package
        (stored uncompressed, with its sha256). ``file_license`` gives the
        video file its own terms of use (a URL or free text), separate from
        the package license; without it the package license applies.
        """
        if video_id in self._videos:
            raise ValueError(f"Video '{video_id}' already added")
        if file_license is not None and file is None:
            raise ValueError("file_license needs file: it applies to the included video file")
        if file is not None and not Path(file).is_file():
            raise FileNotFoundError(f"Video file not found: {file}")
        self._videos[video_id] = {
            "src": src, "title": title, "duration_seconds": duration_seconds,
            "width": width, "height": height, "fps": fps,
            "file": Path(file) if file is not None else None,
            "file_license": file_license,
        }
        self._data[video_id] = {}
        return self

    def add_track(
        self,
        video_id: str,
        track:    Track,
        df:       pd.DataFrame,
    ) -> MediaPackageWriter:
        """Add a DataFrame as a track (series) for a video."""
        if video_id not in self._videos:
            raise ValueError(
                f"Unknown video '{video_id}'. Call add_video() first."
            )
        if track.name in self._tracks:
            if self._tracks[track.name].to_dict() != track.to_dict():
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
        for dim in getattr(track, "dimensions", []):
            if dim.range:
                parse_range(dim.range)
        self._data[video_id][track.name] = df[track.columns]
        return self

    # ── metadata ─────────────────────────────────────────────────────────

    def _build_metadata(  # noqa: PLR0912, PLR0915
        self,
        sizes: dict[str, int],
        created: datetime,
        video_files: dict[str, _VideoFile] | None = None,
    ) -> dict:
        video_files = video_files or {}
        graph: list[dict[str, Any]] = [{
            "@id": METADATA_FILE, "@type": "CreativeWork",
            "conformsTo": _ref("https://w3id.org/ro/crate/1.2"), "about": _ref("./"),
        }]
        root: dict[str, Any] = {
            "@id": "./", "@type": "Dataset",
            "conformsTo": _ref(PROFILE_ID),
            "identifier": _ref("#package-id"),
            "name": self.name,
            "description": self.description or self.name,
            "datePublished": created.isoformat(),
        }
        license_ref, license_entity = _license_entity(self.license, "#license")
        root["license"] = license_ref
        if self.publisher:
            root["publisher"] = _ref(self.publisher["@id"])
        root.update({"about": [], "hasPart": [], "mentions": []})
        graph.append(root)
        graph.append({"@id": PROFILE_ID, "@type": ["CreativeWork", "Profile"],
                      "name": f"MAVA media package profile {FORMAT_VERSION}",
                      "version": FORMAT_VERSION})
        graph.append({"@id": "#package-id", "@type": "PropertyValue",
                      "name": "Package UUID", "propertyID": "uuid",
                      "value": f"urn:uuid:{self.package_id}"})
        graph.append(license_entity)
        if self.publisher:
            graph.append({"@type": "Organization", **self.publisher})

        # Order is information: videos and series carry a 0-based `position`
        # (in the order they were added), because RDF does not keep the order
        # of JSON arrays.
        for video_pos, (video_id, meta) in enumerate(self._videos.items()):
            vid = "#" + quote(video_id, safe="")
            video: dict[str, Any] = {"@id": vid, "@type": "VideoObject",
                                     "position": video_pos}
            if meta["title"]:
                video["name"] = meta["title"]
            video["contentUrl"] = meta["src"]
            if meta["width"] is not None:
                video["width"] = str(meta["width"])
            if meta["height"] is not None:
                video["height"] = str(meta["height"])
            if meta["duration_seconds"] is not None:
                video["duration"] = _duration(meta["duration_seconds"])
            if meta["fps"] is not None:
                video["frameRate"] = float(meta["fps"])
            graph.append(video)
            root["about"].append(_ref(vid))

            if video_id in video_files:
                # The video file is inside the package: a File data entity
                # that encodes the VideoObject (the work stays #<video_id>).
                vf = video_files[video_id]
                video["encoding"] = _ref(vf.file_id)
                file_entity: dict[str, Any] = {
                    "@id": vf.file_id, "@type": "File", "name": vf.name,
                    "encodingFormat": vf.media_type,
                    "contentSize": str(vf.size), "sha256": vf.sha256,
                }
                if meta["file_license"] is not None:
                    lic_ref, lic_entity = _license_entity(
                        meta["file_license"], f"#license/{quote(video_id, safe='')}")
                    file_entity["license"] = lic_ref
                    if lic_entity["@id"] not in {e.get("@id") for e in graph}:
                        graph.append(lic_entity)
                graph.append(file_entity)
                root["hasPart"].append(_ref(vf.file_id))

            for series_pos, name in enumerate(self._data[video_id]):
                track = self._tracks[name]
                stype = track.type.split(":")[1]
                fid = self._file_id(video_id, name)
                series: dict[str, Any] = {
                    "@id": fid, "@type": ["File", stype], "name": name,
                    "position": series_pos,
                    "description": track.description or name,
                    "encodingFormat": PARQUET_MEDIA_TYPE,
                    "contentSize": str(sizes[fid]),
                    "about": _ref(vid),
                    "variableMeasured": [],
                }
                interval = getattr(track, "sampling_interval", None)
                if interval is not None:
                    series["samplingInterval"] = float(interval)
                if track.parent is not None:
                    series["hasParent"] = self._file_id(video_id, track.parent)
                if track.tool_data_model:
                    # Kept as in 0.2: {tool name: tool settings}, as JSON text.
                    # Tools as RO-Crate SoftwareApplication entities are a later step.
                    series["toolDataModel"] = json.dumps(track.tool_data_model, sort_keys=True)
                dims = {d.name: d for d in getattr(track, "dimensions", [])}
                fixed = _FIXED_COLUMNS[stype]
                for pos, col in enumerate(track.columns):
                    cid = f"{vid}/{quote(name, safe='')}/{quote(col, safe='')}"
                    prop, dtype = fixed.get(col, _NUMERIC)
                    column: dict[str, Any] = {
                        "@id": cid, "@type": "PropertyValue", "name": col,
                        "position": pos, "propertyID": _ref(prop), "datatype": dtype,
                    }
                    if col in dims:
                        column["@type"] = ["PropertyValue", "Dimension"]
                        if dims[col].description:
                            column["description"] = dims[col].description
                        if dims[col].range:
                            lo, hi = parse_range(dims[col].range)
                            if lo is not None:
                                column["minValue"] = lo
                            if hi is not None:
                                column["maxValue"] = hi
                    series["variableMeasured"].append(_ref(cid))
                    graph.append(column)
                graph.append(series)
                root["hasPart"].append(_ref(fid))

                if not track.derived_from:
                    continue
                # Provenance: this series was derived from other series.
                act_id = f"#create/{quote(video_id, safe='')}/{quote(name, safe='')}"
                action: dict[str, Any] = {
                    "@id": act_id, "@type": "CreateAction",
                    "name": f"Create {name} ({video_id})",
                    "object": _one_or_many([_ref(self._file_id(video_id, d))
                                            for d in track.derived_from]),
                    "result": _ref(fid),
                }
                if track.method:
                    action["derivationMethod"] = track.method
                graph.append(action)
                root["mentions"].append(_ref(act_id))

        if not root["mentions"]:
            del root["mentions"]
        return {"@context": CONTEXT, "@graph": graph}

    @staticmethod
    def _file_id(video_id: str, track_name: str) -> str:
        return f"{quote(video_id, safe='')}/{quote(track_name, safe='')}.parquet"

    def write(self):
        """Write the .mediapkg archive to disk."""
        if not self._videos:
            raise ValueError("No videos added — nothing to write.")

        created = self.created or datetime.now(UTC)
        zip_date_time = created.timetuple()[:6]

        def _writestr(zf: zipfile.ZipFile, name: str, data: bytes | str) -> None:
            info = zipfile.ZipInfo(name, date_time=zip_date_time)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            zf.writestr(info, data)

        payload: dict[str, bytes] = {
            self._file_id(video_id, name): _df_to_parquet_bytes(df)
            for video_id, tracks in self._data.items()
            for name, df in tracks.items()
        }
        sizes = {fid: len(data) for fid, data in payload.items()}
        video_files = {
            video_id: _VideoFile.from_path(video_id, meta["file"])
            for video_id, meta in self._videos.items()
            if meta["file"] is not None
        }
        clash = {vf.file_id for vf in video_files.values()} & set(payload)
        if clash:
            raise ValueError(f"Video file name clashes with a track file: {', '.join(clash)}")
        metadata = self._build_metadata(sizes, created, video_files)
        try:
            metadata_json = json.dumps(metadata, indent=2, ensure_ascii=False,
                                       allow_nan=False) + "\n"
        except ValueError as err:
            raise ValueError(
                "Metadata contains a non-finite number (NaN or infinity), "
                "which JSON cannot represent. Check numeric video metadata "
                "such as fps and duration_seconds."
            ) from err

        with zipfile.ZipFile(self.path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            _writestr(zf, METADATA_FILE, metadata_json)
            for fid, data in payload.items():
                # @ids are URL-encoded paths; ZIP entries are the decoded path.
                _writestr(zf, unquote(fid), data)
            for vf in video_files.values():
                # Videos are already compressed: store them as they are, and
                # stream them so a large file never sits in memory. zipfile
                # switches to ZIP64 on its own because file_size is known.
                info = zipfile.ZipInfo(unquote(vf.file_id), date_time=zip_date_time)
                info.compress_type = zipfile.ZIP_STORED
                info.external_attr = 0o600 << 16
                info.file_size = vf.size
                with vf.path.open("rb") as src, zf.open(info, "w") as dst:
                    shutil.copyfileobj(src, dst, _CHUNK)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None:
            self.write()
        return False


_CHUNK = 1024 * 1024


def sha256_of(stream: IO[bytes]) -> str:
    """sha256 of a binary stream, read in chunks (lowercase hex)."""
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(_CHUNK), b""):
        digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True)
class _VideoFile:
    """A video file that goes inside the package."""
    path: Path
    file_id: str
    name: str
    media_type: str
    size: int
    sha256: str

    @classmethod
    def from_path(cls, video_id: str, path: Path) -> _VideoFile:
        with path.open("rb") as f:
            digest = sha256_of(f)
        media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        return cls(
            path=path,
            file_id=f"{quote(video_id, safe='')}/{quote(path.name, safe='')}",
            name=path.name,
            media_type=media_type,
            size=path.stat().st_size,
            sha256=digest,
        )


def _df_to_parquet_bytes(df: pd.DataFrame) -> bytes:
    table = pa.Table.from_pandas(df, preserve_index=False)
    buf = io.BytesIO()
    pq.write_table(table, buf)
    return buf.getvalue()
