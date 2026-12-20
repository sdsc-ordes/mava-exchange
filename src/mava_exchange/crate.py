"""
The .mediapkg format as an RO-Crate: names, IRIs and files shared by the
writer, the validator and the reader.
"""

import json
import re
from pathlib import Path
from typing import Any

from .namespaces import MAVA_NS

#: The RO-Crate metadata file at the root of the package.
CRATE_METADATA = "ro-crate-metadata.json"

#: RO-Crate version the metadata file conforms to.
RO_CRATE_SPEC = "https://w3id.org/ro/crate/1.3"

#: MAVA profile the root data entity conforms to.
PROFILE_VERSION = "0.3"
PROFILE_IRI = f"https://w3id.org/mava/profile/{PROFILE_VERSION}"

#: SHACL shapes of the MAVA profile (package data).
PROFILE_SHAPES = Path(__file__).resolve().parent / "profile" / "shapes.ttl"

#: Media type of the Parquet series files (IANA).
PARQUET_MEDIA_TYPE = "application/vnd.apache.parquet"

#: Terms the MAVA profile adds to the RO-Crate context. frameRate reuses the
#: W3C Ontology for Media Resources; it is a decimal, so the writer writes it
#: as a string ("29.97"), which every JSON-LD parser reads as a valid decimal.
#: The series classes, fileName (a series' key and file name), samplingInterval,
#: Dimension (the type of a dimension
#: column), valueRange (a value range given as text), hasParent (the series
#: a series lives under), derivedFrom (the series a series is computed from),
#: derivationMethod (how) and ToolDataModel with its properties (a tool's record
#: of the data model a series came from) are MAVA ontology terms. The tool's
#: metadata is a JSON text typed rdf:JSON: a crate holds no nested objects.
MAVA_CONTEXT = {
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "ma": "http://www.w3.org/ns/ma-ont#",
    "mava": MAVA_NS,
    "frameRate": {"@id": "ma:frameRate", "@type": "xsd:decimal"},
    "AnnotationSeries": "mava:AnnotationSeries",
    "AnnotationListSeries": "mava:AnnotationListSeries",
    "ObservationSeries": "mava:ObservationSeries",
    "RegionSeries": "mava:RegionSeries",
    "fileName": "mava:fileName",
    "samplingInterval": {"@id": "mava:samplingInterval", "@type": "xsd:double"},
    "Dimension": "mava:Dimension",
    "valueRange": "mava:valueRange",
    "hasParent": "mava:hasParent",
    "derivedFrom": "mava:derivedFrom",
    "derivationMethod": "mava:derivationMethod",
    "ToolDataModel": "mava:ToolDataModel",
    "hasToolDataModel": "mava:hasToolDataModel",
    "toolName": "mava:toolName",
    "toolDataModelMetadata": {"@id": "mava:toolDataModelMetadata", "@type": "rdf:JSON"},
}

#: The JSON-LD context of manifest.json: Parquet column names -> ontology terms.
JSONLD_CONTEXT = {
    "@context": {
        "xsd":  "http://www.w3.org/2001/XMLSchema#",
        "mava": MAVA_NS,
        "start_seconds": {"@id": "mava:atTime",       "@type": "xsd:double"},
        "end_seconds":   {"@id": "mava:endTime",      "@type": "xsd:double"},
        "annotations":   {"@id": "mava:stringValue",  "@type": "xsd:string"},
        "numericValue":  {"@id": "mava:numericValue",  "@type": "xsd:double"},
        # RegionSeries geometry / score (mapped to dedicated ontology terms)
        "x":          {"@id": "mava:x",              "@type": "xsd:double"},
        "y":          {"@id": "mava:y",              "@type": "xsd:double"},
        "w":          {"@id": "mava:width",          "@type": "xsd:double"},
        "h":          {"@id": "mava:height",         "@type": "xsd:double"},
        "det_score":  {"@id": "mava:detectionScore", "@type": "xsd:double"},
        # RegionSeries identity columns
        "cluster_id": {"@id": "mava:clusterId",      "@type": "xsd:integer"},
        "label":      {"@id": "mava:identityLabel",  "@type": "xsd:string"},
    }
}

