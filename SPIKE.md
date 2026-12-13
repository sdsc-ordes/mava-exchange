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
  columns are `PropertyValue`s ordered by `position`. Derivations between series
  are recorded as `CreateAction`s.
- Every package has a license, with no default: a license URL or free-text terms
  of use (for sharing between departments under their own agreement).
- The video file can optionally go inside the package, with sha256 and its own
  license.
- Tool name and settings stay as in 0.2 (`toolDataModel` text on the series).
  Tools as RO-Crate `SoftwareApplication` entities are left for later.
- Validation runs the MAVA profile shapes with pyshacl, plus Python checks for
  the files. The general RO-Crate 1.2 rules run with roc-validator only on
  request (`--rocrate`, optional `rocrate` extra). Everything runs offline.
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
- **Second round** (only on this spike, after the first comparison):
  - license required, terms of use as free text allowed;
  - optional video file inside the package;
  - tools kept as text (no `add_tool`);
  - pyshacl for the MAVA profile, roc-validator optional;
  - all docs pages, plus two new pages (sharing packages; profile rules).
- **Out of scope:** reading 0.2 packages in the library, CHANGELOG, polish,
  modelling tools as entities, track definitions per video.
- Human-core files (`spec/`, `tracks.py`) were changed freely, because this is a
  spike.

## Try it

```bash
just test
just example && uv run mediapkg-validate examples/output/corpus.mediapkg
uv run mediapkg-validate examples/output/corpus.mediapkg --rocrate --strict
uv run mediapkg-inspect examples/output/corpus.mediapkg --format turtle
node tmp_spike/consumer.js <extracted>/ro-crate-metadata.json
```

## Findings

First round (both spikes, same scope):

- `SPEC.md` goes from 811 to 107 lines, and `mava.ttl` from 622 to 112.
- Viewer: a 134-line `adapter.js` turns the flat crate into the shape the viewer
  already uses. Only the loading call in `viewer.js` changed. In a Node check,
  the B crate and the 0.2 manifest give identical track definitions. Not tested
  in a browser (`just viewer`).
- The writer needed a license and, for every tool, a url and a version (RO-Crate
  rules for `SoftwareApplication`). The second round removes the tool rule.

Second round (this spike only):

- 179 tests pass with 93.4% coverage. The property tests run 40 examples again.
  The full suite takes about 26 s (first round: 158 tests in about 113 s).
- Validation of the example corpus: about 1.9 s (0.5 s warm), and 4.7 s with
  `--rocrate`. Importing the library loads neither validator.
- Runtime dependency is pyshacl. roc-validator (plus about 29 packages) is only
  needed for `--rocrate`. The fragile part (replacing roc-validator's HTTP
  session to stay offline) is now limited to that optional check.
- The example corpus is valid with `--rocrate --strict`, with 0 errors and 14
  warnings. Three of the warnings are new: RO-Crate expects every referenced IRI
  to be described in the crate, and the `xsd:` datatype IRIs of the columns no
  longer are (the `DefinedTerm` entities were dropped, because they made
  statements about terms we don't own). Open: describe them, or write the
  datatype differently.
- Turtle of the corpus: 675 triples, 769 lines, 0 blank nodes (first round 786 /
  906; design A 547 / 399). The `DefinedTerm` and `SoftwareApplication` nodes
  are gone, and only the 5 derived series have a `CreateAction`.
- RO-Crate 1.2 MUSTs that producers feel: only the license. `name` and
  `datePublished` are filled by the writer, and `publisher` is optional.
- Docs: all pages updated, build with 0 warnings; Python blocks in the tutorial
  and the sharing page were run against the spike.
- Gaps found while writing the docs (not fixed):
  - `derived_from` without `method` is accepted by the writer but rejected by
    the validator.
  - The validator's check counts are approximate.
  - The inspect `Files` table leaves out an included video, so its total is
    below the archive size.
  - The viewer does not use an included video file.
- Open: the base IRI `https://w3id.org/mava/package/<uuid>/` is a placeholder
  that needs a w3id decision.
