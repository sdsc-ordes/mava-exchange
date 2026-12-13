# Reading Packages

Load and inspect `.mediapkg` files with `MediaPackageReader`.

## Basic Pattern

```python
from mava_exchange import MediaPackageReader

with MediaPackageReader("corpus.mediapkg") as r:
    # Inspect package
    print(r.video_ids)    # ['silent_child', 'tagesschau']
    print(r.track_names)  # ['shots', 'person_identification', 'joanne', ...]

    # Read data
    df = r.read_track("tagesschau", "dominant_colors")
```

## Common Tasks

### Inspect package contents

```python
with MediaPackageReader("corpus.mediapkg") as r:
    # Package identity
    print(r.package_id)   # '6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41'

    # Available data
    print(r.video_ids)    # List all videos
    print(r.track_names)  # All track names, across all videos

    # Tracks for a specific video
    print(r.tracks_for_video("silent_child"))
    # ['shots', 'person_identification', 'joanne', 'paul', 'face_regions']
```

### Read specific tracks

```python
with MediaPackageReader("corpus.mediapkg") as r:
    # Read one track
    colors_df = r.read_track("tagesschau", "dominant_colors")
    # DataFrame with columns ['start_seconds', 'r', 'g', 'b']

    # Read all tracks for a video
    all_data = r.read_video("tagesschau")
    # {'shots': DataFrame, 'shot_density': DataFrame, ...}
```

### Get track and video metadata

```python
with MediaPackageReader("corpus.mediapkg") as r:
    # Track definition, rebuilt as a typed object
    track = r.track_def("dominant_colors")
    print(type(track).__name__)            # 'ObservationSeries'
    print([d.name for d in track.dimensions])  # ['r', 'g', 'b']
    print(track.tool_data_model)           # {'tibava': {'model': 'RGB_HIST'}}

    # Relationships between tracks
    joanne = r.track_def("joanne")
    print(joanne.parent, joanne.derived_from, joanne.method)
    # person_identification ['face_regions'] cluster_to_scalar

    # Video metadata
    meta = r.video_meta("tagesschau")
    print(meta["src"])               # 'tagesschau.mp4'
    print(meta["duration_seconds"])  # 90.0
```

`track_def(name)` takes the definition from the first video that has the track.
Pass `video_id` to choose a video: `r.track_def("shots", "tagesschau")`.

`video_meta()` returns `id`, `src` and, when present, `title`, `width`,
`height`, `fps` and `duration_seconds`.

### Read a video file inside the package

When the producer included the video file (see
[Writing Packages](writer.md#include-the-video-file)), `video_meta()` also
returns `file` (its path in the package), `sha256` and `size_bytes`.
`open_video()` opens it as a binary stream that reads from the archive in
chunks:

```python
import shutil

with MediaPackageReader("with-video.mediapkg") as r:
    meta = r.video_meta("v001")
    if "file" in meta:
        with r.open_video("v001") as src, open("talk.mp4", "wb") as dst:
            shutil.copyfileobj(src, dst)
    else:
        print("Video not included; it is at", meta["src"])
```

`open_video()` raises `KeyError` if the video file is not in the package.

### Look at the raw metadata

`r.metadata` is the parsed `ro-crate-metadata.json` (a dict with `@context` and
`@graph`). `r.index` is a small helper that navigates it without RDF tools:

```python
with MediaPackageReader("corpus.mediapkg") as r:
    print(len(r.metadata["@graph"]))         # number of entities
    series = r.index.series("#tagesschau")  # series File entities of one video
    print([c["name"] for c in r.index.columns(series[2])])
    # ['start_seconds', 'r', 'g', 'b']   (ordered by position)
```

### Export as RDF

```python
from mava_exchange import MediaPackageReader, export_manifest_as_rdf

with MediaPackageReader("corpus.mediapkg") as r:
    ttl = export_manifest_as_rdf(r.metadata, format="turtle")
    jsonld = export_manifest_as_rdf(r.metadata, format="json-ld")
```

The RDF is the standard JSON-LD reading of `ro-crate-metadata.json`, done
offline (the RO-Crate context ships with the library). Relative ids are resolved
against `https://w3id.org/mava/package/<package uuid>/` unless you pass
`base_uri=`. Only the metadata becomes RDF; the Parquet rows do not.

### File sizes without loading data

```python
from mava_exchange import file_stats

for stat in file_stats("corpus.mediapkg"):
    print(stat["path"], stat["rows"], stat["size_bytes"], stat["compressed_bytes"])
```

`file_stats()` lists the Parquet files only (not included video files).

## What You Get When Reading

| Method or property                 | Output                                       |
| ---------------------------------- | -------------------------------------------- |
| `read_track(video_id, track_name)` | DataFrame with track data                    |
| `read_video(video_id)`             | Dict of {track_name: DataFrame}              |
| `track_def(track_name, video_id)`  | Track object (`ObservationSeries`, ...)      |
| `video_meta(video_id)`             | Dict with video metadata                     |
| `open_video(video_id)`             | Binary stream of the included video file     |
| `tracks_for_video(video_id)`       | List of track names                          |
| `video_ids`, `track_names`         | Lists of ids and names                       |
| `package_id`                       | Package UUID (without `urn:uuid:`)           |
| `metadata`                         | Parsed `ro-crate-metadata.json`              |
| `index`                            | `CrateIndex` helper to navigate the metadata |

## Class References

For complete class documentation, see:

- [MediaPackageReader](../generated/mava_exchange.reader.MediaPackageReader.rst) -
  Package Reader
