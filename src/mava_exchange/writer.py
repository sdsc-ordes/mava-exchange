"""
Writer for creating .mediapkg archives.

A .mediapkg is an attached RO-Crate 1.2 (ZIP) conforming to the MAVA profile:
``ro-crate-metadata.json`` at the root plus one Parquet file per series.
"""
from __future__ import annotations

import io
import json
import math
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self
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

        with MediaPackageWriter("out.mediapkg") as w:
            w.add_video("v1", "https://example.org/v1.mp4")
            w.add_track("v1", my_track, my_df)
    """

    def __init__(  # noqa: PLR0913
        self,
        path:        str | Path,
        description: str = "",
        created:     datetime | None = None,
        *,
        name:        str = "MAVA media package",
        package_id:  uuid.UUID | str | None = None,
        license:     str = "NOASSERTION",
        publisher:   dict[str, str] | None = None,
    ):
        """
        Initialize writer.

        ``created`` and ``package_id`` together make the archive
        byte-reproducible. ``package_id`` defaults to a fresh uuid4.
        ``license`` is a URL (emitted as an entity) or free text; RO-Crate
        requires one, so the default is the SPDX-style "NOASSERTION".
        ``publisher`` is ``{"@id": url, "name": ...}``.
        """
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
        self._tools:  dict[str, dict[str, str]] = {}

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
        self._videos[video_id] = {
            "src": src, "title": title, "duration_seconds": duration_seconds,
            "width": width, "height": height, "fps": fps,
        }
        self._data[video_id] = {}
        return self

    def add_tool(self, tool_id: str, name: str, url: str, version: str) -> MediaPackageWriter:
        """Describe a tool referenced by a track's ``tool_data_model`` key.

        RO-Crate requires ``url`` and ``version`` for every SoftwareApplication.
        """
        self._tools[tool_id] = {"name": name, "url": url, "version": version}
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
        self, sizes: dict[str, int], created: datetime
    ) -> dict:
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
        license_is_url = self.license.startswith(("http://", "https://"))
        root["license"] = _ref(self.license) if license_is_url else self.license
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
        if license_is_url:
            graph.append({"@id": self.license, "@type": "CreativeWork",
                          "name": self.license})
        if self.publisher:
            graph.append({"@type": "Organization", **self.publisher})

        terms: dict[str, None] = {}
        tools_used: dict[str, None] = {}
        for video_id, meta in self._videos.items():
            vid = "#" + quote(video_id, safe="")
            video: dict[str, Any] = {"@id": vid, "@type": "VideoObject"}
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

            for name in self._data[video_id]:
                track = self._tracks[name]
                stype = track.type.split(":")[1]
                fid = self._file_id(video_id, name)
                series: dict[str, Any] = {
                    "@id": fid, "@type": ["File", stype], "name": name,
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
                dims = {d.name: d for d in getattr(track, "dimensions", [])}
                fixed = _FIXED_COLUMNS[stype]
                for pos, col in enumerate(track.columns):
                    cid = f"{vid}/{quote(name, safe='')}/{quote(col, safe='')}"
                    prop, dtype = fixed.get(col, _NUMERIC)
                    column: dict[str, Any] = {
                        "@id": cid, "@type": "PropertyValue", "name": col,
                        "position": pos, "propertyID": _ref(prop), "datatype": dtype,
                    }
                    terms[prop] = None
                    terms[dtype] = None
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

                tools = track.tool_data_model or {}
                if not (track.derived_from or tools):
                    continue
                if track.derived_from:
                    obj = _one_or_many([_ref(self._file_id(video_id, d))
                                        for d in track.derived_from])
                else:
                    obj = _ref(vid)
                base_id = f"#create/{quote(video_id, safe='')}/{quote(name, safe='')}"
                pairs: list[tuple[str | None, Any]] = list(tools.items()) or [(None, None)]
                for tool, md in pairs:
                    act_id = (base_id if len(pairs) == 1
                              else f"{base_id}/{quote(tool or '', safe='')}")
                    action: dict[str, Any] = {
                        "@id": act_id, "@type": "CreateAction",
                        "name": f"Create {name} ({video_id})",
                        "object": obj, "result": _ref(fid),
                    }
                    if track.derived_from and track.method:
                        action["derivationMethod"] = track.method
                    if tool is not None:
                        action["instrument"] = _ref("#" + quote(tool, safe=""))
                        action["toolDataModel"] = json.dumps(md, sort_keys=True)
                        tools_used[tool] = None
                    graph.append(action)
                    root["mentions"].append(_ref(act_id))

        for tool in tools_used:
            if tool not in self._tools:
                raise ValueError(
                    f"Tool '{tool}' is used in a tool_data_model but not described: "
                    f"call add_tool('{tool}', name, url, version) first."
                )
            graph.append({"@id": "#" + quote(tool, safe=""), "@type": "SoftwareApplication",
                          **self._tools[tool]})
        for term in terms:
            local = term.split(":", 1)[1]
            graph.append({"@id": term, "@type": "DefinedTerm",
                          "name": local, "termCode": local})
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
        metadata = self._build_metadata(sizes, created)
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
