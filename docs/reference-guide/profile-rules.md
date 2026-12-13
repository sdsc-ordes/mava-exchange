# Profile Rules

The MAVA profile adds these rules on top of
[RO-Crate 1.2](https://w3id.org/ro/crate/1.2). They are SHACL shapes in
[`spec/profiles/mava/0.3/`](https://github.com/sdsc-ordes/mava-exchange/tree/main/spec/profiles/mava/0.3):
`must/` holds the MUST rules, `should/` the SHOULD rules. `mediapkg-validate`
runs them with pyshacl; MUST rules give errors, SHOULD rules give warnings with
`--strict`. The text in the "Rule" column is close to the message the validator
prints.

This page is written by hand from the shapes. If the two disagree, the shapes
win.

## Package (root data entity)

| Rule                                                                  | Level |
| --------------------------------------------------------------------- | ----- |
| `conformsTo` is `https://w3id.org/mava/profile/0.3`                   | MUST  |
| `identifier` is a `PropertyValue` whose `value` is `urn:uuid:<uuid>`  | MUST  |
| `about` at least one `VideoObject`, and only `VideoObject`s           | MUST  |
| has a `license` (a license URL or a `CreativeWork` with terms of use) | MUST  |

The license rule repeats an RO-Crate 1.2 rule, so the default check (without
`--rocrate`) catches a package without terms of use.

## Video (`VideoObject`)

| Rule                                                              | Level |
| ----------------------------------------------------------------- | ----- |
| exactly one `contentUrl`                                          | MUST  |
| at most one `encoding`, and it is a valid video file (next table) | MUST  |
| at most one `frameRate`, an `xsd:double`                          | MUST  |

## Video file inside the package (`encoding` of a video)

| Rule                                                | Level |
| --------------------------------------------------- | ----- |
| typed `File`                                        | MUST  |
| exactly one `sha256` of 64 lowercase hex characters | MUST  |

The validator also checks in Python that the file is in the archive and that its
`sha256` matches.

## Series (`AnnotationSeries`, `AnnotationListSeries`, `ObservationSeries`, `RegionSeries`)

| Rule                                                                | Applies to                 | Level  |
| ------------------------------------------------------------------- | -------------------------- | ------ |
| also typed `File`                                                   | all series                 | MUST   |
| exactly one `name` (the track name)                                 | all series                 | MUST   |
| `about` exactly one `VideoObject`                                   | all series                 | MUST   |
| `encodingFormat` is `application/vnd.apache.parquet`                | all series                 | MUST   |
| lists its columns in `variableMeasured` (at least one, see Columns) | all series                 | MUST   |
| has `start_seconds` as the column at position 0                     | all series                 | MUST   |
| at most one `samplingInterval`, an `xsd:double`                     | all series                 | MUST   |
| at most one `toolDataModel`, a string                               | all series                 | MUST   |
| `toolDataModel` holds a JSON object (checked in Python)             | all series                 | MUST   |
| at most one `hasParent`, pointing to a series File in this package  | all series                 | MUST   |
| `hasParent` points to a series about the same video                 | all series                 | MUST   |
| the `hasParent` chain has no cycle                                  | all series                 | MUST   |
| series names are unique per video                                   | all series                 | MUST   |
| column names are unique within a series                             | all series                 | MUST   |
| declares an `end_seconds` column                                    | Annotation, AnnotationList | MUST   |
| declares an `annotations` column                                    | Annotation, AnnotationList | MUST   |
| declares at least one Dimension column                              | Observation, Region        | MUST   |
| declares a `cluster_id` column                                      | Region                     | MUST   |
| declares a `label` column                                           | Region                     | MUST   |
| declares `samplingInterval`                                         | Observation, Region        | SHOULD |

## Columns (`PropertyValue` in `variableMeasured`)

| Rule                                                                 | Level |
| -------------------------------------------------------------------- | ----- |
| typed `PropertyValue`                                                | MUST  |
| exactly one `name` (the Parquet column name)                         | MUST  |
| exactly one integer `position`                                       | MUST  |
| a `propertyID` IRI (the MAVA row-level property, e.g. `mava:atTime`) | MUST  |
| exactly one `csvw:datatype` IRI                                      | MUST  |

## Dimensions (columns also typed `Dimension`)

| Rule                                    | Level  |
| --------------------------------------- | ------ |
| at most one `minValue`, an `xsd:double` | MUST   |
| at most one `maxValue`, an `xsd:double` | MUST   |
| has a `description`                     | SHOULD |

## Provenance (`CreateAction`)

| Rule                                                        | Level |
| ----------------------------------------------------------- | ----- |
| `result` is a series File                                   | MUST  |
| `object` is one or more source series Files in this package | MUST  |
| a `derivationMethod` when it derives from series Files      | MUST  |

## Not covered by the shapes

- **Parquet rows** (times, intervals, value ranges, list values): checked in
  Python, see [Validation](validate.md#2-files-always).
- **General RO-Crate rules** (metadata descriptor, `name`, `datePublished`, all
  files linked from the root, ...): checked by roc-validator with
  `mediapkg-validate --rocrate`.
