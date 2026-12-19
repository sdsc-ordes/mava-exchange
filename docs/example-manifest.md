# Example manifest

The metadata of the example corpus `examples/output/corpus.mediapkg`:
`ro-crate-metadata.json` exactly as it is stored in the package, and its RDF
export (produced with `mediapkg-inspect corpus.mediapkg --format turtle`). Both
files are generated from the package by `just example` and committed to the
repository, so every change to the format shows up as a readable diff. CI checks
that they match the package and that the package is current with the code.

:::::{dropdown} Show the example manifest

::::{tab-set}

:::{tab-item} ro-crate-metadata.json

```{literalinclude} ../examples/output/ro-crate-metadata.json
:language: json
```

:::

:::{tab-item} ro-crate-metadata.ttl

```{literalinclude} ../examples/output/ro-crate-metadata.ttl
:language: turtle
:force:
```

:::

::::

:::::
