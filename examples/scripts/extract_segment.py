# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml"]
# ///
"""
Build example INPUT from short segments of real platform exports.

This is a data-preparation script, NOT part of the library. It reads the raw
TIBAVA exports from the private media repository (`$MAVA_MEDIA/raw/<source>/`,
default `examples/media/`) and writes small, committed example inputs to
`examples/input/<source>/`. What to extract — excerpts, tracks, derivations —
is decided in `examples/sources.yml`, not here.

Two complementary real examples are produced:

  - `tagesschau`  — a rich HIERARCHY example (Shots ⊃ Shot Sizes ⊃ …, audio under
    the transcript, Face Emotions ⊃ 7 emotions, a named anchor, a human-edited
    second segmentation). Derivations: argmax / cluster_to_scalar / manual.
    No bounding boxes (this export has none).
  - `silent_child` — the SPATIAL example: real face bounding boxes
    (`RegionSeries`) with a resolved `cluster_id` per detection, plus a little
    hierarchy context (person presence derived from the regions).

The track tree is built faithfully from each export's `timelines.yml`
(`parent` ← `parent_id`, type ← node type). The `derivations` in sources.yml add
the `derived_from` / `method` edges that the raw dumps don't record explicitly.

Each track's row data is written to `<track-slug>.tsv`, so the downstream
transform can wire track → file 1:1 by name.

It does NOT produce a `.mediapkg` — that is `just example`.

Run:
    just examples::extract     # or: uv run examples/scripts/extract_segment.py
"""

from __future__ import annotations

import csv
import io
import itertools
import re
import zipfile
from pathlib import Path

import yaml
from cut_clips import INPUT_ROOT, RAW, REPO, clip_size

# Dense single-value tracks: a nicer dimension/column name than the default.
DIM_NAME = {
    "rms_volume": "rms",
    "shot_density": "density",
    "video_brightness": "brightness",
}
DIM_RANGE = {"rms": ">=0"}
DEFAULT_DIM = "score"

# Minimum component count for an annotation value to be treated as a vector.
VECTOR_MIN = 2
# Component count that maps to named RGB dimensions.
RGB_COMPONENTS = 3

# ─────────────────────────────────────────────
# Per-source configuration (examples/sources.yml)
# ─────────────────────────────────────────────

SOURCES_YML = REPO / "examples" / "sources.yml"


def load_sources() -> dict[str, dict]:
    """Read examples/sources.yml; windows become (start, end) tuples."""
    sources = yaml.safe_load(SOURCES_YML.read_text())
    sources.pop("corpus", None)
    for cfg in sources.values():
        win = cfg["window"]
        cfg["window"] = (float(win["start"]), float(win["end"]))
        cfg.setdefault("include", None)
        cfg.setdefault("derivations", {})
        cfg.setdefault("regions", None)
    return sources


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────


def slug(name: str) -> str:
    s = name.lower().replace("(s)", "s")
    s = re.sub(r"[^a-z0-9]+", "_", s)
    return s.strip("_")


