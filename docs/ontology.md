# MAVA Ontology

A `.mediapkg` is described with three vocabularies:

- **[RO-Crate 1.2](https://w3id.org/ro/crate/1.2)** gives the package structure:
  the metadata file, the root dataset, files, licenses and provenance
  (`CreateAction`).
- **[schema.org](https://schema.org)**, which RO-Crate builds on, gives most
  property names: `name`, `description`, `about`, `hasPart`, `contentUrl`,
  `variableMeasured`, `position`, `sha256`, and so on.
- **The MAVA ontology** (prefix `mava:`, namespace
  `https://w3id.org/mava/ontology#`) adds only what is specific to video
  annotations.

The MAVA ontology has 31 terms:

- **Used in the metadata (10):** the series classes `AnnotationSeries`,
  `AnnotationListSeries`, `ObservationSeries`, `RegionSeries`, the column class
  `Dimension`, and the properties `samplingInterval`, `hasParent`,
  `derivationMethod`, `toolDataModelMetadata` and `frameRate`.
- **Meaning of Parquet columns (21):** row classes such as `Annotation` and
  `ObservationPoint`, and the properties a column carries, for example
  `mava:atTime`, `mava:startTime`, `mava:numericValue` or `mava:x`. A column
  points to its property with `propertyID`. The Parquet rows are described in
  these terms but are never converted to RDF.

The reference page lists every MAVA class and property with its definition. The
RO-Crate and schema.org terms are documented on their own sites; the reference
page links to schema.org where MAVA terms refer to it.

<p>
  <a class="ontology-button" href="mava-ontology.html" target="_blank" rel="noopener">
    Open the ontology reference →
  </a>
</p>

The reference page is generated from `spec/mava.ttl` with
[pyLODE](https://github.com/RDFLib/pyLODE).

## Profile rules

Which terms a package must use, and how often, is not part of the ontology. It
is set by the MAVA profile: SHACL shapes in
[`spec/profiles/mava/0.3/`](https://github.com/sdsc-ordes/mava-exchange/tree/main/spec/profiles/mava/0.3),
listed on the [Profile rules](reference-guide/profile-rules.md) page and
described in the [Specification](specification.md).

## Source files

- [mava.ttl](https://sdsc-ordes.github.io/mava-exchange/mava.ttl) - Ontology in
  Turtle format
- [MAVA profile shapes](https://github.com/sdsc-ordes/mava-exchange/tree/main/spec/profiles/mava/0.3) -
  SHACL shapes (MUST and SHOULD rules)

Their sources are in
[`spec/`](https://github.com/sdsc-ordes/mava-exchange/tree/main/spec).
