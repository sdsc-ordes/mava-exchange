# Writing Packages

Create `.mediapkg` archives with `MediaPackageWriter`.

## Basic Pattern

```python
from mava_exchange import MediaPackageWriter, ObservationSeries, DimensionSpec

# Define a track
emotions = ObservationSeries(
    name="emotions",
    description="Face emotion scores",
    sampling_interval=0.5,
    dimensions=[
        DimensionSpec("happy", "Happiness", "[0,1]"),
        DimensionSpec("sad", "Sadness", "[0,1]"),
    ]
)

# Prepare data
import pandas as pd
df = pd.DataFrame({
    "start_seconds": [0.0, 0.5, 1.0],
    "happy": [0.8, 0.7, 0.9],
    "sad": [0.2, 0.3, 0.1],
})

# Write package
with MediaPackageWriter("output.mediapkg", license="https://creativecommons.org/licenses/by/4.0/") as w:
    w.add_video("v001", "video.mp4")
    w.add_track("v001", emotions, df)
```

### License

`license` is required and has no default: it states how the package may be used.
Give either a license URL, as above, or a free-text description of the terms of
use, for example when a package is only shared internally:

```python
MediaPackageWriter(
    "output.mediapkg",
    license="Internal research use, departments X and Y, no redistribution",
)
```

### Names

Video ids become folder names in the package. They may only use lowercase
letters, digits, `.`, `_` and `-`, and must start with a letter or digit: for
example `silent_child`, not `Silent Child`. Other ids raise a `ValueError`.

Track names are free text: any characters, and several tracks may have the same
name. A track is identified by its **file name**, `file_name`, which also names
its Parquet file: `<video_id>/<file_name>.parquet`. It follows the same rules as
a video id. When a track has none, `add_track` derives it from the name and sets
it on the track:

| Track name                    | `file_name`                                 |
| ----------------------------- | ------------------------------------------- |
| `"emotions"`                  | `emotions`                                  |
| `"Face regions"`              | `face-regions`                              |
| `"Émotions (v2)"`             | `emotions-v2`                               |
| `"镜头"`                      | `series-bec5dd6e` (from a hash of the name) |
| `"Shots"`, twice in one video | `shots`, then `shots-2`                     |

The same file name in several videos is the same track, so its definition must
be the same there. `parent` and `derived_from` name other tracks by their file
name.

A tool that exports the same tracks again should set `file_name` itself, so that
each track keeps its file name, for example when a user reorders two tracks with
the same name:

```python
shots = AnnotationSeries(name="Shots", description="Shot boundaries", file_name="shots")
```

A given `file_name` that is not a safe name, or is already used in the video,
raises a `ValueError`. Titles and descriptions are free text.

## Common Tasks

### Single video with multiple tracks

```python
with MediaPackageWriter("analysis.mediapkg", license="https://creativecommons.org/licenses/by/4.0/") as w:
    w.add_video("v001", "video.mp4")

    # Add different track types
    w.add_track("v001", emotions_track, emotions_df)
    w.add_track("v001", transcript_track, transcript_df)
    w.add_track("v001", scene_tags_track, tags_df)
```

### Multi-video corpus

```python
with MediaPackageWriter("corpus.mediapkg", description="My dataset", license="https://creativecommons.org/licenses/by/4.0/") as w:
    # First video
    w.add_video("v001", "https://example.org/video1.mp4")
    w.add_track("v001", emotions_track, emotions_df_1)
    w.add_track("v001", transcript_track, transcript_df_1)

    # Second video
    w.add_video("v002", "https://example.org/video2.mp4")
    w.add_track("v002", emotions_track, emotions_df_2)
    w.add_track("v002", transcript_track, transcript_df_2)
```

### Add video metadata

```python
with MediaPackageWriter("output.mediapkg", license="https://creativecommons.org/licenses/by/4.0/") as w:
    w.add_video(
        video_id="v001",
        src="video.mp4",
        title="Opening Keynote",
        duration_seconds=3600.5
    )
    w.add_track("v001", emotions_track, df)
```

### Reusing track definitions across videos

```python
# Define track once
emotions = ObservationSeries(
    name="emotions",
    description="Face emotions",
    sampling_interval=0.5,
    dimensions=[DimensionSpec("happy", "Happiness", "[0,1]")]
)

with MediaPackageWriter("corpus.mediapkg", license="https://creativecommons.org/licenses/by/4.0/") as w:
    # Use same track definition for multiple videos
    w.add_video("v001", "video1.mp4")
    w.add_track("v001", emotions, emotions_df_1)

    w.add_video("v002", "video2.mp4")
    w.add_track("v002", emotions, emotions_df_2)  # Same track definition
```

### Preserve the source data model

Several of a tool’s internal data models can map to the same MAVA series type.
The distinction is lost on export: re-importing gives two `ObservationSeries`
instances, with nothing recording which internal model each came from.
`tool_data_model` preserves this information. It’s a dict whose keys are tool
names and whose values are objects defined by each tool, for example the name of
the internal model.

```python
# `happy` comes from the tool's emotion model, `redness` from its colour model.
emotions = ObservationSeries(
    name="emotions",
    description="Face emotion scores",
    sampling_interval=0.5,
    tool_data_model={
        "tibava": {"model": "emotion-model"},
    },
    dimensions=[
        DimensionSpec("happy", "Happiness", "[0,1]"),
    ],
)
colours = ObservationSeries(
    name="colours",
    description="Colour scores",
    sampling_interval=0.5,
    tool_data_model={
        "tibava": {"model": "colour-model"},
    },
    dimensions=[
        DimensionSpec("redness", "Redness", "[0,1]"),
    ],
)
```

The field survives the import–export cycle: `MediaPackageReader.track_def()`
returns it unchanged, so an importer can route each series back to the right
model. A package that passes through several tools carries one entry per tool.
Each tool may add or update its own entry, but must leave other tools’ entries
unchanged. Each entry must be valid JSON; anything else raises `ValueError` when
the series is created. See the [tutorial](../tutorial/getting-started.md) for
the full example.

## What Gets Written

When you call `write()` (or exit the context manager), a ZIP file is created
with:

```
output.mediapkg
├── ro-crate-metadata.json   # Package metadata: an RO-Crate (JSON-LD)
└── v001/
    ├── emotions.parquet     # Track data: one Parquet file per track and video
    └── transcript.parquet
```

`ro-crate-metadata.json` describes:

- the package: name, description, license, creation date and a UUID;
- the videos: where each one is, its title, size, duration and frame rate;
- the series, one per track and video: the track name, file name, type,
  description, sampling interval, parent and sources;
- the columns of each series: name, place in the file, the MAVA property it
  holds and, for dimensions, a description and a range.

Videos, series and columns carry a `position`, so their order is kept. The
[specification](../specification) says what each entry must contain, and the
[example](../example-manifest) shows the metadata of a real package.

## Class References

For complete class documentation, see:

- [MediaPackageWriter](../generated/mava_exchange.writer.MediaPackageWriter.rst) -
  Package Writer
