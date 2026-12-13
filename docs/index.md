# MAVA Exchange Documentation

A lightweight interchange format for video annotations.

## What is MediaPkg?

MediaPkg (`.mediapkg`) packages video annotation data in a portable format. It
uses:

- **Parquet** for efficient columnar storage
- **[RO-Crate 1.2](https://w3id.org/ro/crate/1.2)** for the metadata: a JSON-LD
  file `ro-crate-metadata.json` that follows the MAVA profile
- **ZIP** for bundling (optionally with the video file itself)

## Quick Example

```python
from mava_exchange import MediaPackageWriter, ObservationSeries, DimensionSpec

# Define a track
emotions = ObservationSeries(
    name="emotions",
    description="Face emotions",
    sampling_interval=0.5,
    dimensions=[DimensionSpec("happy", "Happiness", "[0,1]")]
)

# Write package (a license, URL or terms of use, is required)
with MediaPackageWriter("output.mediapkg", license="Internal research use") as w:
    w.add_video("v001", "video.mp4")
    w.add_track("v001", emotions, df)
```

[See full tutorial →](tutorial/getting-started)

## Contents

```{toctree}
:maxdepth: 2
:caption: Getting Started

tutorial/getting-started
tutorial/sharing
```

```{toctree}
:maxdepth: 1
:caption: User Guide

reference-guide/writer
reference-guide/reader
reference-guide/tracks
reference-guide/validate
reference-guide/profile-rules
reference-guide/cli
```

```{toctree}
:maxdepth: 1
:caption: Reference Guide

reference-guide/index
```

```{toctree}
:maxdepth: 1
:caption: Specification

specification
ontology
viewer
```
