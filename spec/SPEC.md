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
MUST/SHOULD below lives in `spec/profiles/mava/0.3/` (SHACL + one Python check,
run by roc-validator); Parquet row rules (§6) are checked by
`mediapkg-validate`.

- Media type: `application/vnd.mava.mediapkg+zip` (provisional); extension
  `.mediapkg`.
- `@context` MUST be `["https://w3id.org/ro/crate/1.2/context", {MAVA terms}]`
  where the MAVA terms are those defined by the reference writer.

## 2. Root data entity

- MUST have `conformsTo` → `https://w3id.org/mava/profile/0.3`.
- MUST have `identifier` → a `PropertyValue` whose `value` is `urn:uuid:<uuid>`;
  the UUID identifies the package across copies.
- MUST be `about` one or more `VideoObject` entities (and nothing else).
- SHOULD `mentions` every `CreateAction` of §5.

## 3. Videos

One `VideoObject` contextual entity per video, `@id` `#<video_id>`.

- MUST have exactly one `contentUrl` (the video; the video file itself is not in
  the package).
- MAY have `name`, `width`, `height`, `duration` (ISO 8601) and `mava:frameRate`
  (`xsd:double`, at most one).

## 4. Series

Each series is one Parquet file, described by a `File` data entity that is also
typed with exactly one of `mava:AnnotationSeries`, `mava:AnnotationListSeries`,
`mava:ObservationSeries`, `mava:RegionSeries`.

- MUST have exactly one `name` (the track name), unique per video.
- MUST be `about` exactly one `VideoObject`.
- MUST have `encodingFormat` `application/vnd.apache.parquet`.
- MUST list its columns in `variableMeasured` (§4.1).
- MAY have `mava:samplingInterval` (`xsd:double`, seconds); Observation- and
  RegionSeries SHOULD.
- MAY have one `mava:hasParent` → another series File about the same video; the
  parent chain MUST NOT contain a cycle.

### 4.1 Columns

Each column is a `PropertyValue` (`@id` `#<video>/<series>/<column>`) with:
exactly one `name` (the Parquet column name), exactly one integer `position`
(0-based column order), a `propertyID` IRI (the row-level `mava:` property the
column carries) and exactly one `csvw:datatype` IRI. Column names MUST be unique
within a series. The column at position 0 MUST be `start_seconds`.

| Series type          | Required columns                                      |
| -------------------- | ----------------------------------------------------- |
| AnnotationSeries     | `start_seconds`, `end_seconds`, `annotations`         |
| AnnotationListSeries | `start_seconds`, `end_seconds`, `annotations`         |
| ObservationSeries    | `start_seconds`, ≥ 1 Dimension                        |
| RegionSeries         | `start_seconds`, ≥ 1 Dimension, `cluster_id`, `label` |

A **Dimension** column is additionally typed `mava:Dimension`; it SHOULD have a
`description` and MAY have `minValue` / `maxValue` (`xsd:double`).

## 5. Provenance and tools

A series produced by a tool or derived from other series is the `result` of a
`CreateAction`.

- `object` MUST reference the source series Files (derived) or the `VideoObject`
  (produced directly from the video).
- If `object` references series Files, the action MUST have
  `mava:derivationMethod` (e.g. `argmax`, `cluster_to_scalar`).
- `instrument` MAY reference one `SoftwareApplication` (RO-Crate requires its
  `name`, `url`, `version`).
- `mava:toolDataModelMetadata` MAY carry the tool's internal data model; it MUST
  be a string holding a JSON object.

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