def numbers(val: str | None) -> list[str]:
    return re.findall(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", val or "")


def read_tsv(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        return list(reader.fieldnames or []), list(reader)


def write_tsv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames, delimiter="\t", lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    # An empty trailing column (e.g. a blank `label` / `annotations`) leaves the
    # line ending in a tab; strip per-line trailing whitespace so the output is
    # already clean and the trailing-whitespace pre-commit hook is a no-op.
    cleaned = "".join(line.rstrip() + "\n" for line in buf.getvalue().splitlines())
    path.write_text(cleaned)


def unzip_yaml(zip_path: Path, member: str) -> dict:
    with zipfile.ZipFile(zip_path) as zf:
        return yaml.safe_load(zf.read(member))


# ─────────────────────────────────────────────
# Track building
# ─────────────────────────────────────────────


def dense_dims(annotation_value: str) -> dict[str, dict]:
    """Decide ObservationSeries dimensions from a sample annotation value."""
    nums = numbers(annotation_value)
    if len(nums) >= VECTOR_MIN:  # vector (e.g. dominant color "[r g b]")
        names = (
            ["r", "g", "b"]
            if len(nums) == RGB_COMPONENTS
            else [f"c{i}" for i in range(len(nums))]
        )
        return {n: {"description": f"Component {n}", "range": "[0,1]"} for n in names}
    return {}  # scalar — caller fills the single dim


def detect_interval(rows: list[dict]) -> float | None:
    """Median gap between consecutive samples — the real sampling interval."""
    ts = sorted(float(r["start in seconds"]) for r in rows)
    diffs = sorted(round(b - a, 4) for a, b in itertools.pairwise(ts) if b > a)
    return diffs[len(diffs) // 2] if diffs else None


def slice_rows(
    rows: list[dict], window: tuple[float, float], *, interval: bool
) -> list[dict]:
    """Keep the rows that fall inside the window.

    Samples are kept when their time is inside [w0, w1]. Intervals are kept
    when they overlap the window, and trimmed at its edges, so that no interval
    runs past the end (or starts before the beginning) of the cut clip.
    Untrimmed rows keep their original values.
    """
    w0, w1 = window
    out = []
    for r in rows:
        start = float(r["start in seconds"])
        if not interval:
            if w0 <= start <= w1:
                out.append(r)
            continue
        end = start + float(r["duration in seconds"])
        if end <= w0 or start >= w1:
            continue
        if start >= w0 and end <= w1:
            out.append(r)
            continue
        new_start, new_end = max(start, w0), min(end, w1)
        out.append({
            **r,
            "start in seconds": f"{new_start:g}",
            "duration in seconds": f"{new_end - new_start:g}",
        })
    return out


def load_list(path: Path, key: str) -> list[dict]:
    """Load a TIBAVA export list, which may be wrapped as ``{key: [...]}``."""
    data = yaml.safe_load(path.read_text())
    return data if isinstance(data, list) else data.get(key, data)


def tool_data_model(node: dict, result_types: dict[str, str]) -> dict | None:
    """TIBAVA's own data model for a plugin-result node, e.g. SCALAR or RGB_HIST.

    Read from the result the node points to in plugin_run_results.yml, so a
    TIBAVA import can restore it. Hand-made annotation nodes have none.
    """
    result_type = result_types.get(node.get("plugin_run_result_id") or "")
    return {"tibava": {"model": result_type}} if result_type else None


def build_from_timelines(cfg: dict, raw: Path, tsv: Path, out: Path) -> dict[str, dict]:
    timelines = load_list(raw / "timelines.yml", "timelines")
    results = load_list(raw / "plugin_run_results.yml", "plugin_run_results")
    result_types = {r["id"]: r["type"] for r in results}
    by_id = {t["id"]: t for t in timelines}
    include = cfg["include"]
    window = cfg["window"]
    tracks: dict[str, dict] = {}

    for node in timelines:
        name = node["name"]
        if include is not None and name not in include:
            continue
        src_tsv = tsv / f"{name}.tsv"
        if not src_tsv.exists():
            print(f"  skip {name!r}: no TSV (e.g. numpy-only result)")
            continue

        node_slug = slug(name)
        parent_id = node.get("parent_id")
        parent = slug(by_id[parent_id]["name"]) if parent_id in by_id else None
        ntype = node.get("type")
        interval = ntype in ("ANNOTATION", "TRANSCRIPT")

        _fields, rows = read_tsv(src_tsv)
        kept = slice_rows(rows, window, interval=interval)
        # Rebase to 0 (so a clip cut at the window start lines up) and keep only
        # the columns the build step uses (drop absolute hh:mm:ss timecodes).
        off = window[0]
        if interval:
            out_fields = ["start in seconds", "duration in seconds", "annotations"]
            out_rows = [
                {
                    "start in seconds": f"{float(r['start in seconds']) - off:g}",
                    "duration in seconds": r.get("duration in seconds", ""),
                    "annotations": r.get("annotations", "") or "",
                }
                for r in kept
            ]
        else:
            out_fields = ["start in seconds", "annotations"]
            out_rows = [
                {
                    "start in seconds": f"{float(r['start in seconds']) - off:g}",
                    "annotations": r.get("annotations", "") or "",
                }
                for r in kept
            ]
        write_tsv(out / f"{node_slug}.tsv", out_fields, out_rows)

        entry: dict = {"description": name, "parent": parent}
        if interval:
            entry = {"type": "mava:AnnotationSeries", **entry}
        else:
            dims = dense_dims(rows[0]["annotations"] if rows else "")
            if not dims:
                dim = DIM_NAME.get(node_slug, DEFAULT_DIM)
                dims = {
                    dim: {"description": name, "range": DIM_RANGE.get(dim, "[0,1]")}
                }
            entry = {
                "type": "mava:ObservationSeries",
                **entry,
                "sampling_interval_seconds": detect_interval(kept),
                "dimensions": dims,
            }
        model = tool_data_model(node, result_types)
        if model:
            entry["tool_data_model"] = model
        # put type first for readability
        tracks[node_slug] = {"type": entry.pop("type"), **entry}
        print(
            f"  {node_slug}: {tracks[node_slug]['type']}"
            f" ({len(kept)} rows, parent={parent}, "
            f"si={tracks[node_slug].get('sampling_interval_seconds')})"
        )
    return tracks


def result_blob(raw: Path, result_type: str) -> Path:
    """The blob zip of the single plugin result of ``result_type`` in an export.

    Blobs are named by IDs that change with every export, so they are found
    through their result type in plugin_run_results.yml instead.
    """
    results = load_list(raw / "plugin_run_results.yml", "plugin_run_results")
    matches = [r for r in results if r["type"] == result_type]
    if len(matches) != 1:
        raise ValueError(
            f"{raw}: expected exactly one {result_type} result, found {len(matches)}"
        )
    return raw / "data" / f"{matches[0]['data_id']}.zip"


def build_regions(cfg: dict, raw: Path, out: Path) -> dict:
    """Real face bboxes with cluster_id resolved via the face cluster blob."""
    rc = cfg["regions"]
    window = cfg["window"]
    bboxes = unzip_yaml(result_blob(raw, "TYPE_BBOXES"), "bboxes_data.yml")["bboxes"]
    clusters = unzip_yaml(result_blob(raw, "CLUSTER"), "cluster_data.yml")["cluster"]
    face_to_cluster: dict[str, int] = {}
    for idx, cl in enumerate(clusters):
        for fid in cl.get("embedding_ref_ids", []):
            face_to_cluster[fid] = idx

    w0, w1 = window
    rows = []
    unclustered = 0
    for b in bboxes:
        t = float(b["time"])
        if not (w0 <= t <= w1):
            continue
        # A detection whose ref_id was never clustered keeps a valid (required)
        # cluster_id: -1 marks it "unclustered" rather than dropping the box.
        cluster_id = face_to_cluster.get(b["ref_id"], -1)
        if cluster_id == -1:
            unclustered += 1
        rows.append(
            {
                "start in seconds": f"{t - w0:g}",  # rebased to 0 (clip start)
                "x": f"{b['x']:.6f}",
                "y": f"{b['y']:.6f}",
                "w": f"{b['w']:.6f}",
                "h": f"{b['h']:.6f}",
                "det_score": f"{b['det_score']:.4f}",
                "cluster_id": cluster_id,
                "label": "",  # labels are not in the export (clusters are unnamed)
            }
        )
    rows.sort(key=lambda r: (float(r["start in seconds"]), r["cluster_id"]))
    cols = ["start in seconds", "x", "y", "w", "h", "det_score", "cluster_id", "label"]
    write_tsv(out / f"{rc['track']}.tsv", cols, rows)
    real_clusters = {r["cluster_id"] for r in rows} - {-1}
    note = f", {unclustered} unclustered" if unclustered else ""
    print(
        f"  {rc['track']}: RegionSeries ({len(rows)} boxes, "
        f"{len(real_clusters)} clusters{note})"
    )
    return {
        "type": "mava:RegionSeries",
        "description": "Per-frame face bounding boxes, normalized to [0,1] of the "
        "frame, top-left origin. One row per detection.",
        "parent": None,
        "sampling_interval_seconds": 0.5,
        "dimensions": {
            "x": {"description": "Box left edge (normalized)", "range": "[0,1]"},
            "y": {"description": "Box top edge (normalized)", "range": "[0,1]"},
            "w": {"description": "Box width (normalized)", "range": "[0,1]"},
            "h": {"description": "Box height (normalized)", "range": "[0,1]"},
            "det_score": {"description": "Detection confidence", "range": "[0,1]"},
        },
    }


def apply_derivations(tracks: dict, derivations: dict) -> None:
    for node_slug, d in derivations.items():
        if node_slug not in tracks:
            raise ValueError(f"sources.yml: derivation target {node_slug!r} is not a track")
        tracks[node_slug]["derived_from"] = list(d["derived_from"])
        tracks[node_slug]["method"] = d["method"]


def write_video_yml(cfg: dict, name: str, raw: Path, out: Path) -> None:
    v = yaml.safe_load((raw / "video.yml").read_text())
    start, end = cfg["window"]
    # The annotations refer to the cut clip (src), so record the clip's frame
    # size, not the raw source's: cut_clips.py scales large sources down.
    width, height = clip_size(int(v["width"]), int(v["height"]))
    meta = {
        "id": name,
        "src": f"{name}.mp4",
        "title": cfg["title"],
        "width": width,
        "height": height,
        "fps": float(v["fps"]),
        # Times are rebased to 0, so this clip is `end - start` long. The source
        # window records where it was cut from (for the ffmpeg command).
        "duration_seconds": round(end - start, 3),
        "source_window": {"start": start, "end": end},
    }
    (out / "video.yml").write_text(
        yaml.dump(meta, sort_keys=False, default_flow_style=False)
    )


def write_tracks_yml(name: str, cfg: dict, tracks: dict, out: Path) -> None:
    header = (
        f"# Track metadata for {name} — segment "
        f"{cfg['window'][0]}-{cfg['window'][1]}s.\n"
        "# Built from the export's timelines.yml (parent <- parent_id, type <- node\n"
        "# type) plus a derivation overlay. Relationships are track-level metadata,\n"
        "# NOT columns in the TSV row data. Each track's rows live in <track>.tsv.\n\n"
    )
    body = yaml.dump(
        tracks, sort_keys=False, default_flow_style=False, allow_unicode=True
    )
    (out / "tracks.yml").write_text(header + body)


def validate_source_layout(name: str, cfg: dict) -> bool:
    """Check the expected ``raw/<name>/`` layout before extracting.

    Returns True if the source is present and well-formed (proceed) and False if
    the source is simply absent (skip — not every source is exported locally).
    Raises ``ValueError`` when the source directory exists but its layout is
    malformed (a misplaced or incomplete export), rather than letting a cryptic
    FileNotFoundError surface deep in extraction. See examples/README.md for
    the expected layout.
    """
    src_dir = RAW / name
    if not src_dir.exists():
        print(f"  skip {name}: no {src_dir} (source not unpacked locally)")
        return False

    problems: list[str] = []
    raw = src_dir / "raw_data"
    tsv = src_dir / "tsv"

    if not raw.is_dir():
        problems.append("missing raw_data/ directory")
    else:
        for req in ("video.yml", "timelines.yml", "plugin_run_results.yml"):
            if not (raw / req).is_file():
                problems.append(f"missing raw_data/{req}")
        # A source that declares regions must ship its box and cluster blobs.
        if cfg.get("regions") and (raw / "plugin_run_results.yml").is_file():
            for result_type in ("TYPE_BBOXES", "CLUSTER"):
                try:
                    blob = result_blob(raw, result_type)
                except ValueError as err:
                    problems.append(f"regions: {err}")
                    continue
                if not blob.is_file():
                    problems.append(f"regions: missing raw_data/data/{blob.name}")

    if not tsv.is_dir():
        problems.append("missing tsv/ directory")

    if problems:
        detail = "\n".join(f"  - {p}" for p in problems)
        raise ValueError(
            f"{src_dir} is present but its layout is malformed:\n{detail}\n"
            "See examples/README.md for the expected raw/<src>/ layout."
        )
    return True


def extract(name: str, cfg: dict) -> None:
    raw = RAW / name / "raw_data"
    tsv = RAW / name / "tsv"
    out = INPUT_ROOT / name
    out.mkdir(parents=True, exist_ok=True)
    # Clean previously-generated files so dropped tracks don't linger.
    for stale in [*out.glob("*.tsv"), *out.glob("*.yml")]:
        stale.unlink()
    print(f"\n=== {name}  (window {cfg['window'][0]}-{cfg['window'][1]}s) → {out} ===")
    write_video_yml(cfg, name, raw, out)
    tracks = build_from_timelines(cfg, raw, tsv, out)
    if cfg["regions"]:
        tracks[cfg["regions"]["track"]] = build_regions(cfg, raw, out)
    apply_derivations(tracks, cfg["derivations"])
    write_tracks_yml(name, cfg, tracks, out)
    print(f"  tracks.yml: {len(tracks)} tracks")


def main() -> None:
    for name, cfg in load_sources().items():
        if validate_source_layout(name, cfg):
            extract(name, cfg)
    print("\nDone.")


if __name__ == "__main__":
    main()
