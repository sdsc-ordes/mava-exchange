# MAVA Media Package Profile 0.3

Profile URI: `https://w3id.org/mava/profile/0.3` · Ontology:
`https://w3id.org/mava/ontology#` (prefix `mava:`) · Status: draft (spike).

The key words MUST, SHOULD and MAY are to be interpreted as in RFC 2119.

## 1. Conformance

A `.mediapkg` is a ZIP file holding an **attached
[RO-Crate 1.2](https://w3id.org/ro/crate/1.2)** at the archive root that
conforms to this profile. Everything RO-Crate 1.2 specifies (metadata
descriptor, flattened compacted JSON-LD, root data entity, data entities,
contextual entities, licensing, ...) applies unchanged and is not repeated here.
This document lists only the MAVA additions. The machine-checkable form of each
MUST/SHOULD below lives in `spec/profiles/mava/0.3/` (SHACL shapes plus one
Python check). `mediapkg-validate` runs the shapes with pyshacl and checks the
files (Parquet rows, §6; included videos, §3.1). The general RO-Crate 1.2 rules
are checked with `mediapkg-validate --rocrate` (roc-validator). The same profile
directory also works with the standalone `rocrate-validator` as an extra
profile.

- Media type: `application/vnd.mava.mediapkg+zip` (provisional); extension
  `.mediapkg`.
- `@context` MUST be `["https://w3id.org/ro/crate/1.2/context", {MAVA terms}]`
  where the MAVA terms are those defined by the reference writer.
- The JSON layout is normative, as in RO-Crate: consumers may read
  `ro-crate-metadata.json` as plain JSON. Every key MUST be a term of this
  context (no compact or full IRIs where a term exists, no keys JSON-LD would
  drop). Where two terms mean the same property, the key used in this document
  MUST be used (e.g. `contentUrl`, not `path`). Values the profile defines MUST
  have the JSON type shown here: references as `{"@id": ...}`, `position` as a
  JSON integer, `frameRate`, `samplingInterval`, `minValue`, `maxValue` as JSON
  numbers.
- **Order is information and is carried only by `position`** (videos §3, series
  §4, columns §4.1): an integer, 0-based, unique and without gaps (0, 1, ...
  n-1). The order of JSON arrays (`about`, `hasPart`, `variableMeasured`,
  `object`) carries no meaning, because the RDF graph does not keep it.

## 2. Root data entity

- MUST have `conformsTo` → `https://w3id.org/mava/profile/0.3`.
- MUST have `identifier` → a `PropertyValue` whose `value` is `urn:uuid:<uuid>`;
  the UUID identifies the package across copies.
- MUST be `about` one or more `VideoObject` entities (and nothing else).
- MUST have a `license` (RO-Crate 1.2 requires it; repeated here so the MAVA
  check catches it). It references either a license URL (e.g. Creative Commons)
  or a local `CreativeWork` whose `description` states the terms of use, e.g.
  `"Internal research use, departments X and Y, no redistribution"`. The license
  applies to everything in the package unless a file has its own.
- SHOULD `mentions` every `CreateAction` of §5.

## 3. Videos

One `VideoObject` contextual entity per video, `@id` `#<video_id>`.

- MUST have exactly one `position`: the order of the video in the package.
- MUST have exactly one `contentUrl`: where the video is (URL, file name or
  internal id).
- MAY have `name`, `width`, `height`, `duration` (ISO 8601) and `mava:frameRate`
  (`xsd:double`, at most one).
- MAY have one `encoding` → the video file inside the package (§3.1).

### 3.1 Video file inside the package (optional)

By default the video file is not in the package. A producer MAY include it as a
`File` data entity that encodes the `VideoObject`:

- `@id` `<video_id>/<file name>`; listed in the root's `hasPart`.
- MUST have exactly one `sha256` (64 lowercase hex characters) over the exact
  bytes of the file; SHOULD have `contentSize` and `encodingFormat` (e.g.
  `video/mp4`).
- MAY have its own `license` (URL or local `CreativeWork`), e.g. for a
  copyrighted broadcast: then that license applies to the video file instead of
  the package license.
- The file SHOULD be stored uncompressed in the ZIP; files over 4 GB need ZIP64.

The `VideoObject` (`#<video_id>`) stays the work the annotations are about; the
`File` is one encoding of it.

## 4. Series

Each series is one Parquet file, described by a `File` data entity that is also
typed with exactly one of `mava:AnnotationSeries`, `mava:AnnotationListSeries`,
`mava:ObservationSeries`, `mava:RegionSeries`.

- MUST have exactly one `name` (the track name), unique per video.
- MUST have exactly one `position`: the order of the series within its video.
- MUST be `about` exactly one `VideoObject`.
- MUST have `encodingFormat` `application/vnd.apache.parquet`.
- MUST list its columns in `variableMeasured` (§4.1).
- MAY have `mava:samplingInterval` (`xsd:double`, seconds); Observation- and
  RegionSeries SHOULD.
- MAY have one `mava:hasParent` → another series File about the same video; the
  parent chain MUST NOT contain a cycle.
- MAY have one `mava:toolDataModelMetadata` (JSON key `toolDataModel`): a string
  holding a JSON object that maps a tool name to that tool's settings, e.g.
  `{"tibava": {"model": "SCALAR"}}`.

### 4.1 Columns

Each column is a `PropertyValue` (`@id` `#<video>/<series>/<column>`) with:
exactly one `name` (the Parquet column name), exactly one integer `position`
(the column order, unique and without gaps), a `propertyID` IRI (the row-level
`mava:` property the column carries) and exactly one `csvw:datatype` IRI. Column
names MUST be unique within a series. The column at position 0 MUST be
`start_seconds`.

| Series type          | Required columns                                      |
| -------------------- | ----------------------------------------------------- |
| AnnotationSeries     | `start_seconds`, `end_seconds`, `annotations`         |
| AnnotationListSeries | `start_seconds`, `end_seconds`, `annotations`         |
| ObservationSeries    | `start_seconds`, ≥ 1 Dimension                        |
| RegionSeries         | `start_seconds`, ≥ 1 Dimension, `cluster_id`, `label` |

A **Dimension** column is additionally typed `mava:Dimension`; it SHOULD have a
`description` and MAY have `minValue` / `maxValue` (`xsd:double`).

## 5. Provenance

A series derived from other series is the `result` of a `CreateAction`.

- `object` MUST reference the source series Files. The sources are a set;
  consumers list them in series (`position`) order.
- The action MUST have `mava:derivationMethod` (e.g. `argmax`,
  `cluster_to_scalar`).

Tools are not described as entities in this version: the tool name and its
settings stay in the series' `toolDataModel` (§4), as in 0.2. Describing tools
as RO-Crate `SoftwareApplication` entities (which RO-Crate requires to have a
`name`, `url` and `version`) is left for a later version.

## 6. Parquet data

Each series file MUST be Apache Parquet whose columns are exactly the declared
`variableMeasured` names.

- `start_seconds` (DOUBLE) MUST be non-null, ≥ 0 and non-decreasing.
- `end_seconds` (DOUBLE) MUST be non-null and > `start_seconds`.
- `annotations`: UTF-8 string (AnnotationSeries) or list of strings
  (AnnotationListSeries).
- Dimension columns MUST be numeric and within `minValue`/`maxValue` when
  declared; RegionSeries `x`, `y`, `w`, `h`, `det_score` MUST be in [0, 1].
  `cluster_id` is INT64, `label` a nullable string.
- Times SHOULD NOT exceed the video's `duration`.

## 7. RDF

The RDF view of a package is the standard JSON-LD interpretation of
`ro-crate-metadata.json`. Entity `@id`s are relative; consumers SHOULD resolve
them against `https://w3id.org/mava/package/<uuid>/` (the reference library's
default) so that IRIs are stable and unique per package.
