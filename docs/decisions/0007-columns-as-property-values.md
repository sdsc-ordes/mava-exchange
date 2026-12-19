# 7. Columns are described as PropertyValues

**Status:** accepted (2026-12-16)

## Context

Tools need to know what every Parquet column means, without opening the file:
which column is the time, which is a score and in which range. In the RO-Crate
this has to be said with existing vocabulary where possible.

## Decision

A series lists its columns in `variableMeasured` (schema.org), one
`PropertyValue` per column with:

- `name`: the Parquet column name.
- `position`: its place in the file.
- `propertyID`: the MAVA property the column holds, as a compact IRI, for
  example `mava:startTime`, or `mava:numericValue` for a dimension.
- For a dimension, also the type `Dimension`, a `description` and the range as
  `minValue` / `maxValue` (`[lo,hi]`, `>=lo`, `<=hi`) or, for other text,
  `valueRange`.

No datatype is written: it follows from `propertyID` through the ontology.

## Alternatives considered

- **Croissant record sets and fields:** richer, but heavier than needed.
- **A datatype on every column:** repeats what the ontology already says.

## Consequences

- The columns can be checked against the Parquet file without other metadata.
- Ranges such as `[0, 1]` are read back as `[0,1]`: the text form is normalized.
