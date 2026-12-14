"""Reader for loading .mediapkg archives (RO-Crate 1.2 + MAVA profile)."""
from __future__ import annotations

import io
import json
import math
import re
import zipfile
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any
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
from .writer import METADATA_FILE

if TYPE_CHECKING:
    from typing import Self

_SERIES_TYPES = ("AnnotationSeries", "AnnotationListSeries", "ObservationSeries", "RegionSeries")
_DURATION_RE = re.compile(r"^PT(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:([\d.eE+-]+)S)?$")


def file_stats(pkg_path: str | Path) -> list[dict]:
    """Size and row count for each Parquet file in a .mediapkg (metadata only)."""
    stats = []
    with zipfile.ZipFile(Path(pkg_path), "r") as zf:
        for info in zf.infolist():
            if not info.filename.endswith(".parquet"):
                continue  # the metadata file and included video files
            meta = pq.read_metadata(io.BytesIO(zf.read(info.filename)))
            stats.append({
                "path": info.filename,
                "rows": meta.num_rows,
                "size_bytes": info.file_size,
                "compressed_bytes": info.compress_size,
            })
    return stats


def as_list(value: Any) -> list:
    """JSON-LD values may be a single item or a list."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def ref_id(value: Any) -> str | None:
    """The @id of a reference given as {"@id": ...} or a plain (coerced) string."""
    return value.get("@id") if isinstance(value, dict) else value


def types_of(entity: dict) -> list[str]:
    return as_list(entity.get("@type"))


def order_key(entity: dict) -> tuple[float, str]:
    """Sort key: the entity's ``position``, then its @id.

    Order is carried by ``position``, never by JSON array order (RDF does not
    keep it). A missing or malformed position sorts last instead of failing;
    the validator reports it.
    """
    pos = entity.get("position")
    if isinstance(pos, int) and not isinstance(pos, bool):
        return (float(pos), str(entity.get("@id", "")))
    return (math.inf, str(entity.get("@id", "")))


def _range_str(col: dict) -> str:
    lo, hi = col.get("minValue"), col.get("maxValue")
    if lo is not None and hi is not None:
        return f"[{lo:g},{hi:g}]"
    if lo is not None:
        return f">={lo:g}"
    if hi is not None:
        return f"<={hi:g}"
    return ""


def parse_duration(text: str) -> float | None:
    m = _DURATION_RE.match(text or "")
    if not m:
        return None
    h, mi, s = (float(x) if x else 0.0 for x in m.groups())
    return h * 3600 + mi * 60 + s


class CrateIndex:
    """Plain-JSON navigation of the flat RO-Crate @graph (no RDF needed)."""

    def __init__(self, metadata: dict):
        self.metadata = metadata
        self.by_id: dict[str, dict] = {e["@id"]: e for e in metadata.get("@graph", [])}
        self.root = self.by_id.get("./", {})
        # result file @id -> CreateActions producing it
        self.actions: dict[str, list[dict]] = {}
        for e in self.by_id.values():
            if "CreateAction" in types_of(e):
                for r in as_list(e.get("result")):
                    self.actions.setdefault(ref_id(r) or "", []).append(e)

    def get(self, value: Any) -> dict:
        return self.by_id.get(ref_id(value) or "", {})

    @property
    def package_id(self) -> str | None:
        value = self.get(self.root.get("identifier")).get("value", "")
        return value.removeprefix("urn:uuid:") or None

    def videos(self) -> list[dict]:
        """VideoObjects the root is about, ordered by ``position``."""
        videos = [self.get(r) for r in as_list(self.root.get("about"))
                  if "VideoObject" in types_of(self.get(r))]
        return sorted(videos, key=order_key)

    def series(self, video_entity_id: str | None = None) -> list[dict]:
        """Series File entities, optionally for one video.

        Ordered by video ``position``, then series ``position`` within the video.
        """
        rank = {v["@id"]: i for i, v in enumerate(self.videos())}
        out = []
        for r in as_list(self.root.get("hasPart")):
            e = self.get(r)
            if not any(t in _SERIES_TYPES for t in types_of(e)):
                continue
            if video_entity_id is None or ref_id(e.get("about")) == video_entity_id:
                out.append(e)
        return sorted(out, key=lambda e: (rank.get(ref_id(e.get("about")) or "", math.inf),
                                          *order_key(e)))

    def columns(self, series: dict) -> list[dict]:
        cols = [self.get(r) for r in as_list(series.get("variableMeasured"))]
        return sorted(cols, key=order_key)

    def series_name(self, ref: Any) -> str:
        """Name of a referenced series; falls back to the file name if dangling."""
        entity_id = ref_id(ref) or ""
        if entity_id in self.by_id:
            return self.by_id[entity_id].get("name", "")
        return unquote(entity_id.rsplit("/", 1)[-1]).removesuffix(".parquet")

    @staticmethod
    def series_type(series: dict) -> str:
        return next((t for t in types_of(series) if t in _SERIES_TYPES), "")

    def track(self, series: dict) -> Track:
        """Rebuild a Track definition from a series File entity."""
        name = series["name"]
        stype = self.series_type(series)
        cols = self.columns(series)
        rel: dict[str, Any] = {}
        if series.get("hasParent"):
            rel["parent"] = self.series_name(series["hasParent"])
        for act in self.actions.get(series["@id"], []):
            # The sources are a set; return them in series (position) order.
            objects = sorted(as_list(act.get("object")),
                             key=lambda o: (order_key(self.get(o))[0], ref_id(o) or ""))
            srcs = [self.series_name(o) for o in objects]
            if srcs:
                rel["derived_from"] = srcs
            if act.get("derivationMethod"):
                rel["method"] = act["derivationMethod"]
        tdm = json.loads(series["toolDataModel"]) if series.get("toolDataModel") else None
        description = series.get("description", "")
        common: dict[str, Any] = {"name": name, "description": description,
                                  "tool_data_model": tdm, **rel}
        if stype in ("ObservationSeries", "RegionSeries"):
            dims = [DimensionSpec(c["name"], c.get("description", ""), _range_str(c))
                    for c in cols if "Dimension" in types_of(c)]
            cls = ObservationSeries if stype == "ObservationSeries" else RegionSeries
            return cls(dimensions=dims, sampling_interval=series.get("samplingInterval"),
                       **common)
        if stype == "AnnotationSeries":
            return AnnotationSeries(**common)
        if stype == "AnnotationListSeries":
            return AnnotationListSeries(**common)
        raise ValueError(f"Unknown series type for '{series.get('@id')}'")


class MediaPackageReader:
    """
    Read .mediapkg archive files.

    Example::

        with MediaPackageReader("corpus.mediapkg") as r:
            df = r.read_track("v001", "emotions")
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._zf: zipfile.ZipFile | None = None
        self._index: CrateIndex | None = None

    def open(self) -> Self:
        """Open the package for reading."""
        if not self.path.exists():
            raise FileNotFoundError(f"Package not found: {self.path}")
        if not zipfile.is_zipfile(self.path):
            raise ValueError(f"Not a valid ZIP archive: {self.path}")
        self._zf = zipfile.ZipFile(self.path, "r")
        self._index = CrateIndex(json.loads(self._zf.read(METADATA_FILE)))
        return self

    def close(self):
        """Close the package file."""
        if self._zf:
            self._zf.close()
            self._zf = None

    @property
    def index(self) -> CrateIndex:
        self._require_open()
        assert self._index is not None
        return self._index

    @property
    def metadata(self) -> dict:
        """The parsed ro-crate-metadata.json."""
        return self.index.metadata

    @property
    def package_id(self) -> str | None:
        """The package UUID (without the ``urn:uuid:`` prefix)."""
        return self.index.package_id

    @property
    def video_ids(self) -> list[str]:
        return [unquote(v["@id"]).removeprefix("#") for v in self.index.videos()]

    @property
    def track_names(self) -> list[str]:
        """All track names across all videos (first-seen order)."""
        return list(dict.fromkeys(s["name"] for s in self.index.series()))

    def video_meta(self, video_id: str) -> dict:
        """Video metadata: id, src, title, width, height, fps, duration_seconds.

        If the video file is inside the package, also ``file`` (its path in
        the package), ``sha256`` and ``size_bytes``.
        """
        v = self._find_video(video_id)
        meta: dict[str, Any] = {"id": video_id, "src": v.get("contentUrl")}
        vf = self.index.get(v.get("encoding"))
        if vf:
            meta["file"] = unquote(vf["@id"])
            meta["sha256"] = vf.get("sha256")
            meta["size_bytes"] = int(vf["contentSize"]) if "contentSize" in vf else None
        if "name" in v:
            meta["title"] = v["name"]
        for key in ("width", "height"):
            if key in v:
                meta[key] = int(v[key])
        if "frameRate" in v:
            meta["fps"] = v["frameRate"]
        if "duration" in v:
            meta["duration_seconds"] = parse_duration(v["duration"])
        return meta

    def track_def(self, track_name: str, video_id: str | None = None) -> Track:
        """Track definition; from ``video_id`` or the first video that has it."""
        for s in self._series_for(video_id):
            if s["name"] == track_name:
                return self.index.track(s)
        raise KeyError(
            f"Track '{track_name}' not found. Available: {', '.join(self.track_names)}"
        )

    def tracks_for_video(self, video_id: str) -> list[str]:
        return [s["name"] for s in self._series_for(video_id)]

    def read_track(self, video_id: str, track_name: str) -> pd.DataFrame:
        """Read a track's data into a DataFrame."""
        self._require_open()
        assert self._zf is not None
        for s in self._series_for(video_id):
            if s["name"] == track_name:
                buf = io.BytesIO(self._zf.read(unquote(s["@id"])))
                return pq.read_table(buf).to_pandas()
        raise KeyError(
            f"Track '{track_name}' not available for video '{video_id}'. "
            f"Available: {', '.join(self.tracks_for_video(video_id))}"
        )

    def open_video(self, video_id: str) -> IO[bytes]:
        """Open the video file inside the package as a binary stream.

        The stream reads from the archive in chunks, so large videos are not
        loaded into memory. Raises ``KeyError`` if the video file is not in
        the package (then ``video_meta(video_id)["src"]`` says where it is).
        """
        self._require_open()
        assert self._zf is not None
        path = self.video_meta(video_id).get("file")
        if path is None:
            raise KeyError(f"The file of video '{video_id}' is not in the package")
        return self._zf.open(path)

    def read_video(self, video_id: str) -> dict[str, pd.DataFrame]:
        return {n: self.read_track(video_id, n) for n in self.tracks_for_video(video_id)}

    def _series_for(self, video_id: str | None) -> list[dict]:
        if video_id is None:
            return self.index.series()
        return self.index.series(self._find_video(video_id)["@id"])

    def _require_open(self):
        if self._zf is None:
            raise RuntimeError(
                "Reader is not open. Use 'with MediaPackageReader(...) as r:' "
                "or call reader.open() first."
            )

    def _find_video(self, video_id: str) -> dict:
        for v in self.index.videos():
            if unquote(v["@id"]).removeprefix("#") == video_id:
                return v
        raise KeyError(
            f"Video '{video_id}' not found. Available: {', '.join(self.video_ids)}"
        )

    def __enter__(self) -> Self:
        return self.open()

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False
