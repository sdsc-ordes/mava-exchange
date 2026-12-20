# 8. Order is given by position

**Status:** accepted (2026-12-15)

## Context

The order of videos, series and columns matters to tools. JSON arrays have an
order, but RDF — and so the meaning of the JSON-LD — does not keep it.

## Decision

Videos, series and columns MUST carry a `position`: an integer, 0 or more.

- **Videos:** unique in the package, gaps allowed.
- **Series:** unique within their video, gaps allowed.
- **Columns:** unique within their series, `start_seconds` at position 0.

## Consequences

- Readers sort by `position`, not by the order in the JSON.
