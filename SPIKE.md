# Spike: .mediapkg as an RO-Crate 1.2 profile (design B)

> **AI-generated spike.** Code, tests, spec text and this file were written by
> Claude Code agents. Nothing here has been reviewed. This branch will not be
> merged. Anything we adopt will be re-implemented as Human Code, as required by
> [AI_POLICY.md](AI_POLICY.md).

## Goal

Find out whether the `.mediapkg` manifest can be real RDF by making the package
an [RO-Crate 1.2](https://w3id.org/ro/crate/1.2) with a MAVA profile, instead of
a format of our own (design A, `spike/manifest-nested`).

Scope: writer, reader (public API kept), validator, RDF export, tests, example
corpus, `SPEC.md`, ontology and shapes, viewer adapter, docs. Not covered:
reading 0.2 packages, tools as entities, track definitions per video.

## What it does

- The manifest is `ro-crate-metadata.json`, a flat JSON-LD `@graph`. Videos are
  `VideoObject`s, each series is a Parquet `File`, columns are `PropertyValue`s,
  derivations are `CreateAction`s.
- Order is data: videos, series and columns have a `position` (0 … n-1).
- A license is required (URL or free-text terms of use). The video file can go
  inside the package, with sha256 and its own license.
- Validation: MAVA shapes with pyshacl, a JSON layout check, Parquet checks in
  Python; general RO-Crate rules with roc-validator only on `--rocrate`. All
  offline.

## Try it

```bash
just test
just example && uv run mediapkg-validate examples/output/corpus.mediapkg --rocrate --strict
uv run mediapkg-inspect examples/output/corpus.mediapkg --format turtle
```

## Findings

- `SPEC.md` shrinks from 811 to 107 lines (A: 698), `mava.ttl` from 622 to 112.
- 206 tests pass (93.8% coverage). The corpus is valid; `--rocrate --strict`
  gives 14 warnings, 3 of them about the `xsd:` datatype IRIs of columns not
  being described in the crate.
- Runtime dependency: pyshacl. roc-validator (about 29 packages) only for
  `--rocrate`. Validating the corpus takes about 1.6 s, 6.7 s with
  `--rocrate --strict`.
- The viewer opens the new format through a 134-line adapter (checked in Node,
  not in a browser).
- Roundtrip: exporting to RDF loses nothing. Rebuilding the JSON from RDF with a
  generic JSON-LD tool keeps the graph and, thanks to `position`, the order, but
  not the layout (other keys, numbers as strings). The validator reports that.
  The same check on design A shows the same problems, so they are not caused by
  RO-Crate.

## Open

- An import from RDF back into a valid package (needs code that knows the
  profile).
- w3id.org: `/mava/` is registered with one catch-all redirect to the ontology,
  so package (`…/mava/package/<uuid>/`) and profile (`…/mava/profile/0.3`) IRIs
  resolve, but to the ontology page. They need their own redirects.
- The `xsd:` datatype warnings: describe the datatypes or write them
  differently.
- Small gaps: `derived_from` without `method` passes the writer but fails the
  validator; the layout check does not run in the standalone
  `rocrate-validator`; the viewer ignores an included video file.

## Conclusion

A recommendation, not a decision.

- **It works:** the manifest is real RDF as an RO-Crate 1.2 profile, with the
  public API kept and everything offline.
- **Gain:** RO-Crate already settles the layout, ids, license, format version,
  provenance and files in the package, so our own spec stays small, and generic
  RO-Crate tools can read the packages.
- **Cost:** RO-Crate's choices come with it (flat graph, schema.org vocabulary,
  following its releases), and the JSON is longer and harder to read by hand.
- **Recommendation:** use the RO-Crate profile as the native format and
  re-implement it as Human Code. Design A with a later RO-Crate export stays the
  fallback.
