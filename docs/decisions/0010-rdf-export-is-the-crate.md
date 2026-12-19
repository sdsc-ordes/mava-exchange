# 10. The RDF export is the crate's graph

**Status:** accepted (2026-12-18). Replaces the export to the earlier RDF
vocabulary (`mava:MediaPackage`, `hasVideo`, `hasAnalysis`, …) and its SHACL
shapes (`spec/mava.shacl.ttl`).

## Context

Since the metadata is an RO-Crate ([decision 6](0006-ro-crate-profile)), it is
already JSON-LD, so it already is RDF. The earlier export built a second,
different RDF graph from the same information, with its own SHACL shapes to
maintain. Nobody used it directly.

## Decision

The RDF export is the graph of `ro-crate-metadata.json`:

- **Turtle:** that graph, every IRI written in full. The crate's ids are
  relative (`./`, `#video`, `video/series.parquet`), so they are resolved
  against a placeholder base, `https://example.org/package/`.
- **JSON-LD:** the crate file itself.

## Consequences

- One description of the metadata, one set of rules (the profile).
- Open: a real, resolvable base IRI per package, for example
  `https://w3id.org/mava/package/<uuid>/`, needs a w3id rule first.
