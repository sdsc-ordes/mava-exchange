"""
CLI entry points for inspecting and validating .mediapkg files.

Installed as:
    mediapkg-inspect  → inspect_cmd
    mediapkg-validate → validate_cmd

Usage:
    mediapkg-inspect  corpus.mediapkg
    mediapkg-inspect  corpus.mediapkg --track emotions
    mediapkg-inspect  corpus.mediapkg --track emotions --video video_001 --head 10
    mediapkg-validate corpus.mediapkg
    mediapkg-validate corpus.mediapkg --strict
"""

import argparse
import sys
from pathlib import Path

from .rdf import export_manifest_as_rdf
from .reader import MediaPackageReader, file_stats
from .validate import validate_mediapkg

# ─────────────────────────────────────────────
# inspect
# ─────────────────────────────────────────────

def _print_summary(reader: MediaPackageReader):
    root = reader.index.root
    print(f"Package:     urn:uuid:{reader.package_id}")
    print(f"Published:   {root.get('datePublished', '—')}")
    print(f"Name:        {root.get('name', '—')}")
    print(f"Description: {root.get('description', '') or '—'}")
    print(f"Videos:      {len(reader.video_ids)}")

    print("\nVideos:")
    for video_id in reader.video_ids:
        meta = reader.video_meta(video_id)
        print(f"  {video_id}  ({meta.get('src')})")
        if meta.get("file"):
            print(f"    video file in package: {meta['file']}  sha256 {meta['sha256'][:12]}…")
        for name in reader.tracks_for_video(video_id):
            track = reader.track_def(name, video_id)
            dims = getattr(track, "dimensions", [])
            dim_str = f"  [{', '.join(d.name for d in dims)}]" if dims else ""
            interval = getattr(track, "sampling_interval", None)
            interval_str = f"  @{interval}s" if interval else ""
            print(f"    {name:<22} {track.type}{interval_str}{dim_str}")

    print("\nFiles:")
    print(f"  {'Path':<45} {'Rows':>6}  {'Raw':>10}  {'Compressed':>10}  {'Saved':>6}")
    print(f"  {'-'*45} {'-'*6}  {'-'*10}  {'-'*10}  {'-'*6}")

    total_raw = total_comp = 0
    for s in file_stats(reader.path):
        ratio = (1 - s["compressed_bytes"] / max(s["size_bytes"], 1)) * 100
        total_raw  += s["size_bytes"]
        total_comp += s["compressed_bytes"]
        print(
            f"  {s['path']:<45} {s['rows']:>6}  "
            f"{s['size_bytes']/1024:>8.1f}KB  "
            f"{s['compressed_bytes']/1024:>8.1f}KB  "
            f"{ratio:>5.0f}%"
        )

    total_ratio = (1 - total_comp / max(total_raw, 1)) * 100
    print(
        f"\n  {'TOTAL':<45} {'':>6}  "
        f"{total_raw/1024:>8.1f}KB  "
        f"{total_comp/1024:>8.1f}KB  "
        f"{total_ratio:>5.0f}%"
    )


def _print_track(reader: MediaPackageReader, video_id: str,
                 track_name: str, n_head: int):
    track = reader.track_def(track_name, video_id)
    df = reader.read_track(video_id, track_name)

    print(f"\nTrack:   {track_name}  ({track.type})")
    print(f"Video:   {video_id}")
    print(f"Desc:    {track.description}")
    print(f"Rows:    {len(df)}")

    print("\nColumns:")
    for col in df.columns:
        print(f"  {col:<22} {df[col].dtype}")

    print(f"\nFirst {n_head} rows:")
    print(df.head(n_head).to_string(index=False))

    if hasattr(track, "dimensions") and track.dimensions:
        print("\nDimensions:")
        for dim in track.dimensions:
            range_str = f"  {dim.range}" if dim.range else ""
            print(f"  {dim.name:<20} {dim.description}{range_str}")


def inspect_cmd():
    """
    Inspect a .mediapkg archive from the command line.

    Shows package metadata, track definitions, video list, and file statistics.
    Can drill down to show data from a specific track.

    Examples
    --------
    Show package overview::

        mediapkg-inspect corpus.mediapkg

    Show specific track data::

        mediapkg-inspect corpus.mediapkg --track emotions --video v001 --head 10

    Export manifest as RDF::

        mediapkg-inspect corpus.mediapkg --format turtle > manifest.ttl
    """
    parser = argparse.ArgumentParser(
        prog="mediapkg-inspect",
        description="Inspect a .mediapkg archive.",
    )
    parser.add_argument("package", type=Path)
    parser.add_argument("--track",  type=str, default=None,
                        help="Show detail for a specific track.")
    parser.add_argument("--video",  type=str, default=None,
                        help="Video ID to use with --track (default: first video).")
    parser.add_argument("--head",   type=int, default=5,
                        help="Number of rows to show (default: 5).")
    parser.add_argument("--format", type=str, default="summary",
                        choices=["summary", "turtle", "json-ld"],
                        help="Output format: summary (default), turtle, or json-ld.")
    args = parser.parse_args()

    with MediaPackageReader(args.package) as reader:
        # RDF export modes
        if args.format in ("turtle", "json-ld"):
            try:
                rdf = export_manifest_as_rdf(reader.metadata, format=args.format)
                # Write verbatim — the export carries its own trailing newline.
                sys.stdout.write(rdf)
            except ImportError as e:
                print(f"Error: {e}", file=sys.stderr)
                sys.exit(1)
            return

        # Summary mode (default)
        print(f"\n{'═' * 60}")
        print(f"  {args.package}")
        print('═' * 60 + "\n")

        if args.track:
            video_id = args.video or reader.video_ids[0]
            _print_track(reader, video_id, args.track, args.head)
        else:
            _print_summary(reader)

    print()


# ─────────────────────────────────────────────
# validate
# ─────────────────────────────────────────────

def validate_cmd():
    """
    Validate a .mediapkg archive against the MAVA specification.

    Checks the MAVA profile (SHACL), Parquet data and included video files.
    With --rocrate, also checks the general RO-Crate 1.2 rules (needs the
    ``rocrate`` extra). Exits with code 0 if valid, 1 if invalid.

    Examples
    --------
    Basic validation::

        mediapkg-validate corpus.mediapkg

    Strict validation (warns about optional fields)::

        mediapkg-validate corpus.mediapkg --strict

    Also check the general RO-Crate 1.2 rules (slower)::

        mediapkg-validate corpus.mediapkg --rocrate

    Use in CI/CD pipelines::

        mediapkg-validate corpus.mediapkg || exit 1
    """
    parser = argparse.ArgumentParser(
        prog="mediapkg-validate",
        description="Validate a .mediapkg archive against the MAVA spec.",
    )
    parser.add_argument("package", type=Path)
    parser.add_argument("--strict", action="store_true",
                        help="Warn about recommended but optional fields.")
    parser.add_argument("--rocrate", action="store_true",
                        help="Also check the RO-Crate 1.2 rules with roc-validator "
                             "(pip install 'mava-exchange[rocrate]').")
    args = parser.parse_args()

    result = validate_mediapkg(args.package, strict=args.strict, rocrate=args.rocrate)
    print(result.summary())
    sys.exit(0 if result.valid else 1)
