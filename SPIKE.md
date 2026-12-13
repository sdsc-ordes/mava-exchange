# Spike: .mediapkg as an RO-Crate 1.2 profile (design B)

> **AI-generated spike.** Code, tests, spec text and this file were written by
> Claude Code agents. Nothing here has been reviewed. This branch will not be
> merged. Anything we adopt will be re-implemented as Human Code, as required by
> [AI_POLICY.md](AI_POLICY.md).

## Question

How should the `.mediapkg` manifest work as real RDF? This branch is one of two
answers. The other one is `spike/manifest-nested` (design A). We will compare
both before deciding the manifest design for format 0.3.

## What this spike does

- A `.mediapkg` becomes an attached
  [RO-Crate 1.2](https://w3id.org/ro/crate/1.2). Its manifest is
  `ro-crate-metadata.json`, a flat JSON-LD `@graph`, and it conforms to a MAVA
  profile in `spec/profiles/mava/0.3/`.
- Videos are schema.org `VideoObject`s. Each series is its Parquet `File`, and
  columns are `PropertyValue`s ordered by `position`. Provenance and tools are
  recorded as `CreateAction`s.
- Validation uses roc-validator: RO-Crate 1.2 plus the MAVA profile (SHACL and
  one Python check). It runs offline with a bundled RO-Crate context.
- `spec/mava.ttl` keeps only the MAVA-specific terms. `spec/SPEC.md` becomes a
  short profile description; everything RO-Crate already covers is referenced.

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
node tmp_spike/consumer.js <extracted>/ro-crate-metadata.json
```

## Findings

- 158 tests pass with 93.3% coverage. The property tests run 5 examples instead
  of 40, because validation is slow. The example corpus also passes the plain
  `rocrate-validator`.
- `src/` changes by +690 / −1026 lines. `SPEC.md` goes from 811 to 107 lines,
  and `mava.ttl` from 622 to 112.
- New runtime dependency: roc-validator plus 29 packages (about 28 MB).
  Validation takes about 2 s per package.
- Viewer: a 134-line `adapter.js` turns the flat crate into the shape the viewer
  already uses (an `@id` index, `position` order, provenance from
  `CreateAction`s). Only the loading call in `viewer.js` changed (+7/−5). In a
  Node check, the B crate and the 0.2 manifest give identical track definitions.
  Not tested in a browser (`just viewer`).
- Offline validation only works by replacing roc-validator's internal HTTP
  session, so it may break with a new version.
- The writer now needs a license and, for every tool, a url and a version.
- Open: the base IRI `https://w3id.org/mava/package/<uuid>/` is a placeholder
  that needs a w3id decision.
