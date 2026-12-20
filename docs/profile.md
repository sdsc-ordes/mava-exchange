# Profile rules

The rules of the MAVA profile 0.3 are the machine-checkable form of the
[specification](specification): every MUST and SHOULD there names the rule that
checks it, such as `mp:RootLicense`. They are written in
[SHACL](https://www.w3.org/TR/shacl/), and `mediapkg-validate` runs them with
[pyshacl](https://github.com/RDFLib/pySHACL) on the RDF graph of
`ro-crate-metadata.json`.

Each rule has an `sh:name` that says what it checks and an `sh:message` that a
finding shows. A rule with `sh:severity sh:Warning` is a SHOULD; all others are
MUSTs.

## Source file

- [shapes.ttl](https://sdsc-ordes.github.io/mava-exchange/shapes.ttl) - the
  rules in Turtle format

Its source is
[`src/mava_exchange/profile/shapes.ttl`](https://github.com/sdsc-ordes/mava-exchange/tree/main/src/mava_exchange/profile/shapes.ttl).

## The rules

```{literalinclude} ../src/mava_exchange/profile/shapes.ttl
:language: turtle
```
