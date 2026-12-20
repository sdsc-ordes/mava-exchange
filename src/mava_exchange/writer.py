"""
Writer for creating .mediapkg archives.

This module provides the MediaPackageWriter class for building .mediapkg files
incrementally by adding videos and their annotation tracks.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import unicodedata
import uuid
import zipfile
from collections.abc import Collection
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Self
from urllib.parse import quote

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .crate import (
    COLUMN_PROPERTIES,
    CRATE_METADATA,
    DIMENSION_PROPERTY,
    MAVA_CONTEXT,
    PARQUET_MEDIA_TYPE,
    PROFILE_IRI,
    PROFILE_VERSION,
    RO_CRATE_SPEC,
)
from .jsonld import RO_CRATE_CONTEXT
from .tracks import Track

#: Video ids and track file names become folder and file names in the ZIP. Lowercase
#: letters, digits, '.', '_' and '-', starting with a letter or digit: no
#: paths ('/', '..'), no hidden files, and no names that differ only in case
#: (one file on macOS and Windows).
_SAFE_NAME = re.compile(r"[a-z0-9][a-z0-9._-]*")



class MediaPackageWriter:
    """
    Write a .mediapkg archive incrementally.

    Use as a context manager (recommended) or call .write() manually.

    Example
    -------
    ::

        with MediaPackageWriter("out.mediapkg", license="Internal research use") as w:
            w.add_video("v1", "https://example.org/v1.mp4")
            w.add_track("v1", my_track, my_df)

    Multiple videos can be added before writing:

    ::

        writer = MediaPackageWriter(
            "corpus.mediapkg",
            license="https://creativecommons.org/licenses/by/4.0/",
        )
        for video_id, src, tracks_and_dfs in my_videos:
            writer.add_video(video_id, src)
            for track, df in tracks_and_dfs:
                writer.add_track(video_id, track, df)
        writer.write()
    """

    def __init__(  # noqa: PLR0913
        self,
        path:        str | Path,
        description: str = "",
        created:     datetime | None = None,
        *,
        license:     str,
        name:        str | None = None,
        package_id:  uuid.UUID | str | None = None,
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
            Creation timestamp recorded in the package (datePublished). When omitted, the
            current UTC time is used at write time. Pass a fixed value to
            produce a byte-reproducible archive — it also fixes the ZIP entry
            timestamps.
        license : str
            Required, no default: how the package may be used. Either a
            license URL (starting with ``http://`` or ``https://``, e.g. a
            Creative Commons license) or a free-text description of the terms
            of use (e.g. ``"Internal research use, departments X and Y, no
            redistribution"``).
        name : str, optional
            Human-readable name of the package. Defaults to the file name
            without extension (``corpus.mediapkg`` -> ``"corpus"``).
        package_id : uuid.UUID or str, optional
            UUID that identifies the package across copies. Defaults to a new
            random UUID. Pass a fixed value together with ``created`` for a
            byte-reproducible archive.

        Raises
        ------
        ValueError
            If ``license`` is empty or ``package_id`` is not a valid UUID.

        Examples
        ________
            >>> with MediaPackageWriter("output.mediapkg", license="Internal use") as w:
                    # ... add videos and tracks
                    # ... and write them at the end of the block ...
        """
        if not license.strip():
            raise ValueError("license must not be empty: state how the package may be used")
        self.path        = Path(path)
        self.license     = license
        self.description = description
        self.created     = created
        self.name        = name or self.path.stem
        self.package_id  = _uuid_text(package_id) if package_id else str(uuid.uuid4())
        self._videos: dict[str, dict] = {}     # video_id → {src, title, duration}
        self._tracks: dict[str, Track] = {}    # file_name → Track
        self._data:   dict[str, dict[str, pd.DataFrame]] = {} # video_id → {file_name → DataFrame}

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
        """
        Register a video. Must be called before add_track for this video.

        Parameters
        ----------
        video_id : str
            Unique identifier for this video. It is the video's folder name in
            the package: lowercase letters, digits, ``.``, ``_`` and ``-``,
            starting with a letter or digit.
        src : str
            URI or path to the video file
        title : str, optional
            Human-readable title
        duration_seconds : float, optional
            Video duration in seconds

        Returns
        -------
        MediaPackageWriter
            Self for method chaining

        Raises
        ------
        ValueError
            If video_id already exists or is not a safe name

        Examples
        ________
            >>> with MediaPackageWriter("output.mediapkg", "A sample media corpus",
            ...                         license="Internal use") as w:
                    w.add_video("video_001", "https://example.org/video.mp4")
        """
        _check_safe_name("video_id", video_id)
        if video_id in self._videos:
            raise ValueError(f"Video '{video_id}' already added")
        self._videos[video_id] = {
            "id":  video_id,
            "src": src,
            **({"title": title} if title else {}),
            **({"width": width} if width is not None else {}),
            **({"height": height} if height is not None else {}),
            **({"fps": fps} if fps is not None else {}),
            **({"duration_seconds": duration_seconds} if duration_seconds else {}),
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

        The DataFrame must contain the columns declared by the track.

        A track is identified by its ``file_name``, its file name in the
        package. Without one, it is derived from the track name: lowercase,
        accents removed, every other run of characters replaced by ``-``
        (``"Face regions"`` -> ``face-regions``); if nothing is left,
        ``series-<hash of the name>``. A file name already used in this video
        gets a number (``shots``, ``shots-2``, ...). The file name is set on
        ``track``, so ``parent`` and ``derived_from`` of other tracks can refer
        to it. The same file name in several videos is the same track: its
        definition, including its name, must be identical (checked).

        Parameters
        ----------
        video_id : str
            Video identifier (must be added first with add_video)
        track : Track
            Track definition (ObservationSeries, AnnotationSeries, or AnnotationListSeries)
        df : pd.DataFrame
            Data with columns matching track.columns

        Returns
        -------
        MediaPackageWriter
            Self for method chaining

        Raises
        ------
        ValueError
            If video_id not found, ``track.file_name`` is not a safe name (see
            ``add_video``) or is already used in this video, the track
            definition conflicts, or columns are missing

        Examples
        ________
            >>> with MediaPackageWriter("output.mediapkg", license="Internal use") as w:
                    w.add_track("video_001", emotions, emotions_df)
        """
        if video_id not in self._videos:
            raise ValueError(
                f"Unknown video '{video_id}'. Call add_video() first."
            )
        in_video = self._data[video_id]
        if track.file_name is None:
            file_name = _file_name(track.name, in_video)
        else:
            file_name = track.file_name
            _check_safe_name("file_name", file_name)
            if file_name in in_video:
                raise ValueError(
                    f"file_name '{file_name}' is already used in video '{video_id}'"
                )

        # If this file name was already registered by another video,
        # check that the definition is consistent
        existing = self._tracks.get(file_name)
        if existing is not None and (
            (existing.name, existing.to_dict()) != (track.name, track.to_dict())
        ):
            raise ValueError(
                f"Track '{file_name}' was already added with a different "
                f"definition. Track definitions must be consistent across videos."
            )

        # Basic column check before accepting the data
        missing = set(track.columns) - set(df.columns)
        if missing:
            raise ValueError(
                f"DataFrame for track '{file_name}' is missing columns: "
                f"{', '.join(sorted(missing))}"
            )

        # Only now that the track is accepted: set its file name and keep it.
        track.file_name = file_name
        self._tracks.setdefault(file_name, track)
        in_video[file_name] = df[track.columns]
        return self

    def _build_crate(
        self,
        created:   datetime,
        files_map: dict[str, dict[str, str]],
        parquet:   dict[str, bytes],
    ) -> dict[str, Any]:
        """ro-crate-metadata.json: an RO-Crate 1.3 conforming to the MAVA profile."""
        license_ref, license_entity = _license_entity(self.license)
        videos = [_video_entity(video_id, meta, position)
                  for position, (video_id, meta) in enumerate(self._videos.items())]
        series: list[dict[str, Any]] = []
        series_and_columns: list[dict[str, Any]] = []   # each series, then its columns
        for video_id, paths in files_map.items():
            for position, (file_name, path) in enumerate(paths.items()):
                track = self._tracks[file_name]
                series.append(_series_entity(
                    track, video_id, file_name, path, len(parquet[path]), position))
                if track.parent is not None:
                    parent_path = _path_in_video(paths, track.parent, video_id, file_name, "parent")
                    series[-1]["hasParent"] = {"@id": parent_path}
                if track.derived_from:
                    series[-1]["derivedFrom"] = _one_or_list([
                        {"@id": _path_in_video(paths, source, video_id, file_name, "source")}
                        for source in track.derived_from])
                if track.method is not None:
                    series[-1]["derivationMethod"] = track.method
                tool_data_models = _tool_data_model_entities(track, video_id, file_name)
                if tool_data_models:
                    series[-1]["hasToolDataModel"] = _one_or_list([
                        {"@id": entity["@id"]} for entity in tool_data_models])
                series_and_columns += [series[-1], *_column_entities(track, video_id, file_name),
                                       *tool_data_models]
        root: dict[str, Any] = {
            "@id": "./",
            "@type": "Dataset",
            "conformsTo": {"@id": PROFILE_IRI},
            "identifier": {"@id": "#package-id"},
            "name": self.name,
            "description": self.description or self.name,
            "datePublished": created.isoformat(),
            "license": license_ref,
            "about": _one_or_list([{"@id": video["@id"]} for video in videos]),
        }
        if series:
            root["hasPart"] = _one_or_list([{"@id": entity["@id"]} for entity in series])
        return {
            "@context": [RO_CRATE_CONTEXT, MAVA_CONTEXT],
            "@graph": [
                {
                    "@id": CRATE_METADATA,
                    "@type": "CreativeWork",
                    "conformsTo": {"@id": RO_CRATE_SPEC},
                    "about": {"@id": "./"},
                },
                root,
                {
                    "@id": PROFILE_IRI,
                    "@type": ["CreativeWork", "Profile"],
                    "name": f"MAVA media package profile {PROFILE_VERSION}",
                    "version": PROFILE_VERSION,
                },
                {
                    "@id": "#package-id",
                    "@type": "PropertyValue",
                    "name": "Package UUID",
                    "propertyID": "uuid",
                    "value": f"urn:uuid:{self.package_id}",
                },
                license_entity,
                *videos,
                *series_and_columns,
            ],
        }

    def write(self):
        """
        Write the .mediapkg archive to disk.

        Raises
        ------
        ValueError
            If no videos have been added, or if ro-crate-metadata.json would
            contain a non-finite number (NaN or infinity)

        Examples
        ________
            >>> with MediaPackageWriter("output.mediapkg", license="Internal use") as w:
                    # ... add videos and tracks ...
                    w.write()
        """
        if not self._videos:
            raise ValueError("No videos added — nothing to write.")

        created = self.created or datetime.now(UTC)
        # ZIP date_time supports only years >= 1980; created is always later.
        zip_date_time = created.timetuple()[:6]

        def _writestr(zf: zipfile.ZipFile, name: str, data: bytes | str) -> None:
            # Use an explicit ZipInfo so the entry timestamp is deterministic
            # (driven by `created`) rather than the wall clock at write time.
            info = zipfile.ZipInfo(name, date_time=zip_date_time)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            zf.writestr(info, data)

        files_map: dict[str, dict[str, str]] = {
            video_id: {
                file_name: f"{video_id}/{file_name}.parquet"
                for file_name in tracks
            }
            for video_id, tracks in self._data.items()
        }

        # Encode the Parquet files and the metadata before opening the
        # archive, so a package that cannot be written leaves no partial file
        # behind. The crate records each file's size.
        parquet = {
            files_map[video_id][file_name]: _df_to_parquet_bytes(df)
            for video_id, tracks in self._data.items()
            for file_name, df in tracks.items()
        }
        crate = self._build_crate(created, files_map, parquet)
        try:
            # The validator rejects NaN and Infinity, which are not valid
            # JSON; refuse to write them rather than produce an invalid package.
            crate_json = json.dumps(crate, indent=2, allow_nan=False)
        except ValueError as err:
            raise ValueError(
                "ro-crate-metadata.json would contain a non-finite number (NaN or infinity), "
                "which JSON cannot represent. Check numeric video metadata "
                "such as fps and duration_seconds."
            ) from err

        with zipfile.ZipFile(
            self.path, "w", compression=zipfile.ZIP_DEFLATED
        ) as zf:

            for path, data in parquet.items():
                _writestr(zf, path, data)

            _writestr(zf, CRATE_METADATA, crate_json)

    # Context manager support
    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None:
            self.write()
        return False


def _video_entity(video_id: str, meta: dict[str, Any], position: int) -> dict[str, Any]:
    """
    A video as a VideoObject entity ``#<video_id>``.

    ``position`` is the video's 0-based order in the package (the order of
    ``add_video`` calls): RDF does not keep the order of JSON arrays.
    Optional metadata is left out when it was not given. Without a title, the
    video is named after its id (RO-Crate entities should have a name).
    """
    video: dict[str, Any] = {
        "@id": f"#{video_id}",
        "@type": "VideoObject",
        "position": position,
        "name": meta.get("title") or video_id,
        "contentUrl": meta["src"],
    }
    # Numbers are written as strings, as RO-Crate does (e.g. contentSize).
    if "width" in meta:
        video["width"] = str(meta["width"])
    if "height" in meta:
        video["height"] = str(meta["height"])
    if "duration_seconds" in meta:
        video["duration"] = f"PT{_decimal_text(meta['duration_seconds'], 'duration_seconds')}S"
    if "fps" in meta:
        video["frameRate"] = _decimal_text(meta["fps"], "fps")
    return video


def _series_entity(  # noqa: PLR0913
    track: Track, video_id: str, file_name: str, path: str, size: int, position: int,
) -> dict[str, Any]:
    """
    A track of one video as a Parquet File entity, typed with its series class.

    The @id is the file's path in the package (file names are safe, so no
    encoding is needed). ``position`` is the series' 0-based order within its
    video (the order of ``add_track`` calls).
    """
    series: dict[str, Any] = {
        "@id": path,
        "@type": ["File", track.type.removeprefix("mava:")],
        "position": position,
        "name": track.name,
        "fileName": file_name,
        "description": track.description or track.name,
        "encodingFormat": PARQUET_MEDIA_TYPE,
        "contentSize": str(size),
        "about": {"@id": f"#{video_id}"},
        "variableMeasured": _one_or_list(
            [{"@id": _column_id(video_id, file_name, column)} for column in track.columns]),
    }
    interval = getattr(track, "sampling_interval", None)
    if interval is not None:
        series["samplingInterval"] = float(interval)
    return series


def _path_in_video(
    paths: dict[str, str], name: str, video_id: str, file_name: str, role: str,
) -> str:
    """
    The file of track ``name`` (a file name) in the same video, which a track refers to.

    A track refers to other tracks by file name (its parent, its sources), and
    in ro-crate-metadata.json that is the file of that track in the same video:
    so it must be added to that video too.
    """
    if name not in paths:
        raise ValueError(
            f"Track '{file_name}' of video '{video_id}': its {role} '{name}' "
            f"is not added to video '{video_id}'"
        )
    return paths[name]


def _column_entities(track: Track, video_id: str, file_name: str) -> list[dict[str, Any]]:
    """
    The Parquet columns of a track of one video, as PropertyValue entities.

    ``position`` is the column's 0-based place in the Parquet file;
    ``propertyID`` the MAVA property the column holds (by series type). A
    dimension column is also typed Dimension, with its description and range.
    """
    properties = COLUMN_PROPERTIES[track.type]
    dimensions = {dim.name: dim for dim in getattr(track, "dimensions", [])}
    entities = []
    for position, column in enumerate(track.columns):
        entity: dict[str, Any] = {
            "@id": _column_id(video_id, file_name, column),
            "@type": "PropertyValue",
            "name": column,
            "position": position,
            "propertyID": {"@id": properties.get(column, DIMENSION_PROPERTY)},
        }
        if column in dimensions:
            dim = dimensions[column]
            entity["@type"] = ["PropertyValue", "Dimension"]
            if dim.description:
                entity["description"] = dim.description
            if dim.range:
                entity.update(_range_fields(dim.range))
        entities.append(entity)
    return entities


def _tool_data_model_entities(
    track: Track, video_id: str, file_name: str,
) -> list[dict[str, Any]]:
    """
    The track's tool_data_model as one ToolDataModel entity per tool.

    The @id is #<video_id>/<file name>/tool-data-model/<tool name>, as in the
    RDF export; a tool name may be any text, so it is percent-encoded. The
    metadata is written as compact JSON text with sorted keys, so it is stable.
    RO-Crate asks every entity for a schema.org type and a name: it is also a
    StructuredValue (structured data belonging to the series), named
    "<tool name> data model".
    """
    return [
        {
            "@id": f"#{video_id}/{file_name}/tool-data-model/{quote(tool, safe='')}",
            "@type": ["StructuredValue", "ToolDataModel"],
            "name": f"{tool} data model",
            "toolName": tool,
            "toolDataModelMetadata": json.dumps(
                metadata, sort_keys=True, separators=(",", ":"), allow_nan=False),
        }
        for tool, metadata in (track.tool_data_model or {}).items()
    ]


def _range_fields(text: str) -> dict[str, Any]:
    """
    A dimension's value range as entity fields.

    "[lo,hi]", ">=lo" and "<=hi" (spaces allowed) become minValue / maxValue;
    any other text, such as "categorical", is kept as valueRange.
    """
    compact = text.replace(" ", "")
    try:
        if compact.startswith(">="):
            fields = {"minValue": float(compact[2:])}
        elif compact.startswith("<="):
            fields = {"maxValue": float(compact[2:])}
        elif compact.startswith("[") and compact.endswith("]"):
            low, high = compact[1:-1].split(",")
            fields = {"minValue": float(low), "maxValue": float(high)}
        else:
            fields = {}
    except ValueError:
        fields = {}
    # float() also reads "inf" and "nan", which JSON cannot hold.
    if not fields or not all(math.isfinite(value) for value in fields.values()):
        return {"valueRange": text}
    return fields


def _column_id(video_id: str, file_name: str, column: str) -> str:
    """
    The @id of a column: #<video_id>/<file name>/<column>.

    Video ids and file names are safe names; a column name may be any text,
    so it is percent-encoded.
    """
    return f"#{video_id}/{file_name}/{quote(column, safe='')}"


def _file_name(name: str, taken: Collection[str]) -> str:
    """
    A safe file name for a track named ``name``, not in ``taken``.

    Lowercase, accents removed (NFKD), every other run of characters replaced
    by '-' and trimmed. If nothing is left (e.g. a name in Chinese), it is
    ``series-`` and the first 8 hex digits of the name's SHA-256, the same on
    every export. A taken name gets a number: ``shots``, ``shots-2``, ...
    """
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9._-]+", "-", plain.lower()).strip("-._")
    if not base:
        base = "series-" + hashlib.sha256(name.encode()).hexdigest()[:8]
    candidate, number = base, 2
    while candidate in taken:
        candidate = f"{base}-{number}"
        number += 1
    return candidate


def _check_safe_name(what: str, value: str) -> None:
    """Raise ValueError unless value can be a folder or file name in the ZIP."""
    if not _SAFE_NAME.fullmatch(value):
        raise ValueError(
            f"{what} must use only lowercase letters, digits, '.', '_' or '-', "
            f"starting with a letter or digit: {value!r}"
        )


def _decimal_text(value: float, field: str) -> str:
    """
    A number as decimal text, never with an exponent (1e-05 -> "0.00001").

    ISO 8601 durations and xsd:decimal do not allow exponents.
    """
    if not math.isfinite(value):
        raise ValueError(f"{field} is a non-finite number (NaN or infinity): {value}")
    return format(Decimal(repr(float(value))), "f")


def _one_or_list(refs: list[dict[str, str]]) -> dict[str, str] | list[dict[str, str]]:
    """A single reference on its own, several as a list (RO-Crate unpacks single-item arrays)."""
    return refs[0] if len(refs) == 1 else refs


def _license_entity(value: str) -> tuple[dict[str, str], dict[str, str]]:
    """
    The license as (reference for the root, CreativeWork entity).

    A URL is the entity's @id. Free text becomes the local entity ``#license``
    whose description holds the terms of use.
    """
    if value.startswith(("http://", "https://")):
        return {"@id": value}, {"@id": value, "@type": "CreativeWork", "name": value}
    return {"@id": "#license"}, {
        "@id": "#license",
        "@type": "CreativeWork",
        "name": "Terms of use",
        "description": value,
    }


def _uuid_text(value: uuid.UUID | str) -> str:
    """A UUID as lowercase text; raise ValueError for anything else."""
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise ValueError(f"package_id must be a UUID, got {value!r}") from None


def _df_to_parquet_bytes(df: pd.DataFrame) -> bytes:
    table = pa.Table.from_pandas(df, preserve_index=False)
    buf = io.BytesIO()
    pq.write_table(table, buf)
    return buf.getvalue()
