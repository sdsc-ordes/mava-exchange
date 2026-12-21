---
nosearch: true
---

# Example metadata (JSON)

```{tip}
This page is not in the site search. To find something on it, use your
browser's search: Cmd+F on a Mac, Ctrl+F elsewhere.
```

The metadata of the example corpus `examples/output/corpus.mediapkg`:
`ro-crate-metadata.json` exactly as it is stored in the package. Its RDF export
is on the [Turtle page](example-turtle).

Both files are generated from the package by `just example` and committed to the
repository, so every change to the format shows up as a readable diff. CI checks
that they match the package and that the package is current with the code.

```{literalinclude} ../examples/output/ro-crate-metadata.json
:language: json
```