#: The MAVA property a fixed column holds, per series type: the column's
#: propertyID. Any other column is a dimension (see DIMENSION_PROPERTY).
COLUMN_PROPERTIES: dict[str, dict[str, str]] = {
    "mava:AnnotationSeries": {
        "start_seconds": "mava:startTime",
        "end_seconds": "mava:endTime",
        "annotations": "mava:stringValue",
    },
    "mava:AnnotationListSeries": {
        "start_seconds": "mava:startTime",
        "end_seconds": "mava:endTime",
        "annotations": "mava:listValue",
    },
    "mava:ObservationSeries": {
        "start_seconds": "mava:atTime",
    },
    "mava:RegionSeries": {
        "start_seconds": "mava:atTime",
        "x": "mava:x",
        "y": "mava:y",
        "w": "mava:width",
        "h": "mava:height",
        "det_score": "mava:detectionScore",
        "cluster_id": "mava:clusterId",
        "label": "mava:identityLabel",
    },
}

#: The MAVA property of a dimension column (one measured quantity).
DIMENSION_PROPERTY = "mava:numericValue"


# ─────────────────────────────────────────────
# Reading a crate (reader and validator)
# ─────────────────────────────────────────────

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


class CrateIndex:
    """
    ro-crate-metadata.json read as plain JSON.

    An RO-Crate is a flat list of entities that refer to each other by @id,
    so no RDF is needed: the videos are the root's about, the series its
    hasPart, each about one video. Order comes from position.
    """

    def __init__(self, metadata: dict) -> None:
        self.metadata = metadata
        self.entities = {entity["@id"]: entity for entity in metadata["@graph"]}
        self.root = root = self.entities[_ref(self.entities[CRATE_METADATA]["about"])]
        videos = _by_position([self.entities[_ref(r)] for r in _as_list(root.get("about"))])
        parts = [self.entities[_ref(r)] for r in _as_list(root.get("hasPart"))]
        series = [part for part in parts
                  if any(t in _SERIES_CLASSES for t in _as_list(part.get("@type")))]
        #: video id -> VideoObject entity
        self.videos = {video["@id"].removeprefix("#"): video for video in videos}
        #: video id -> file name -> series entity, both in position order
        self.series = {
            video_id: {s["fileName"]: s for s in _by_position(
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
        """A series entity as the manifest's track entry (reader and validator use it)."""
        series_class = next(
            (t for t in _as_list(series.get("@type")) if t in _SERIES_CLASSES), "")
        columns = _by_position([self.entities[_ref(r)]
                                for r in _as_list(series.get("variableMeasured"))])
        d: dict[str, Any] = {
            "type": f"mava:{series_class}" if series_class else "",
            "name": series.get("name", ""),
            "description": series.get("description", ""),
            "columns": [column["name"] for column in columns],
        }
        dimensions = {
            column["name"]: {"description": column.get("description", ""),
                             "range": _range_text(column)}
            for column in columns if "Dimension" in _as_list(column.get("@type"))
        }
        if dimensions:
            d["dimensions"] = dimensions
        if "samplingInterval" in series:
            d["sampling_interval_seconds"] = series["samplingInterval"]
        if "hasParent" in series:
            d["parent"] = self.entities[_ref(series["hasParent"])]["fileName"]
        sources = _as_list(series.get("derivedFrom"))
        if sources:
            d["derived_from"] = [self.entities[_ref(source)]["fileName"] for source in sources]
        if "derivationMethod" in series:
            d["method"] = series["derivationMethod"]
        models = [self.entities[_ref(r)] for r in _as_list(series.get("hasToolDataModel"))]
        if models:
            d["tool_data_model"] = {
                model["toolName"]: json.loads(model.get("toolDataModelMetadata", "{}"))
                for model in models
            }
        return d

    def manifest(self) -> dict:
        """
        The crate in the shape of manifest.json.

        The version is the version of the MAVA profile the crate conforms to;
        ontology and context are this library's, as the writer wrote them.
        Tracks are keyed by file name, each defined as in the first video that
        has it; its name is in the track entry.
        """
        profile = next((_ref(r) for r in _as_list(self.root.get("conformsTo"))
                        if "/mava/profile/" in _ref(r)), "")
        tracks: dict[str, dict] = {}
        for by_file_name in self.series.values():
            for file_name, series in by_file_name.items():
                if file_name not in tracks:
                    tracks[file_name] = self.track_dict(series)
        return {
            "version": profile.rsplit("/", 1)[-1],
            "created": self.root.get("datePublished", ""),
            "description": self.root.get("description", ""),
            "ontology": MAVA_NS,
            "context": JSONLD_CONTEXT,
            "tracks": tracks,
            "videos": [
                {**self.video_meta(video_id),
                 "files": {file_name: series["@id"]
                           for file_name, series in by_file_name.items()}}
                for video_id, by_file_name in self.series.items()
            ],
        }
