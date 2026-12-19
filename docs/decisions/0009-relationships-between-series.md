# 9. Relationships between series

**Status:** accepted (2026-12-17)

## Context

Series relate to each other in two different ways, which must not be mixed up:
**where a series lives** in a tree (a shot-size score under the shots it scores)
and **what it was computed from** (a dominant shot size from three scores, by
`argmax`). A series may have both, to different series.

## Decision

- **`hasParent`:** at most one parent, a series of the same video. Parents never
  lead back to the series (no cycle).
- **`derivedFrom` + `derivationMethod`:** one or more source series of the same
  video, and how they were used. A series with sources has exactly one method. A
  method alone is accepted. Sources never lead back to the series.
- Both are properties of the series itself (MAVA ontology terms), not an
  RO-Crate `CreateAction`.
- A parent or source must be in the package, in the same video. The writer
  refuses it otherwise, and the validator reports an error. An export of only
  some series must include their parents and sources.

## Alternatives considered

- **RO-Crate `CreateAction`** (provenance as an action with instrument, object
  and result): the RO-Crate way, but heavier. It can be added once tools and
  agents are described as entities.

## Consequences

- Viewers can show the tree. Tools can trace provenance.
