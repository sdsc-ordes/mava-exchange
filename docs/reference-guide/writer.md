# Writing Packages

Create `.mediapkg` archives with `MediaPackageWriter`.

## Basic Pattern

```python
import pandas as pd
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
df = pd.DataFrame({
    "start_seconds": [0.0, 0.5, 1.0],
    "happy": [0.8, 0.7, 0.9],
    "sad": [0.2, 0.3, 0.1],
})

# Write package
with MediaPackageWriter("output.mediapkg", license="Internal research use") as w:
    w.add_video("v001", "video.mp4")
    w.add_track("v001", emotions, df)
```

`license` is required. There is no default: every package must say how it may be
used. See [License](#license) below.

## Writer Arguments

| Argument      | Required | Meaning                                                              |
| ------------- | -------- | -------------------------------------------------------------------- |
| `path`        | yes      | Where to write the `.mediapkg` file                                  |
| `description` | no       | Free-text description of the package                                 |
| `created`     | no       | Publication date (`datetime`); defaults to now                       |
| `license=`    | yes      | A license URL, or a free-text description of the terms of use        |
| `name=`       | no       | Package name; defaults to `"MAVA media package"`                     |
| `package_id=` | no       | Package UUID; defaults to a fresh UUID                               |
| `publisher=`  | no       | `{"@id": url, "name": ...}` of the publishing person or organization |

`license`, `name`, `package_id` and `publisher` are keyword-only.

## License

The license applies to everything in the package, unless a video file has its
own (see [Include the video file](#include-the-video-file)).

- **A URL** (starting with `http://` or `https://`), for example a Creative
  Commons license. It is written as a license entity with that URL as its id.
- **Free text**, for example internal terms between two departments. It is
  written as a local `CreativeWork` entity `#license` whose `description` holds
  your text. RO-Crate 1.2 allows this.

```python
# Public license
MediaPackageWriter("out.mediapkg",
                   license="https://creativecommons.org/licenses/by/4.0/")

# Internal terms
MediaPackageWriter("out.mediapkg",
                   license="Internal research use, departments X and Y, "
                           "no redistribution")
```

An empty license raises `ValueError`. Leaving it out raises `TypeError`. See
[Sharing packages](../tutorial/sharing.md) for more on licenses.

## Common Tasks

### Single video with multiple tracks

```python
with MediaPackageWriter("analysis.mediapkg", license="Internal research use") as w:
    w.add_video("v001", "video.mp4")

    # Add different track types
    w.add_track("v001", emotions_track, emotions_df)
    w.add_track("v001", transcript_track, transcript_df)
    w.add_track("v001", scene_tags_track, tags_df)
```

### Multi-video corpus

```python
with MediaPackageWriter("corpus.mediapkg", description="My dataset",
                        license="Internal research use") as w:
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
with MediaPackageWriter("output.mediapkg", license="Internal research use") as w:
    w.add_video(
        video_id="v001",
        src="video.mp4",          # where the video is: URL, file name or id
        title="Opening Keynote",
        duration_seconds=3600.5,
        width=1920,
        height=1080,
        fps=25.0,
    )
    w.add_track("v001", emotions_track, df)
```

### Include the video file

By default the video file stays outside the package and `src` says where it is.
Pass `file=` to put the video file inside the package:

```python
from pathlib import Path

with MediaPackageWriter("with-video.mediapkg", license="Internal research use") as w:
    w.add_video(
        "v001", "talk.mp4",
        file=Path("videos/talk.mp4"),
        file_license="(c) Broadcaster. Research use only, no redistribution.",
    )
    w.add_track("v001", emotions_track, df)
```

- The file is stored uncompressed (video is already compressed) and streamed, so
  a large file is never loaded into memory. Files over 4 GB use ZIP64.
- The writer records its `sha256`, size and media type (from the file name).
- `file_license` is optional. It gives the video file its own terms of use (URL
  or free text). Without it, the package license applies to the video too.
- `file_license` without `file` raises `ValueError`. A missing file raises
  `FileNotFoundError`.

### Reusing track definitions across videos

```python
# Define track once
emotions = ObservationSeries(
    name="emotions",
    description="Face emotions",
    sampling_interval=0.5,
    dimensions=[DimensionSpec("happy", "Happiness", "[0,1]")]
)

with MediaPackageWriter("corpus.mediapkg", license="Internal research use") as w:
    # Use same track definition for multiple videos
    w.add_video("v001", "video1.mp4")
    w.add_track("v001", emotions, emotions_df_1)

    w.add_video("v002", "video2.mp4")
    w.add_track("v002", emotions, emotions_df_2)  # Same track definition
```

A track name used in several videos must have the same definition each time.
Otherwise `add_track` raises `ValueError`.

### Make a package byte-reproducible

Pass both `created` and `package_id`. The same input then gives the same bytes:

```python
from datetime import UTC, datetime

MediaPackageWriter(
    "corpus.mediapkg",
    created=datetime(2025, 1, 1, tzinfo=UTC),
    package_id="6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41",
    license="Internal research use",
)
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

The writer stores the dict as JSON text on the series (`toolDataModel`), as in
format 0.2. Tools are not described as separate entities yet; that is planned
for a later version.

The field survives the import–export cycle: `MediaPackageReader.track_def()`
returns it unchanged, so an importer can route each series back to the right
model. A package that passes through several tools carries one entry per tool.
Each tool may add or update its own entry, but must leave other tools’ entries
unchanged. Each entry must be valid JSON; anything else raises `ValueError` when
the series is created. See the [tutorial](../tutorial/getting-started.md) for
the full example.

## What Gets Written

When you call `write()` (or exit the context manager), a ZIP file is created. It
is an [RO-Crate 1.2](https://w3id.org/ro/crate/1.2) that conforms to the MAVA
profile:

```
output.mediapkg
├── ro-crate-metadata.json   # All metadata, as JSON-LD
└── v001/
    ├── emotions.parquet     # Track data, one Parquet file per series
    ├── transcript.parquet
    └── talk.mp4             # Only if you passed file= to add_video
```

`ro-crate-metadata.json` is a flat list of entities (`@graph`):

- the package (root `Dataset`): name, description, publication date, license,
  package UUID, the videos it is `about` and the files it contains (`hasPart`);
- one `VideoObject` per video (`#v001`), with `src` as `contentUrl`;
- one `File` per series, also typed with its series type (for example
  `ObservationSeries`), with its columns as `PropertyValue` entities in
  `variableMeasured`;
- one `CreateAction` per derived series (`derived_from` + `method`);
- the license entity, and the video `File` when included.

See
[Getting Started](../tutorial/getting-started.md#5-the-mediapkg-format-at-a-glance)
for an excerpt.

## Class References

For complete class documentation, see:

- [MediaPackageWriter](../generated/mava_exchange.writer.MediaPackageWriter.rst) -
  Package Writer
