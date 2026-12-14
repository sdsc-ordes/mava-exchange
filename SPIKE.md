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
- **Third round** (only on this spike): the roundtrip export → RDF → JSON.
  - order of videos and series as a required `position` (0 … n-1, no gaps),
    filled in by the writer; readers and the viewer sort by it;
  - a JSON layout check in the validator (keys and value types the profile
    reads), because SHACL only sees the graph;
  - tests: JSON order does not matter, RDF export is lossless, a crate rebuilt
    from RDF keeps the order and its layout problems are reported.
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

Third round (this spike only): the roundtrip export → RDF → JSON.

- Before: exporting the corpus to Turtle or JSON-LD and parsing it back gave the
  same graph. But a crate rebuilt from that RDF with a generic JSON-LD tool
  (pyld) read differently: the order of videos, series and `derived_from`
  sources changed (RDF does not keep JSON array order), and the reader lost
  `fps`, `samplingInterval` and `src` (other keys for the same properties:
  `mava:frameRate`, `path`). The validator still said VALID. A first attempt
  without native types made it crash.
- Now videos and series have a required `position` (0 … n-1, no gaps), written
  by the writer in the order they were added. Readers and the viewer adapter
  sort by `position`; `derived_from` sources are listed in series order. Column
  positions are now also checked for no gaps and no duplicates.
- A JSON layout check (Python, runs before SHACL) rejects unknown keys, compact
  IRIs where a term exists, a second key for the same property and values of the
  wrong JSON type.
- Tests: shuffling every JSON array gives the same reader result and a valid
  package; the RDF export is lossless; a crate rebuilt from RDF keeps the order,
  and the validator reports its layout problems instead of passing or crashing.
- 206 tests pass with 93.8% coverage (about 31 s; 62 s with coverage via
  `just test`). Corpus: valid, 0 errors; with `--rocrate --strict` the same 14
  warnings as before. Turtle: 697 triples, 791 lines (+22 `position` triples).
  Validation about 1.6 s, 6.7 s with `--rocrate --strict`.
- Not built: an import from RDF back into a valid package. A generic JSON-LD
  tool cannot produce the layout (e.g. numbers typed in the context come back as
  strings or as compact IRIs), so an import needs code that knows the profile.
- The layout check exists only in `validate.py`, not in the profile directory,
  so the standalone `rocrate-validator` does not run it.

## Conclusion

Status: a recommendation, not a decision. The team has not decided yet.

- **The answer to the question is yes:** the `.mediapkg` manifest works as real
  RDF in the form of an RO-Crate 1.2 profile. Writer, reader and validator keep
  the public API, everything runs offline, and the example corpus is valid under
  both the MAVA profile and the general RO-Crate rules.
- **What it saves:** RO-Crate already settles much of what design A has to
  specify and defend itself: the JSON layout, ids, license, format version
  (`conformsTo`), provenance (`CreateAction`) and files inside the package.
  `SPEC.md` shrinks to 107 lines (A: 698) and `mava.ttl` to 112. Generic
  RO-Crate tools can read the packages.
- **What it costs:** RO-Crate's choices come with it (flat graph, `position`
  instead of `@list`, schema.org vocabulary, following RO-Crate releases). The
  JSON is about twice as long as A's and harder to read by hand. Consumers read
  it as plain JSON, so the layout is strict, and RDF tools alone cannot rebuild
  a valid package.
- **Roundtrip:** export to RDF loses nothing, and with `position` the order is
  part of the graph. Going back from RDF to a package needs a profile-aware
  import, which this spike did not build.
- **Recommendation:** use the RO-Crate profile as the native format and
  re-implement it as Human Code. Keep design A plus a later RO-Crate export as
  the fallback if colleagues object to RO-Crate as the native format.
- **Open before adopting it:** colleagues' view on native vs export; the base
  IRI (register `/mava/package/` on w3id.org and decide where it redirects); the
  `xsd:` datatype warnings; the gaps listed above.
