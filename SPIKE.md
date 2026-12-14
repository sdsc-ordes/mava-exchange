# Spike: nested JSON-LD manifest (design A)

> **AI-generated spike.** Code, tests, spec text and this file were written by
> Claude Code agents. Nothing here has been reviewed. This branch will not be
> merged. Anything we adopt will be re-implemented as Human Code, as required by
> [AI_POLICY.md](AI_POLICY.md).

## Question

How should the `.mediapkg` manifest work as real RDF? This branch is one of two
answers. The other one is `spike/manifest-rocrate` (design B). We will compare
both before deciding the manifest design for format 0.3.

## What this spike does

- Replaces `manifest.json` with `manifest.jsonld`. The new manifest is a nested,
  compacted JSON-LD document: package → videos → series → columns.
- Every manifest carries the same inline `@context`, copied from
  `spec/mava.context.jsonld`. The library never fetches anything from the
  network.
- Ids are absolute: package `urn:uuid:…`, video `…#<video>`, series
  `…#<video>/<series>`.
- SHACL shapes (`spec/mava.shacl.ttl`) replace the Python manifest checks and
  run with pyshacl. The Parquet row checks stay in Python.
- RDF export parses the manifest with a standard JSON-LD parser. The
  hand-written mapping in `rdf.py` is gone.
- `spec/SPEC.md` is rewritten only as far as needed to match.

## Scope

Both spikes have the same scope, so they can be compared.

- **In scope:**
  - writer and reader, keeping the public API, plus the new ids;
  - validator and RDF export;
  - adapted tests;
  - the rebuilt example corpus;
  - a minimal `SPEC.md`;
  - ontology and shapes, only as far as needed;
  - a tiny plain-JS consumer script;
  - a load-time adapter so the viewer (`docs/_static/viewer-app/`) can open the
    new format as well as 0.2 packages.
- **Out of scope:** other docs, reading 0.2 packages in the library, CHANGELOG,
  polish.
- Human-core files (`spec/`, `tracks.py`) were changed freely, because this is a
  spike.

## Try it

```bash
just test
just example && uv run mediapkg-validate examples/output/corpus.mediapkg
uv run mediapkg-inspect examples/output/corpus.mediapkg --format turtle
node tmp_spike/consumer.js tmp_spike/manifest.jsonld
```

## Findings

- 214 tests pass with 93.9% coverage. The example corpus validates, and builds
  are byte-reproducible.
- `src/` changes by +486 / −771 lines: `rdf.py` 201 → 51, `validate.py` 633
  → 499. `SPEC.md` goes from 811 to 698 lines.
- New runtime dependency: pyshacl (about 12 MB). Validating the corpus takes
  about 0.9 s, roughly 60× slower than before.
- Viewer: a 73-line `adapter.js` turns `manifest.jsonld` into the shape the
  viewer already uses. Only the loading call in `viewer.js` changed (+2/−6). In
  a Node check, the A manifest and the 0.2 manifest give identical track
  definitions. Not tested in a browser (`just viewer`).
- Gaps:
  - SHACL only sees the RDF graph. A key the context doesn't know (a typo, for
    example) disappears silently, and duplicate ids merge into one node.
  - A string such as `"2.0"` passes as a double.
  - A small Python check of the JSON shape is kept for these cases.
- Roundtrip: exporting to RDF loses nothing (547 triples). Rebuilding
  `manifest.jsonld` from RDF with a generic JSON-LD tool keeps the graph, but
  not the order of videos and series (they are `@set`; only columns are `@list`)
  and not the typed video fields (`fps`, `frameWidth`, ... come back as compact
  IRIs). The reader then crashes while the validator says VALID. Design B has
  the same problem and fixes it with `position` and a layout check.

## Comparison

The comparison of both designs and the recommendation are in the conclusion of
`SPIKE.md` on the `spike/manifest-rocrate` branch.
