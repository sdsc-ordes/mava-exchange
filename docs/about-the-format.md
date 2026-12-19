# About the format

MediaPkg (`.mediapkg`) is a compressed interchange format for time-based
annotations on video files. It is made for exchanging the output of video
annotation and analysis tools — emotion scores, shot boundaries, transcripts,
scene labels, face regions — between those tools.

A `.mediapkg` file is a ZIP archive shaped as a Research Object Crate
([RO-Crate](https://www.researchobject.org/ro-crate/)) that conforms to a MAVA
[profile](https://www.researchobject.org/ro-crate/profiles) of RO-Crate. It
contains:

- `ro-crate-metadata.json`: a JSON-LD file with the metadata, following
  RO-Crate. It describes the package, its videos, its annotation series and what
  every column means, in terms of the MAVA ontology
- one Parquet file per annotation series per video, holding the data

The rules a package has to follow are in the [specification](specification). Why
the format looks the way it does is recorded in the
[design decisions](decisions/index).

## Why a new format

Tools in the video annotation space produce many kinds of output, and they
exchanged it as plain TSV or CSV files without a shared vocabulary. That made it
hard for one tool to use another tool's results.

MediaPkg separates two concerns:

- **Data transport:** Parquet inside ZIP — fast, compressed and columnar.
- **Meaning:** the package metadata, which is JSON-LD (an RO-Crate) and links
  every series and column to the MAVA ontology.

This mirrors what GeoParquet does for geospatial data: efficient binary data
with metadata that says what it means. See [related formats](related-formats)
for how MediaPkg compares with other formats.
