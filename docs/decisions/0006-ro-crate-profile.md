# 6. Package metadata is an RO-Crate with a MAVA profile

**Status:** accepted (2026-12-14). Format 0.3 since 2026-12-18. Replaces the
`manifest.json` of formats 0.1 and 0.2.

## Context

Up to format 0.2 a package described itself in `manifest.json`, a JSON format of
its own, checked by Python code in the validator. Nobody else could read or
check it without this library, and it duplicated what research-data standards
already offer (license, dates, files, descriptions).

## Decision

The metadata is `ro-crate-metadata.json`, following
[RO-Crate 1.3](https://w3id.org/ro/crate/1.3) and a **MAVA profile** on top of
it (`https://w3id.org/mava/profile/0.3`):

- The package is the root data entity, with license, date and identifier.
- Each video is a `VideoObject`. Each series is a `File` (its Parquet file) that
  is also typed with its MAVA series class.
- What the profile requires is written as SHACL rules
  (`src/mava_exchange/profile/shapes.ttl`), one named rule per check. A MUST
  rule gives an error, a SHOULD rule a warning (shown with `--strict`).

## Alternatives considered

- **Keep and extend `manifest.json`:** less work, but stays a format only this
  library understands.

## Consequences

- Generic RO-Crate tools can open and validate a package. The metadata is linked
  data based on schema.org.
- The format version is the profile version (0.3).
- A package with only `manifest.json` (written by 0.3.0 or earlier) is not a
  valid 0.3 package. The reader and the viewer can still open it.
- The crate's JSON-LD context is bundled with the library, so nothing is
  downloaded when a package is read or validated.
