# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml"]
# ///
"""
Cut the demo video clips ($MAVA_MEDIA/videos/<src>.mp4) from the raw source videos.

For every video folder under `examples/input/<src>/` that records a
`source_window` in its video.yml, cut [start, end] from the raw source video in
`$MAVA_MEDIA/raw/<src>/raw_data/` and rebase the clip's timeline to 0, so the
clip lines up with the 0-based `start_seconds` in the extracted example inputs.

Also holds the paths shared with extract_segment.py. `$MAVA_MEDIA` is a checkout
of the private media repository (default: `examples/media/`).

Sources whose raw video is absent are skipped with a message; their committed
clips stay as they are.

Note: the output is re-encoded, so it is NOT byte-identical to a previously
committed clip, and its SHA-256 changes. Only re-cut a clip when its window
changes, then update SHA256SUMS in the media repository and commit there.

Needs `ffmpeg`. Run:
    just examples::cut-clips     # or: uv run examples/scripts/cut_clips.py
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
INPUT_ROOT = REPO / "examples" / "input"
MEDIA = Path(os.environ.get("MAVA_MEDIA") or REPO / "examples" / "media").resolve()
RAW = MEDIA / "raw"
VIDEOS_OUT = MEDIA / "videos"

# Clips are capped at this width (keeping the aspect ratio), so a 4K source
# doesn't produce a huge demo clip. Smaller videos are left as they are.
CLIP_MAX_WIDTH = 1280


def clip_size(width: int, height: int) -> tuple[int, int]:
    """Frame size of a clip cut from a `width` x `height` source.

    Mirrors the ffmpeg filter in `cut`: width capped at CLIP_MAX_WIDTH, height
    scaled to keep the aspect ratio and rounded to an even number.
    """
    w = min(CLIP_MAX_WIDTH, width)
    h = round(height * w / width / 2) * 2
    return w, h


def raw_source(name: str) -> Path | None:
    """Locate the raw source video in raw/<name>/raw_data/."""
    raw = RAW / name / "raw_data"
    vy = raw / "video.yml"
    if vy.exists():
        v = yaml.safe_load(vy.read_text())
        exact = raw / f"{v['file']}{v.get('ext', '.mp4')}"
        if exact.exists():
            return exact
    # Fall back to the single source video at the raw_data root: the platform
    # sometimes stores it under a slightly different name (e.g. a double dot
    # before the extension) than video.yml's file/ext fields imply.
    mp4s = sorted(raw.glob("*.mp4")) if raw.is_dir() else []
    return mp4s[0] if len(mp4s) == 1 else None


def cut(start: float, end: float, raw: Path, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    # -ss before -i: fast seek that also rebases the output timestamps to 0, so
    # the clip's timeline matches the 0-based TSV rows. Re-encode for a clean,
    # keyframe-independent cut.
    cmd = [
        "ffmpeg", "-y",
        "-ss", f"{start}",
        "-i", str(raw),
        "-t", f"{end - start}",
        "-vf", f"scale='min({CLIP_MAX_WIDTH},iw)':-2",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac",
        "-movflags", "+faststart",
        str(out),
    ]
    # Args are fully controlled (ffmpeg + repo-local paths), not user input.
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # noqa: S603


def main() -> None:
    if not MEDIA.is_dir():
        raise SystemExit(
            f"{MEDIA} not found. Run `just examples::fetch`, or set MAVA_MEDIA "
            "to your checkout of the media repository."
        )
    for vdir in sorted(p for p in INPUT_ROOT.iterdir() if p.is_dir()):
        name = vdir.name
        vy = vdir / "video.yml"
        if not vy.is_file():
            raise ValueError(
                f"{vdir} is malformed: missing video.yml "
                "(every extracted input folder must have one). "
                "Regenerate it with `just examples::extract`."
            )
        v = yaml.safe_load(vy.read_text())
        win = v.get("source_window")
        if not win:
            print(f"  skip {name}: no source_window in video.yml")
            continue
        raw = raw_source(name)
        if raw is None:
            print(f"  skip {name}: raw source video not found under {RAW / name / 'raw_data'}")
            continue
        out = VIDEOS_OUT / v.get("src", f"{name}.mp4")
        print(f"  {name}: cut [{win['start']}, {win['end']}]s -> {out}")
        cut(float(win["start"]), float(win["end"]), raw, out)
    print(
        "Done. If a clip changed, update SHA256SUMS in the media repository: "
        "shasum -a 256 videos/*.mp4 > SHA256SUMS"
    )


if __name__ == "__main__":
    main()
