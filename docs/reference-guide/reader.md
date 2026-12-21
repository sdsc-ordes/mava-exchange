# Reading Packages

Load and inspect `.mediapkg` files with `MediaPackageReader`.

## Basic Pattern

```python
from mava_exchange import MediaPackageReader

with MediaPackageReader("corpus.mediapkg") as r:
    # Inspect package
    print(r.video_ids)    # ['v001', 'v002']
    print(r.track_names)  # ['emotions', 'transcript']

    # Read data
    df = r.read_track("v001", "emotions")
```

Tracks are identified by their file name (see [Names](writer.md#names)):
`track_names`, `tracks_for_video`, `track_def`, `read_track` and `read_video`
all use it. A track's name, which is free text, is in its definition. When names
are already safe and unique, the two are the same.

Packages written by mava-exchange 0.3.0 or earlier have only `manifest.json`.
They cannot be read: opening one raises a `ValueError`.

## Common Tasks

### Inspect package contents

```python
with MediaPackageReader("corpus.mediapkg") as r:
    # Basic metadata
    print(r.manifest["version"])      # "0.3", the format version
    print(r.manifest["description"])  # Package description

    # Available data
    print(r.video_ids)    # All videos
    print(r.track_names)  # The file names of all tracks

    # Tracks of one video, in their order
    tracks = r.tracks_for_video("v001")
    print(tracks)  # ['emotions', 'transcript', 'shots']
```

### Read specific tracks

```python
with MediaPackageReader("corpus.mediapkg") as r:
    # Read one track
    emotions_df = r.read_track("v001", "emotions")
    # Returns: DataFrame with columns ['start_seconds', 'happy', 'sad', ...]

    # Read all tracks for a video
    all_data = r.read_video("v001")
    # Returns: {'emotions': DataFrame, 'transcript': DataFrame, ...}
```

### Get track metadata

```python
with MediaPackageReader("corpus.mediapkg") as r:
    # Track definition: an ObservationSeries, AnnotationSeries, ... object
    track = r.track_def("emotions")
    print(track.type)                          # 'mava:ObservationSeries'
    print(track.name, track.file_name)         # 'emotions' 'emotions'
    print([d.name for d in track.dimensions])  # ['happy', 'sad']

    # Video metadata
    video_meta = r.video_meta("v001")
    print(video_meta['src'])            # Video URL
    print(video_meta['duration_seconds'])  # 120.5
```

### Export as RDF

The metadata is JSON-LD, so it already is RDF. `r.metadata` is the parsed
`ro-crate-metadata.json`; `export_rdf` writes it as Turtle or JSON-LD:

```python
from mava_exchange import MediaPackageReader, export_rdf

with MediaPackageReader("corpus.mediapkg") as r:
    ttl = export_rdf(r.metadata, format="turtle")
    jsonld = export_rdf(r.metadata, format="json-ld")
```

### File sizes without loading data

```python
from mava_exchange import file_stats

for stat in file_stats("corpus.mediapkg"):
    print(stat["path"], stat["rows"], stat["size_bytes"], stat["compressed_bytes"])
```

## What You Get When Reading

| Method or property                 | Input                | Output                                |
| ---------------------------------- | -------------------- | ------------------------------------- |
| `read_track(video_id, track_name)` | Video ID + file name | DataFrame with track data             |
| `read_video(video_id)`             | Video ID             | Dict of {file name: DataFrame}        |
| `track_def(track_name)`            | File name            | Track object (`ObservationSeries`, …) |
| `video_meta(video_id)`             | Video ID             | Dict with video metadata              |
| `tracks_for_video(video_id)`       | Video ID             | List of file names, in order          |
| `metadata`                         | —                    | The parsed `ro-crate-metadata.json`   |
| `manifest`                         | —                    | The metadata as one dict              |

## Class References

For complete class documentation, see:

- [MediaPackageReader](../generated/mava_exchange.reader.MediaPackageReader.rst) -
  Package Reader
