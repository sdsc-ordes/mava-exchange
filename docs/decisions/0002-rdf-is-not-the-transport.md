# 2. RDF is derived, not the transport format

**Status:** accepted (format 0.1)

## Context

Video analysis tools produce dense data: scores sampled several times per
second, over videos that can last hours. As RDF, every value becomes several
triples, so the files get large and slow to write and read. Parquet stores the
same rows in compressed columns and is fast to write and read.

## Decision

Annotation rows are stored in Parquet, never as RDF. Only the package metadata
is RDF (JSON-LD), and it links series and columns to the MAVA ontology, so a
tool can still turn the data into RDF if it needs to.

## Consequences

- Fast to write and read, even for long videos.
- The ontology describes the rows (for example `mava:ObservationPoint`), but
  they are not converted to RDF by this library.
- The RDF export covers the metadata only (see
  [decision 10](0010-rdf-export-is-the-crate)).
