# MediaPkg Format Specification

**Format version:** 0.3 (draft) · **Profile:**
`https://w3id.org/mava/profile/0.3` · **Ontology:**
`https://w3id.org/mava/ontology#` (prefix `mava:`) · **Repository:**
https://github.com/sdsc-ordes/mava-exchange · **License:** Apache 2.0

## Status

Draft. The format version is the version of the MAVA profile that
`ro-crate-metadata.json` conforms to. Packages written by mava-exchange 0.3.0 or
earlier describe themselves in `manifest.json` instead (formats 0.1 and 0.2);
they are not 0.3 packages, but `MediaPackageReader` and the viewer still read
them. Why the format looks as it does is recorded in the
[design decisions](https://sdsc-ordes.github.io/mava-exchange/decisions/index.html).

The key words MUST, MUST NOT, SHOULD and MAY are to be interpreted as in
[RFC 2119](https://www.rfc-editor.org/rfc/rfc2119). Each rule names how it is
checked: a profile rule (`mp:...`, written in
[SHACL](https://www.w3.org/TR/shacl/) and listed on the
[profile rules page](profile)), a check on the Parquet file, or "not checked".
`mediapkg-validate` reports a broken MUST as an error and a broken SHOULD as a
warning (with `--strict`).

## 1. Package

- A `.mediapkg` file MUST be a ZIP archive. File extension: `.mediapkg`; media
  type: `application/vnd.mava.mediapkg+zip` (provisional).
- It MUST hold `ro-crate-metadata.json` at the archive root: an attached
  [RO-Crate 1.3](https://w3id.org/ro/crate/1.3) that conforms to the MAVA
  profile 0.3. Everything RO-Crate 1.3 requires applies and is not repeated here
  (checked by `just rocrate-validate`, with
  [roc-validator](https://github.com/crs4/rocrate-validator)).
- Every other file is a Parquet file holding one series of one video. The
  reference writer places it at `<video_id>/<fileName>.parquet`; readers find a
  series' file by its `@id`, not by this layout. A series whose file is missing
  from the archive is an error (Parquet check).

### 1.1 JSON form

- `@context` MUST be `["https://w3id.org/ro/crate/1.3/context", {...}]`, where
  the object holds the MAVA terms (`MAVA_CONTEXT` in `crate.py`). No other
  context URL and no nested `@context` or `@import` (checked when the crate is
  parsed; the context is never downloaded).
- Every key MUST be the short term of this context, as in the examples below
  (`hasParent`, not `mava:hasParent` or a full IRI). Readers MAY read the crate
  as plain JSON, and the reference reader and the viewer do (not checked).
- A property with one value MAY be written as a single value or as a one-item
  list; readers MUST accept both. The reference writer writes a single value.
- The crate MUST be valid JSON without `NaN` or `Infinity` (checked when read).

### 1.2 Order

Order is information and is carried only by `position`: an integer, 0 or more.
The order of JSON arrays (`about`, `hasPart`, `variableMeasured`) carries no
meaning, because RDF does not keep it
([decision 8](https://sdsc-ordes.github.io/mava-exchange/decisions/0008-order-by-position.html)).
Readers sort by `position`.

## 2. Root data entity

The root (`./`, a `Dataset`) is the package.

- MUST conform to `https://w3id.org/mava/profile/0.3` (`mp:RootConformsTo`).
- MUST have an `identifier` that references a `PropertyValue` whose `value` is
  `urn:uuid:<uuid>`: the package UUID, the same across copies
  (`mp:RootIdentifier`).
- MUST have a `license` (`mp:RootLicense`): a license URL, or a local
  `CreativeWork` whose `description` states the terms of use.
- MUST have exactly one `datePublished`, when the package was written
  (`mp:RootDatePublished`).
- MUST be `about` at least one video (`mp:RootAbout`), and only about
  `VideoObject`s (`mp:RootAboutVideos`).
- MUST list every series in `hasPart` (`mp:SeriesInHasPart`), and nothing else
  (`mp:RootHasPartSeries`).
- The reference writer also writes `name` and `description`, and describes the
  profile as a contextual entity (`@type` `["CreativeWork", "Profile"]`).

The root of the example corpus with its identifier and license (`hasPart`
shortened to two of its 20 series):

```json
[
  {
    "@id": "./",
    "@type": "Dataset",
    "conformsTo": { "@id": "https://w3id.org/mava/profile/0.3" },
    "identifier": { "@id": "#package-id" },
    "name": "MAVA example corpus",
    "description": "Example corpus: real segments (tagesschau hierarchy, silent_child face regions).",
    "datePublished": "2025-01-01T00:00:00+00:00",
    "license": { "@id": "#license" },
    "about": [{ "@id": "#silent_child" }, { "@id": "#tagesschau" }],
    "hasPart": [
      { "@id": "tagesschau/shots.parquet" },
      { "@id": "tagesschau/happy.parquet" }
    ]
  },
  {
    "@id": "#package-id",
    "@type": "PropertyValue",
    "name": "Package UUID",
    "propertyID": "uuid",
    "value": "urn:uuid:6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41"
  },
  {
    "@id": "#license",
    "@type": "CreativeWork",
    "name": "Terms of use",
    "description": "Example data for testing mava-exchange; the annotations refer to copyrighted videos that are not included."
  }
]
```

## 3. Videos

One `VideoObject` per video, `@id` `#<video_id>`. The videos are not in the
package; the package points to them.

- MUST be listed in the root's `about` (`mp:VideoInRoot`).
- MUST have exactly one `contentUrl`: where the video is (`mp:VideoContentUrl`).
- MUST have exactly one `position`, its order in the package
  (`mp:VideoPosition`). Positions MUST be unique (`mp:VideoPositionUnique`).
  Gaps are allowed.
- MAY have `name` (the title), `width` and `height` (pixels), `duration` (ISO
  8601, e.g. `PT90S`) and `frameRate`: frames per second as a decimal, the W3C
  media ontology's `ma:frameRate` (`mp:VideoFrameRate`).

```json
{
  "@id": "#tagesschau",
  "@type": "VideoObject",
  "position": 1,
  "name": "Tagesschau (segment)",
  "contentUrl": "tagesschau.mp4",
  "width": "1280",
  "height": "720",
  "duration": "PT90.0S",
  "frameRate": "25.0"
}
```

## 4. Series

A series is the data of one track for one video: a Parquet file, described as a
data entity whose `@id` is its path in the archive. It is typed `File` and one
series class (`mp:SeriesIsFile`):

| Series class           | Rows                                                                 | Fixed columns                                 |
| ---------------------- | -------------------------------------------------------------------- | --------------------------------------------- |
| `ObservationSeries`    | values sampled over time (`mava:ObservationPoint`)                   | `start_seconds`                               |
| `AnnotationSeries`     | intervals with a text (`mava:AnnotationSegment`)                     | `start_seconds`, `end_seconds`, `annotations` |
| `AnnotationListSeries` | intervals with a list of texts                                       | `start_seconds`, `end_seconds`, `annotations` |
| `RegionSeries`         | detections over time, one row per detection (`mava:RegionDetection`) | `start_seconds`, `cluster_id`, `label`        |

`ObservationSeries` and `RegionSeries` are _sampled_ series and add one
dimension column per measured quantity (§5.1).

- MUST have exactly one `name`, the track name (`mp:SeriesName`). It is free
  text and need not be unique.
- MUST have exactly one `fileName`: the track's key and the name of its Parquet
  file, without `.parquet` (`mp:SeriesFileName`). It uses only lowercase
  letters, digits, `.`, `_` and `-`, and starts with a letter or digit. File
  names MUST be unique within a video (`mp:SeriesFileNamesUnique`). The same
  `fileName` in several videos is the same track
  ([decision 11](https://sdsc-ordes.github.io/mava-exchange/decisions/0011-free-text-names.html)).
- A tool that exports the same tracks again SHOULD give each track the same
  `fileName` every time (not checked), so that tools importing the package can
  match the tracks. The reference writer derives it from the name when a tool
  sets none (`file_name` of a track).
- MUST have exactly one `description` (`mp:SeriesDescription`).
- MUST be `about` exactly one `VideoObject` (`mp:SeriesAbout`).
- MUST have exactly one `position`, its order within its video
  (`mp:SeriesPosition`). Positions MUST be unique within the video
  (`mp:SeriesPositionUnique`). Gaps are allowed.
- A sampled series SHOULD declare `samplingInterval`, the seconds between
  samples (`mp:SampledInterval`), as a double (`mp:SampledIntervalType`).
- The reference writer also writes `encodingFormat`
  (`application/vnd.apache.parquet`) and `contentSize` (bytes).

```json
{
  "@id": "tagesschau/happy.parquet",
  "@type": ["File", "ObservationSeries"],
  "position": 10,
  "name": "happy",
  "fileName": "happy",
  "description": "Happy",
  "encodingFormat": "application/vnd.apache.parquet",
  "contentSize": "3786",
  "about": { "@id": "#tagesschau" },
  "variableMeasured": [
    { "@id": "#tagesschau/happy/start_seconds" },
    { "@id": "#tagesschau/happy/score" }
  ],
  "samplingInterval": 0.5,
  "hasParent": { "@id": "tagesschau/face_emotions.parquet" },
  "hasToolDataModel": { "@id": "#tagesschau/happy/tool-data-model/tibava" }
}
```

## 5. Columns

A series MUST list its Parquet columns in `variableMeasured`
(`mp:SeriesColumns`), one `PropertyValue` per column
([decision 7](https://sdsc-ordes.github.io/mava-exchange/decisions/0007-columns-as-property-values.html)):

- MUST have exactly one `name`, the Parquet column name (`mp:ColumnName`),
  unique within the series (`mp:SeriesColumnNamesUnique`).
- MUST have exactly one `position`, its place in the Parquet file
  (`mp:ColumnPosition`), unique within the series
  (`mp:SeriesColumnPositionsUnique`). `start_seconds` MUST be at position 0
  (`mp:SeriesStartColumn`).
- MUST have exactly one `propertyID`, the IRI of the MAVA property the column
  holds (`mp:ColumnPropertyID`). No datatype is written: it follows from the
  property.

| Column                          | `propertyID`                                                           | Parquet type   |
| ------------------------------- | ---------------------------------------------------------------------- | -------------- |
| `start_seconds`                 | `mava:atTime` (sampled series), `mava:startTime` (interval series)     | `DOUBLE`       |
| `end_seconds`                   | `mava:endTime`                                                         | `DOUBLE`       |
| `annotations`                   | `mava:stringValue` (`AnnotationSeries`)                                | `STRING`       |
| `annotations`                   | `mava:listValue` (`AnnotationListSeries`)                              | `LIST<STRING>` |
| `cluster_id`                    | `mava:clusterId`                                                       | `INT64`        |
| `label`                         | `mava:identityLabel` (may be null)                                     | `STRING`       |
| `x`, `y`, `w`, `h`, `det_score` | `mava:x`, `mava:y`, `mava:width`, `mava:height`, `mava:detectionScore` | `DOUBLE`       |
| any other                       | `mava:numericValue` (a dimension)                                      | `DOUBLE`       |

Required columns: interval series MUST have `end_seconds`
(`mp:IntervalEndColumn`) and `annotations` (`mp:IntervalAnnotationsColumn`); a
`RegionSeries` MUST have `cluster_id` (`mp:RegionClusterColumn`) and `label`
(`mp:RegionLabelColumn`); a sampled series MUST have at least one dimension
(`mp:SampledDimensionColumn`). The Parquet types are not checked.

The two columns of the series in §4: the fixed column `start_seconds` and the
dimension `score` (§5.1):

```json
[
  {
    "@id": "#tagesschau/happy/start_seconds",
    "@type": "PropertyValue",
    "name": "start_seconds",
    "position": 0,
    "propertyID": { "@id": "mava:atTime" }
  },
  {
    "@id": "#tagesschau/happy/score",
    "@type": ["PropertyValue", "Dimension"],
    "name": "score",
    "position": 1,
    "propertyID": { "@id": "mava:numericValue" },
    "description": "Happy",
    "minValue": 0.0,
    "maxValue": 1.0
  }
]
```

### 5.1 Dimensions

A dimension is a column of a sampled series that holds one measured quantity
([decision 4](https://sdsc-ordes.github.io/mava-exchange/decisions/0004-dimensions-per-series.html)).
It is also typed `Dimension`.

- SHOULD have a `description` (`mp:DimensionDescription`).
- MAY have a range: `minValue` and/or `maxValue`, numbers
  (`mp:DimensionMinValue`, `mp:DimensionMaxValue`), or, for a range that is not
  numeric (e.g. `categorical`), `valueRange` as text. The range is not checked
  against the data.
- In a `RegionSeries`, the dimensions `x`, `y`, `w`, `h` (the box, top-left
  origin, normalized to the frame) and `det_score` (detection confidence) MUST
  lie in `[0,1]` when present (Parquet check).

## 6. Relationships between series

([decision 9](https://sdsc-ordes.github.io/mava-exchange/decisions/0009-relationships-between-series.html))

- `hasParent`: where a series lives in a tree. At most one (`mp:SeriesParent`),
  a series of the same video (`mp:SeriesParentSameVideo`), and parents MUST NOT
  lead back to the series (`mp:SeriesParentNoCycle`).
- `derivedFrom`: the series a series was computed from, one or more, each a
  series of the same video (`mp:SeriesSourceSameVideo`); sources MUST NOT lead
  back to the series (`mp:SeriesDerivationNoCycle`).
- `derivationMethod`: how, as text (e.g. `argmax`). A series with sources MUST
  have exactly one non-empty method (`mp:SeriesMethod`); a method alone is
  allowed.
- A parent or source that is not in the package is an error: the rules above
  report it, as it is not a series of the same video.

In the example corpus, `shot_sizes` lives under `shots` and is computed from
three scores by `argmax` (its other properties left out):

```json
{
  "@id": "tagesschau/shot_sizes.parquet",
  "@type": ["File", "AnnotationSeries"],
  "name": "shot_sizes",
  "hasParent": { "@id": "tagesschau/shots.parquet" },
  "derivedFrom": [
    { "@id": "tagesschau/close_up.parquet" },
    { "@id": "tagesschau/medium_shot.parquet" },
    { "@id": "tagesschau/long_shot.parquet" }
  ],
  "derivationMethod": "argmax"
}
```

## 7. Tool data models

A series MAY record, per tool, which internal data model of that tool it came
from, so the tool can import it again without loss
([decision 5](https://sdsc-ordes.github.io/mava-exchange/decisions/0005-tool-data-model.html)).

- `hasToolDataModel` MUST refer to `ToolDataModel` entities
  (`mp:SeriesToolDataModel`), at most one per tool (`mp:SeriesToolNamesUnique`).
- A `ToolDataModel` MUST have exactly one `toolName` that is not blank
  (`mp:ToolDataModelName`). It MAY have one `toolDataModelMetadata`: a JSON
  object written as JSON text and typed `rdf:JSON` by the context
  (`mp:ToolDataModelMetadata`; that it is an object is checked by the writer and
  the reader). Its content is defined by that tool.
- The reference writer types it `["StructuredValue", "ToolDataModel"]` and names
  it `"<tool> data model"`, as RO-Crate asks every entity for a schema.org type
  and a name.
- Tools ignore other tools' entries and keep them unchanged.

The tool data model of the series in §4:

```json
{
  "@id": "#tagesschau/happy/tool-data-model/tibava",
  "@type": ["StructuredValue", "ToolDataModel"],
  "name": "tibava data model",
  "toolName": "tibava",
  "toolDataModelMetadata": "{\"model\":\"SCALAR\"}"
}
```

## 8. Parquet data

Each series file MUST be a valid Parquet file. Checked on the Parquet file:

- Every declared column MUST be present (error); undeclared columns give a
  warning. Column order in the file is not checked; writers SHOULD write the
  declared order.
- `start_seconds`: seconds from the start of the video, never null, never
  negative, and rows MUST be ordered by it (equal values allowed, e.g. several
  detections at one time in a `RegionSeries`)
  ([decision 3](https://sdsc-ordes.github.io/mava-exchange/decisions/0003-time-in-seconds.html)).
- `end_seconds`: never null, and greater than `start_seconds` in every row.
- `annotations` of an `AnnotationListSeries`: lists of strings.
- Dimensions of an `ObservationSeries` or `RegionSeries`: numeric; nulls give a
  warning.
- Times past the video's `duration` give a warning; a series with 0 rows gives a
  warning.
- `cluster_id` and `label` may hold any values; several clusters may share a
  label, and labels may be missing.

## 9. Validation

`mediapkg-validate <package>` checks the profile rules on the RDF graph of
`ro-crate-metadata.json` (with [pyshacl](https://github.com/RDFLib/pySHACL)) and
the Parquet files as in §8. With `--strict` it also reports the SHOULD rules.
`just rocrate-validate <package>` checks the RO-Crate 1.3 rules with
roc-validator.

## 10. RDF

`ro-crate-metadata.json` is JSON-LD, so its RDF is its graph
([decision 10](https://sdsc-ordes.github.io/mava-exchange/decisions/0010-rdf-export-is-the-crate.html)).
The crate's ids are relative; a consumer resolves them against a base of its
choice. Rows are not RDF
([decision 2](https://sdsc-ordes.github.io/mava-exchange/decisions/0002-rdf-is-not-the-transport.html)):
the column properties say what each value means, so a tool can convert them.

Vocabularies used: schema.org and RO-Crate (`http://schema.org/`), MAVA
(`https://w3id.org/mava/ontology#`), the W3C media ontology
(`http://www.w3.org/ns/ma-ont#`, for `frameRate`), XML Schema datatypes and
`rdf:JSON`.

## 11. Full example

The examples above come from the example corpus. Its complete
`ro-crate-metadata.json`, and its RDF, are on the
[example page](https://sdsc-ordes.github.io/mava-exchange/example-manifest.html).
