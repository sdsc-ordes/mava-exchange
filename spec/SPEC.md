# MediaPkg Format Specification

**Version:** 0.3 (Draft) **Repository:**
https://github.com/smaennel/mava-exchange **Ontology:**
https://w3id.org/mava/ontology# **License:** Apache 2.0

## Status

This is an early draft specification. It is being developed in the context of
the TIBAV-A and videoscope use cases at ETH Zurich / Swiss Data Science Center.
Feedback welcome via GitHub issues.

The key words MUST, MUST NOT, REQUIRED, SHOULD, SHOULD NOT, RECOMMENDED, MAY,
and OPTIONAL in this document are to be interpreted as described in
[RFC 2119](https://www.rfc-editor.org/rfc/rfc2119).

## 1. Introduction

MediaPkg (`.mediapkg`) is a lightweight, compressed interchange format for
time-based annotations on video files. It is designed for efficient exchange
between video annotation and processing tools without the overhead of full RDF
serialisation.

A `.mediapkg` file is a ZIP archive containing:

- A `manifest.jsonld` describing the corpus, its videos, their annotation
  series, and the meaning of every column. The manifest is an RDF graph,
  written as JSON-LD in one fixed shape that is also easy to read as plain JSON
- One or more Parquet files — one per annotation track per video — containing
  the actual annotation data

The format is backed by the MAVA ontology, which provides a shared vocabulary
for video annotation and multimodal analysis tools.

---

## 2. Motivation

Tools in the video annotation space produce a variety of outputs — emotion
scores, shot boundaries, transcripts, scene labels, and others. These outputs
are currently exchanged as plain TSV or CSV files with no shared vocabulary,
making interoperability between tools difficult.

A previous approach exported all data to RDF/Turtle. While semantically rich,
this proved too slow for large videos — serialisation of a single video's
annotations could take ten minutes or more.

MediaPkg addresses this by separating two concerns:

- **Data transport** — handled by Parquet inside ZIP, which is fast, compressed,
  and columnar
- **Semantic meaning** — handled by the MAVA ontology and a JSON-LD `@context`
  in the manifest

This mirrors the approach taken by GeoParquet in the geospatial domain:
efficient binary data with attached semantic metadata.

---

## 3. Relation to Existing Standards

### GeoParquet

MediaPkg is directly inspired by [GeoParquet](https://geoparquet.org/).
GeoParquet embeds metadata inside Parquet files under a `geo` key to describe
geometry columns. MediaPkg uses the same mechanism (a `mj` key in the Parquet
metadata) and extends it with a JSON-LD context for full ontology linkage.

| Concept           | GeoParquet                               | MediaPkg                            |
| ----------------- | ---------------------------------------- | ----------------------------------- |
| Container         | `.parquet` file                          | `.mediapkg` ZIP archive             |
| Metadata location | Embedded in Parquet `key_value_metadata` | `manifest.jsonld` in ZIP            |
| Semantic layer    | None (operational only)                  | JSON-LD `@context` → MAVA ontology  |
| Coordinate system | WGS84 (spatial)                          | Seconds from video start (temporal) |
| Multi-file corpus | Not addressed                            | Multiple videos in one archive      |

### ELAN / EAF

[ELAN](https://archive.mpi.nl/tla/elan) (EUDICO Linguistic Annotator) is the
dominant annotation tool in linguistics and multimodal research. It stores
annotations in the EAF format (ELAN Annotation Format) — an XML file organised
around **tiers**: named layers that group time-aligned annotations. Tiers can be
hierarchically connected and linked to linguistic types.

EAF is the primary export format of several tools in the MAVA project context,
including TIB-AV-A. MediaPkg is not a replacement for EAF — it serves a
different purpose:

| Concept             | EAF                                        | MediaPkg                               |
| ------------------- | ------------------------------------------ | -------------------------------------- |
| Primary use         | Human annotation and transcription         | Machine-generated analysis output      |
| Data model          | Tiers with typed, hierarchical annotations | Flat observation and annotation series |
| Numeric time-series | Not supported                              | First-class (ObservationSeries)        |
| File format         | XML                                        | Parquet inside ZIP                     |
| Corpus packaging    | One file per recording                     | Multiple videos in one archive         |
| Performance         | Slow to parse at scale                     | Columnar, fast reads                   |

A future integration goal is to allow tools to import EAF annotations into
`.mediapkg` as `AnnotationSeries` tracks, enabling combined analysis of human
annotations and AI-generated observation data in a single package.

### CLARIN / CMDI

[CLARIN](https://www.clarin.eu) (Common Language Resources and Technology
Infrastructure) is the European research infrastructure for language resources.
Its metadata standard is
[CMDI](https://www.clarin.eu/content/cmdi-component-metadata-infrastructure)
(Component Metadata Infrastructure) — a flexible, component-based XML metadata
framework standardised in ISO 24622.

CMDI operates at a different level than MediaPkg: it describes **resources**
(corpora, recordings, tools) rather than the annotation data inside them. A CMDI
record for a video corpus would describe who created it, what language is
spoken, what tools were used, and where the data can be found — but not the
content of the annotations themselves.

The two are complementary:

| Concept     | CMDI                                 | MediaPkg                      |
| ----------- | ------------------------------------ | ----------------------------- |
| Describes   | The resource (corpus-level metadata) | The annotation data           |
| Format      | XML                                  | JSON-LD + Parquet             |
| Audience    | Archive infrastructure, discovery    | Analysis tools, data exchange |
| Granularity | Corpus and recording level           | Track and row level           |

For CLARIN-compliant archiving, a `.mediapkg` corpus would be described by a
CMDI metadata record that references the package as a resource. The MAVA
ontology provides the semantic vocabulary that bridges the two levels.

### Frictionless Data

[Frictionless Data](https://frictionlessdata.io/) is a framework for describing,
validating, and packaging tabular data. It supports Parquet files through a
generic `datapackage.json` metadata file that declares table schemas with column
types, constraints, and human-readable descriptions.

**The fundamental difference is architectural**: Frictionless is built around
**domain-agnostic tooling** that works with any tabular data — its value lies in
generic validation and packaging infrastructure that users adapt to their domain
by writing schemas. MediaPkg is built around a **domain-specific ontology**
(MAVA) that defines the semantics of video annotations — tooling is written to
support this ontology, not the other way around.

| Concept           | Frictionless Data                          | MediaPkg                                                                 |
| ----------------- | ------------------------------------------ | ------------------------------------------------------------------------ |
| Domain            | Generic tabular data                       | Video annotations (time-series + intervals)                              |
| Semantic layer    | None (operational metadata only)           | JSON-LD `@context` → MAVA ontology                                       |
| Schema            | Table Schema (columns, types, constraints) | Track types (ObservationSeries, AnnotationSeries) with ontology mappings |
| Multi-file corpus | Flat collection of unrelated tables        | Hierarchical structure (videos → tracks)                                 |
| Use case          | Data validation and publishing             | Tool interoperability with semantic precision                            |

### W3C Web Annotation

The W3C Web Annotation model is general-purpose but verbose and does not have
first-class support for dense numeric time-series (e.g. scores sampled every
0.5s). MediaPkg reuses the MAVA ontology's annotation vocabulary but does not
require full Web Annotation compliance.

### WebVTT

WebVTT is well-suited for subtitles but is a plain text format with no support
for structured or numeric properties. It cannot represent multi-dimensional
observation scores or structured interval annotations.

---

## 4. File Format

### Extension and MIME type

- File extension: `.mediapkg`
- MIME type: `application/vnd.mava.mediapkg+zip` (provisional)

### Structure

A `.mediapkg` file MUST be a valid ZIP archive (as defined by
[PKWARE ZIP](https://pkware.cachefly.net/webdocs/casestudies/APPNOTE.TXT)) using
DEFLATE compression.

It MUST contain a `manifest.jsonld` at the root of the archive.

It MUST contain at least one Parquet file referenced by the manifest.

```
corpus.mediapkg
  manifest.jsonld
  video_001/
    emotions.parquet
    transcript.parquet
    shots.parquet
    face_emotions.parquet
  video_002/
    emotions.parquet
    transcript.parquet
    ...
```

Writers SHOULD put each video's files in a folder named by the video id. Readers
MUST locate files only through each series' `file` path.

---

## 5. manifest.jsonld

The manifest is an RDF graph. Normatively, the graph MUST conform to the SHACL
shapes in `spec/mava.shacl.ttl` (see §9). It is serialized in the package only
as JSON-LD, and only in one fixed compacted, nested shape, so that consumers can
read it as plain JSON without a JSON-LD processor:

```
package ─ videos[] ─ series[] ─ columns[]   (+ tools[] per series)
```

### Serialization rules

- `manifest.jsonld` MUST be UTF-8 JSON. `NaN` and `Infinity` MUST NOT occur.
- `@context` MUST be the top-level key and MUST be the object in
  `spec/mava.context.jsonld`, copied verbatim. A remote (string) context and any
  nested `@context` MUST NOT occur. Consumers MUST NOT fetch anything over the
  network to read a manifest.
- Keys MUST be the compact terms of that context (`id`, `type`, `videos`, …),
  nested as shown in the example below: `videos` is a list of video objects,
  each video has a `series` list, each series has a `columns` list and an
  optional `tools` list. References between series (`parent`, `derivedFrom`) are
  id strings, never embedded objects.
- Floating-point values are `xsd:double`; integers (`frameWidth`, `frameHeight`)
  are `xsd:integer`. Writers MUST write JSON numbers for both.

### Identifiers

All ids are absolute IRIs; there is no `@base`.

| Node    | id                                                         |
| ------- | ---------------------------------------------------------- |
| package | `urn:uuid:<uuid>` (or `<base_uri><uuid>` for an http(s) base) |
| video   | `<package id>#<video id>`                                  |
| series  | `<package id>#<video id>/<series name>`                    |

`<video id>` and `<series name>` MUST be percent-encoded exactly like SPARQL
`ENCODE_FOR_URI` (everything except `A–Z a–z 0–9 - _ . ~`). A writer MUST draw a
new UUID for every package unless the caller fixes it; a byte-reproducible
package needs a fixed `created` and a fixed package UUID.

### Terms

| Key                | Property                 | On       | Required | Value                                    |
| ------------------ | ------------------------ | -------- | -------- | ---------------------------------------- |
| `formatVersion`    | `mava:formatVersion`     | package  | yes      | `"0.3"`                                  |
| `created`          | `dcterms:created`        | package  | yes      | `xsd:dateTime`                           |
| `description`      | `dcterms:description`    | package, series, column | no | string                    |
| `videos`           | `mava:hasVideo`          | package  | ≥ 1      | video objects                            |
| `title`            | `dcterms:title`          | video    | no       | string                                   |
| `src`              | `ebucore:hasLocator`     | video    | yes      | string (URI or path)                     |
| `frameWidth`/`frameHeight` | `ebucore:frameWidth`/`frameHeight` | video | no | positive integer           |
| `fps`              | `mava:frameRate`         | video    | no       | positive double                          |
| `durationSeconds`  | `mava:durationSeconds`   | video    | no       | positive double                          |
| `series`           | `mava:hasAnalysis`       | video    | ≥ 1      | series objects                           |
| `name`             | `dcterms:identifier` (series), `csvw:name` (column) | series, column | yes | non-empty string |
| `file`             | `mava:dataFile`          | series   | yes      | archive path ending in `.parquet`, unique |
| `samplingInterval` | `mava:samplingInterval`  | series   | no       | positive double (seconds)                |
| `parent`           | `mava:hasParent`         | series   | no       | id of a series of the same video         |
| `derivedFrom`      | `mava:derivedFrom`       | series   | no       | ids of series of the same video          |
| `method`           | `mava:derivationMethod`  | series   | if `derivedFrom` | string                           |
| `columns`          | `mava:hasColumn`         | series   | yes      | ordered list (`rdf:List`) of columns     |
| `property`         | `mava:columnProperty`    | column   | yes      | ontology property the values stand for   |
| `datatype`         | `csvw:datatype`          | column   | yes      | `xsd:double`, `xsd:integer`, `xsd:string`, `xsd:boolean` |
| `range`            | `mava:valueRange`        | Dimension column | no | string, e.g. `"[0,1]"`              |
| `tools`            | `mava:hasToolDataModel`  | series   | no       | `{tool, metadata}` objects               |
| `tool`             | `mava:toolName`          | tool     | yes      | non-empty string, unique per series      |
| `metadata`         | `mava:toolDataModelMetadata` | tool | no       | JSON object (`rdf:JSON`)                 |

`type` is `MediaPackage`, `Video`, one of the four series types (§6), or
`Dimension` on a column that holds a measured quantity.

The parent graph MUST be acyclic.

### Example (abridged)

```json
{
  "@context": { "…": "verbatim copy of spec/mava.context.jsonld" },
  "id": "urn:uuid:6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41",
  "type": "MediaPackage",
  "formatVersion": "0.3",
  "created": "2025-01-01T00:00:00+00:00",
  "videos": [
    {
      "id": "urn:uuid:6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41#tagesschau",
      "type": "Video",
      "src": "tagesschau.mp4",
      "fps": 25.0,
      "series": [
        {
          "id": "urn:uuid:6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41#tagesschau/happy",
          "type": "ObservationSeries",
          "name": "happy",
          "description": "Happy",
          "file": "tagesschau/happy.parquet",
          "samplingInterval": 0.5,
          "parent": "urn:uuid:6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41#tagesschau/face_emotions",
          "columns": [
            { "name": "start_seconds", "property": "mava:atTime", "datatype": "xsd:double" },
            { "name": "score", "type": "Dimension", "property": "mava:numericValue",
              "datatype": "xsd:double", "description": "Happy", "range": "[0,1]" }
          ],
          "tools": [{ "tool": "tibava", "metadata": { "model": "SCALAR" } }]
        }
      ]
    }
  ]
}
```

---

## 6. Track Types

MediaPkg defines four series types. The table of each type gives the `columns`
entries the manifest MUST declare (`name`, `property`, and for numbers `datatype`
`xsd:double`), in this order, `start_seconds` first; SHACL enforces them. The core distinction in the MAVA ontology is
between dense time-series data (`ObservationSeries`) and sparse interval
annotations (`AnnotationSeries`, `AnnotationListSeries`); `RegionSeries` (added
in 0.2) extends the model to spatial detections such as bounding boxes.

### 6.1 ObservationSeries

An `ObservationSeries` is a dense, regularly sampled time-series of numeric
values. Each row is a `mava:ObservationPoint`.

**Required columns:**

| Column          | Maps to       | Parquet type | Description                                                                |
| --------------- | ------------- | ------------ | -------------------------------------------------------------------------- |
| `start_seconds` | `mava:atTime` | `DOUBLE`     | Time of the observation in seconds from video start. MUST be non-negative. |

**Dimension columns:** One or more columns, each declared in the series'
`columns` with `"type": "Dimension"`, `property` `mava:numericValue` and
`datatype` `xsd:double`. Every column after `start_seconds` MUST be a Dimension.

**Examples of ObservationSeries tracks:** emotion scores, explosion detection
scores, interior/exterior classification scores, any dense ML model output.

### 6.2 AnnotationSeries

An `AnnotationSeries` is a sparse set of interval annotations. Each row is a
`mava:AnnotationSegment` with a start time, end time, and a string value.

**Required columns:**

| Column          | Maps to            | Parquet type | Description                                                           |
| --------------- | ------------------ | ------------ | --------------------------------------------------------------------- |
| `start_seconds` | `mava:startTime`   | `DOUBLE`     | Start of the interval in seconds. MUST be non-negative.               |
| `end_seconds`   | `mava:endTime`     | `DOUBLE`     | End of the interval in seconds. MUST be greater than `start_seconds`. |
| `annotations`   | `mava:stringValue` | `STRING`     | The annotation value for this segment.                                |

### 6.3 AnnotationListSeries

An `AnnotationListSeries` is a sparse set of interval annotations where each
segment has multiple simultaneous values. Each row is a
mava:AnnotationListSegment with a start time, end time, and a list of strings.

**Required columns:**

| Column          | Maps to          | Parquet type   | Description                                                           |
| --------------- | ---------------- | -------------- | --------------------------------------------------------------------- |
| `start_seconds` | `mava:startTime` | `DOUBLE`       | Start of the interval in seconds. MUST be non-negative.               |
| `end_seconds`   | `mava:endTime`   | `DOUBLE`       | End of the interval in seconds. MUST be greater than `start_seconds`. |
| `annotations`   | `mava:listValue` | `LIST<STRING>` | A list of string annotations for this segment.                        |

**Note on duration:** Duration is not stored as a column — it is derivable as
`end_seconds - start_seconds`. This avoids redundancy and potential
inconsistency.

**Note on timecodes:** Human-readable timecode strings (e.g. `HH:MM:SS.ms`) are
not stored in the interchange format. They are derivable from seconds and add no
information. Tools that need to display timecodes MUST compute them from
`start_seconds` / `end_seconds`.

**Examples of AnnotationSeries tracks:** shot boundaries, speech-to-text
transcripts, face emotion labels, scene labels.

### 6.4 RegionSeries

A `RegionSeries` is a series of spatial detections over time, in **long
format**: one row per detection, so many rows MAY share the same
`start_seconds`. Each row is a `mava:RegionDetection` — a bounding box with a
detection score and an identity. It was added in 0.2 for face/object detections.

**Required columns:**

| Column          | Maps to               | Parquet type | Description                                                                |
| --------------- | --------------------- | ------------ | -------------------------------------------------------------------------- |
| `start_seconds` | `mava:atTime`         | `DOUBLE`     | Time of the detection in seconds from video start. MUST be non-negative.   |
| `x`             | `mava:x`              | `DOUBLE`     | Box left edge, normalized to `[0,1]` of the frame width.                   |
| `y`             | `mava:y`              | `DOUBLE`     | Box top edge (top-left origin), normalized to `[0,1]` of the frame height. |
| `w`             | `mava:width`          | `DOUBLE`     | Box width, normalized to `[0,1]` of the frame width.                       |
| `h`             | `mava:height`         | `DOUBLE`     | Box height, normalized to `[0,1]` of the frame height.                     |
| `det_score`     | `mava:detectionScore` | `DOUBLE`     | Detection confidence. MUST be in `[0,1]`.                                  |
| `cluster_id`    | `mava:clusterId`      | `INT64`      | Machine cluster the detection belongs to. MUST be present.                 |
| `label`         | `mava:identityLabel`  | `STRING`     | Human identity label. Nullable; not unique and not 1:1 with `cluster_id`.  |

`x`, `y`, `w`, `h`, and `det_score` are **Dimension columns**, exactly as for
`ObservationSeries`, with the `property` shown above. `cluster_id` and `label`
are **fixed columns** (not Dimensions) that every `RegionSeries` MUST declare.

**Coordinate space.** Geometry is always **normalized** to the frame: `x`, `y`,
`w`, `h` MUST lie in `[0,1]` (top-left origin). Absolute pixel geometry is
recoverable from the normalized values via the video's `frameWidth` /
`frameHeight`.

**Identity model.** Identity lives on the timed rows, not in a sidecar.
`cluster_id` is the unsupervised machine cluster (stable, always present).
`label` is a human-applied name that MAY be missing, and several clusters MAY
share one label (e.g. a person split across clusters). Consumers MUST NOT assume
`cluster_id` ↔ `label` is one-to-one, and MUST NOT require label completeness or
uniqueness.

**Examples of RegionSeries tracks:** face bounding boxes, object detections, any
localized per-frame spatial annotation.

---

## 7. Parquet Files

### Encoding

Each Parquet file in a `.mediapkg` archive MUST conform to the
[Apache Parquet format specification](https://parquet.apache.org/docs/file-format/).

Column names MUST match the `columns` array declared for the track in the
manifest exactly, in the declared order.

### Column types

There are two kinds of columns:

**Fixed columns** have the same name in every track that uses them:
`start_seconds`, `end_seconds`, `annotations`, and (for `RegionSeries`)
`cluster_id` and `label`. Their Parquet type is always the same.

**Dimension columns** have variable names — whatever was declared in the track's
Dimension columns of the manifest. Their Parquet type is always `DOUBLE`
regardless of the name.

| Column               | Parquet type                       | Notes                                            |
| -------------------- | ---------------------------------- | ------------------------------------------------ |
| `start_seconds`      | `DOUBLE`                           | Fixed name, always present                       |
| `end_seconds`        | `DOUBLE`                           | Fixed name, AnnotationSeries only                |
| Dimension columns    | `DOUBLE`                           | Variable names, ObservationSeries / RegionSeries |
| `annotations`        | `BYTE_ARRAY` (UTF-8 string)        | Fixed name, AnnotationSeries only                |
| `annotations` (list) | `LIST<BYTE_ARRAY>` (UTF-8 strings) | Fixed name, AnnotationListSeries only            |
| `cluster_id`         | `INT64`                            | Fixed name, RegionSeries only                    |
| `label`              | `BYTE_ARRAY` (UTF-8 string)        | Fixed name, RegionSeries only; nullable          |

#### Example — ObservationSeries (emotions track)

The dimension columns are `angry`, `fear`, `happy`, `sad`, `neutral` — the names
declared as Dimension columns. All are `DOUBLE`.

```
emotions.parquet
┌───────────────┬─────────┬─────────┬─────────┬─────────┬─────────┐
│ start_seconds │  angry  │  fear   │  happy  │   sad   │ neutral │
│    DOUBLE     │ DOUBLE  │ DOUBLE  │ DOUBLE  │ DOUBLE  │ DOUBLE  │
├───────────────┼─────────┼─────────┼─────────┼─────────┼─────────┤
│     0.000     │  0.021  │  0.014  │  0.743  │  0.011  │  0.211  │
│     0.500     │  0.034  │  0.009  │  0.698  │  0.028  │  0.231  │
│     1.000     │  0.018  │  0.022  │  0.712  │  0.015  │  0.233  │
└───────────────┴─────────┴─────────┴─────────┴─────────┴─────────┘
```

A different tool producing explosion scores would have different dimension
column names but the same structure:

```
explosion.parquet
┌───────────────┬───────────┐
│ start_seconds │ explosion │
│    DOUBLE     │  DOUBLE   │
├───────────────┼───────────┤
│     0.000     │   0.003   │
│     0.100     │   0.011   │
│     0.200     │   0.842   │
└───────────────┴───────────┘
```

#### Example — AnnotationSeries (transcript track)

No dimension columns. Fixed columns `start_seconds`, `end_seconds`,
`annotations` only.

```
transcript.parquet
┌───────────────┬─────────────┬──────────────────────────────────┐
│ start_seconds │ end_seconds │           annotations            │
│    DOUBLE     │   DOUBLE    │           BYTE_ARRAY             │
├───────────────┼─────────────┼──────────────────────────────────┤
│     0.000     │    12.300   │ "Welcome to the conference."     │
│    12.500     │    29.800   │ "Today we discuss annotation."   │
│    30.100     │    45.000   │ "Thank you for joining us."      │
└───────────────┴─────────────┴──────────────────────────────────┘
```

#### Example — AnnotationListSeries (scene_tags track)

Similar to the AnnotationSeries, just that the annotations are lists of variable
length such as tags.

```
scene_tags.parquet
┌───────────────┬─────────────┬───────────────────────────┐
│ start_seconds │ end_seconds │       annotations         │
│    DOUBLE     │   DOUBLE    │     LIST<STRING>          │
├───────────────┼─────────────┼───────────────────────────┤
│     0.000     │    45.200   │ ["outdoor", "natural"]    │
│    45.200     │    78.500   │ ["indoor"]                │
│    78.500     │   120.000   │ ["outdoor", "man-made"]   │
└───────────────┴─────────────┴───────────────────────────┘

```

#### Example — RegionSeries (face_regions track)

Long format: one row per detection, so several rows share a `start_seconds`.
Dimension columns `x`, `y`, `w`, `h`, `det_score` plus the fixed `cluster_id`
and `label`. `label` is nullable (cluster known, name not yet assigned).

```
face_regions.parquet
┌───────────────┬────────┬────────┬────────┬────────┬───────────┬────────────┬────────┐
│ start_seconds │   x    │   y    │   w    │   h    │ det_score │ cluster_id │ label  │
│    DOUBLE     │ DOUBLE │ DOUBLE │ DOUBLE │ DOUBLE │  DOUBLE   │   INT64    │ STRING │
├───────────────┼────────┼────────┼────────┼────────┼───────────┼────────────┼────────┤
│    65.500     │ 0.4557 │ 0.1019 │ 0.1966 │ 0.4037 │  0.8237   │     7      │ Joanne │
│    66.000     │ 0.5141 │ 0.2361 │ 0.2073 │ 0.4486 │  0.7944   │     7      │ Joanne │
│    66.000     │ 0.1204 │ 0.3017 │ 0.1500 │ 0.4727 │  0.8125   │    19      │  null  │
└───────────────┴────────┴────────┴────────┴────────┴───────────┴────────────┴────────┘
```

### Compression

Parquet files SHOULD use Snappy or ZSTD compression for row groups. The ZIP
archive provides additional compression on top.

### Row ordering

Rows in an `ObservationSeries` file MUST be ordered by `start_seconds`
ascending.

Rows in an `AnnotationSeries` file SHOULD be ordered by `start_seconds`
ascending.

Rows in a `RegionSeries` file MUST be ordered by `start_seconds` non-strictly
ascending — equal values are expected, since the long format puts multiple
detections at the same time on consecutive rows.

---

## 8. Ontology and Semantic Layer

### MAVA Ontology

Domain terms are defined in the MAVA ontology, namespace
`https://w3id.org/mava/ontology#`, in `spec/mava.ttl`. It defines the classes
(`MediaPackage`, `Video`, the four series types, their row classes, `Dimension`,
`ToolDataModel`), the time / value / region properties used as column
`property` values (`atTime`, `startTime`, `endTime`, `numericValue`,
`stringValue`, `listValue`, `x`, `y`, `width`, `height`, `detectionScore`,
`clusterId`, `identityLabel`), the relationship properties (`hasParent`,
`derivedFrom`, `derivationMethod`), and the manifest terms of §5
(`formatVersion`, `frameRate`, `durationSeconds`, `dataFile`, `hasColumn`,
`columnProperty`). All floating-point ranges are `xsd:double`.

### JSON-LD context

`spec/mava.context.jsonld` is the one canonical context. Every manifest inlines
it verbatim (§5); implementations ship it as package data. Turning a manifest
into RDF is standard JSON-LD-to-RDF; no custom mapping is involved.

### Reused vocabularies

| Prefix     | Namespace                                                | Used for                          |
| ---------- | -------------------------------------------------------- | --------------------------------- |
| `mava:`    | `https://w3id.org/mava/ontology#`                        | domain terms                      |
| `dcterms:` | `http://purl.org/dc/terms/`                              | created, description, title, identifier |
| `ebucore:` | `http://www.ebu.ch/metadata/ontologies/ebucore/ebucore#` | hasLocator, frameWidth, frameHeight |
| `csvw:`    | `http://www.w3.org/ns/csvw#`                             | column name, datatype             |
| `xsd:`     | `http://www.w3.org/2001/XMLSchema#`                      | datatypes                         |

---

## 9. Validation

A package is valid when all of the following hold. `mediapkg-validate`
(`validate_mediapkg`) checks them in this order and stops early when a step
makes the later ones meaningless.

1. **Archive.** The file is a ZIP archive with `manifest.jsonld` at its root.
   (A `manifest.json` alone is a format 0.2 package, which 0.3 readers do not
   support.)
2. **JSON and context.** The manifest is JSON without `NaN`/`Infinity`, and its
   `@context` is the canonical context, verbatim, with no nested contexts.
3. **Shape.** The JSON has the nested shape of §5 (`videos[] → series[] →
   columns[]`, with string `id`, `name`, `file`).
4. **SHACL.** The manifest graph conforms to `spec/mava.shacl.ttl`. The shapes
   are the normative rulebook for the manifest: required and single-valued
   properties, datatypes, id forms, the first column being `start_seconds`, the
   fixed columns of each series type (§6), unique column names, unique files,
   references to series of the same video, `method` with `derivedFrom`, an
   acyclic parent graph, and tool entries. Results with severity `sh:Warning`
   are warnings; `sh:Info` results are warnings in strict mode only.
5. **Parquet.** For every series: its `file` exists in the archive; the Parquet
   columns match the declared column names (extra columns are a warning);
   `start_seconds` is non-null, non-negative and ascending; for interval series
   `end_seconds > start_seconds`; `annotations` of an `AnnotationListSeries`
   are lists of strings; Dimension columns are numeric (nulls are a warning);
   RegionSeries geometry and `det_score` lie in `[0,1]`; and times that run past
   the video's `durationSeconds` are a warning.

Validation MUST NOT access the network.

---

## 10. Corpus Packages

A single `.mediapkg` MAY contain several videos; this is how a corpus is
distributed. Series definitions are per video: two videos MAY each have a
series with the same name, and these are different nodes with different ids.

**Combining** packages means writing a new package: it gets a new package id, so
every video and series id is rewritten under it, and the `videos` lists are
merged. Video ids MUST stay unique; Parquet files are copied unchanged.

**Splitting** a corpus likewise writes one new package per video, with a new
package id.

---

## 11. Design Decisions

### Why ZIP and not a single Parquet file?

A single Parquet file cannot contain a corpus-level manifest or multiple videos
with heterogeneous track schemas. ZIP is universally supported, allows
incremental reading, and adds compression on top of Parquet's own.

### Why Parquet and not Arrow IPC?

Parquet compresses better and has broader ecosystem support, which matters for
an interchange format.

### Why not RDF/Turtle for the data?

Serialising a single video's rows as RDF took about ten minutes; Parquet takes
under a second. Only the small manifest is RDF; rows stay in Parquet.

### Why is the manifest itself RDF (JSON-LD)?

So that the manifest has one meaning, checkable with standard tools: SHACL is
the rulebook, and RDF export is plain JSON-LD parsing instead of a hand-written
mapping. A fixed compacted, nested shape keeps it readable as plain JSON.

### Why an inline context?

A manifest must be readable offline and must not change meaning when a remote
document changes. Inlining one canonical file makes every package
self-contained; validators compare it verbatim.

### Why absolute ids without `@base`?

A relative id resolved against an unknown base gives a different graph in every
tool. A `urn:uuid:` package id is globally unique without owning a domain;
`base_uri` allows http(s) ids when one is owned.

### Why `end_seconds` instead of a duration column?

Overlap queries need `start_seconds <= X AND end_seconds >= X`; duration is
derivable as `end - start`.

### Why no timecode columns?

Timecodes are derivable from seconds and add no information.

### Why are dimension names not ontology properties?

A `Dimension` column carries any measured quantity, so new model outputs need no
ontology change, only a new column in the manifest.

### How to keep a tool's round trip lossless?

When several internal data models of one tool map to the same series type, the
optional `tools` list keeps the distinction: on export a tool adds an entry
under its own name; on import it reads its own entry. Tools MUST ignore other
tools' entries and keep them unchanged when rewriting a package.

---

_MediaPkg v0.3 Draft (spike) — ETH Zurich / Swiss Data Science Center_
