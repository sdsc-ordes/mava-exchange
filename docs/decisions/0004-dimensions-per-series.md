# 4. Measured quantities are declared per series

**Status:** accepted (format 0.1)

## Context

Analysis tools produce new kinds of scores all the time (emotions, colors,
volume, presence of a person). If the ontology had a property per score (for
example `mava:angryScore`), it would have to change for every new model.

## Decision

The ontology has one generic `mava:Dimension`. Each series declares its own
dimensions: one value column each, with a description and a value range.

## Consequences

- New models need no ontology change: the package declares what it measures.
- The meaning of a dimension is given by its description and range, not by a
  shared term. Tools that want to compare scores across packages agree on names
  outside the format.
