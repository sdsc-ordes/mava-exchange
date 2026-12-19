# Related formats

This page compares MediaPkg with formats and standards that often come up next
to it.

## RO-Crate

[RO-Crate](https://www.researchobject.org/ro-crate/) is a community standard for
packaging research data with its metadata, as JSON-LD based on schema.org. A
`.mediapkg` **is** an RO-Crate: its `ro-crate-metadata.json` follows RO-Crate
1.2 and a MAVA profile on top of it (see the
[decision](decisions/0006-ro-crate-profile)). Generic RO-Crate tools can open
and validate a package. The MAVA profile adds what is specific to video
annotations: series types, columns, dimensions and relationships between series.

## GeoParquet

MediaPkg is inspired by [GeoParquet](https://geoparquet.org/), which adds
metadata to Parquet files to describe their geometry columns.

| Concept           | GeoParquet                               | MediaPkg                                       |
| ----------------- | ---------------------------------------- | ---------------------------------------------- |
| Container         | `.parquet` file                          | `.mediapkg` ZIP archive                        |
| Metadata location | Embedded in Parquet `key_value_metadata` | `ro-crate-metadata.json` in the ZIP            |
| Semantic layer    | None (operational only)                  | JSON-LD (RO-Crate) linked to the MAVA ontology |
| Coordinate system | WGS84 (spatial)                          | Seconds from the video start (temporal)        |
| Multi-file corpus | Not addressed                            | Several videos in one archive                  |

## ELAN / EAF

[ELAN](https://archive.mpi.nl/tla/elan) is the main annotation tool in
linguistics and multimodal research. It stores annotations in EAF, an XML file
organized in **tiers**: named layers of time-aligned annotations, which can be
nested and linked to linguistic types.

EAF is the export format of several tools in the MAVA context, including
TIB-AV-A. MediaPkg does not replace it, but serves a different purpose:

| Concept             | EAF                                        | MediaPkg                                  |
| ------------------- | ------------------------------------------ | ----------------------------------------- |
| Primary use         | Human annotation and transcription         | Machine-generated analysis output         |
| Data model          | Tiers with typed, hierarchical annotations | Observation, annotation and region series |
| Numeric time-series | Not supported                              | First-class (ObservationSeries)           |
| File format         | XML                                        | Parquet inside ZIP                        |
| Corpus packaging    | One file per recording                     | Several videos in one archive             |
| Performance         | Slow to parse at scale                     | Columnar, fast reads                      |

Time-aligned EAF tiers fit MediaPkg as they are: each tier can be stored as an
`AnnotationSeries` (or `AnnotationListSeries` for several labels per interval),
and a child tier can point to its parent tier with `hasParent`. Human
annotations and AI-generated observations can then be analyzed together. What is
missing is an importer from `.eaf` files. Some EAF features have no counterpart:
annotations that take their time from a parent annotation, links between single
annotations, and linguistic types or controlled vocabularies.

## CLARIN / CMDI

[CLARIN](https://www.clarin.eu) is the European research infrastructure for
language resources. Its metadata standard,
[CMDI](https://www.clarin.eu/content/cmdi-component-metadata-infrastructure)
(ISO 24622), is a component-based XML framework.

CMDI describes **resources** — corpora, recordings, tools: who made them, which
language, where to find them — not the annotation data inside them. The two are
complementary:

| Concept     | CMDI                                 | MediaPkg                      |
| ----------- | ------------------------------------ | ----------------------------- |
| Describes   | The resource (corpus-level metadata) | The annotation data           |
| Format      | XML                                  | JSON-LD + Parquet             |
| Audience    | Archive infrastructure, discovery    | Analysis tools, data exchange |
| Granularity | Corpus and recording level           | Series and row level          |

For CLARIN-compliant archiving, a CMDI record would describe a `.mediapkg`
corpus as a resource.

## Frictionless Data and Croissant

[Frictionless Data](https://frictionlessdata.io/) describes, validates and
packages tabular data with a generic `datapackage.json` (table schemas with
column types and constraints). [Croissant](https://mlcommons.org/croissant/)
does something similar for machine-learning datasets, in schema.org JSON-LD.

Both are **domain-agnostic**: their value is generic packaging and validation,
which users adapt to their domain by writing schemas. MediaPkg is
**domain-specific**: the MAVA ontology defines what video annotations mean, and
the format is built around it. Like them, it describes columns in its metadata
(see the [decision on columns](decisions/0007-columns-as-property-values)).

| Concept           | Frictionless / Croissant                 | MediaPkg                                      |
| ----------------- | ---------------------------------------- | --------------------------------------------- |
| Domain            | Generic tabular / ML data                | Video annotations (time series and intervals) |
| Semantic layer    | Column types and descriptions            | MAVA ontology terms for series and columns    |
| Multi-file corpus | Collection of tables                     | Structured: videos → series                   |
| Use case          | Data validation, publishing, ML training | Tool interoperability with precise meaning    |

## W3C Web Annotation

The W3C Web Annotation model is general-purpose but verbose, and has no
first-class support for dense numeric time series (for example scores sampled
every 0.5 s). MediaPkg reuses the MAVA ontology's annotation vocabulary but does
not require Web Annotation compliance.

## WebVTT

WebVTT suits subtitles, but it is plain text with no structured or numeric
properties. It cannot hold multi-dimensional scores or structured interval
annotations.
