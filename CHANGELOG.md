# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Docs: the development guide (architecture, continuous integration, format and
  API changes, releasing) is part of the docs, under "Developer guide", with its
  diagrams.

- `just rocrate-validate <pkg> [level]` checks a package as an RO-Crate 1.3 with
  [roc-validator](https://github.com/crs4/rocrate-validator), the RO-Crate
  community's validator (new dev dependency; needs the network). CI runs it on
  the example corpus at the required level.
- Docs: a "Background" section with the design decisions of the format (one
  short record per decision, including the switch to RO-Crate), a page on
  related formats (RO-Crate, GeoParquet, ELAN, CMDI, Frictionless and Croissant,
  Web Annotation, WebVTT) and an "About the format" page. They take over the
  introduction, motivation, comparison and design-decision sections of the
  specification, updated for format 0.3.
- The example corpus's metadata is committed as text next to the package:
  `examples/output/ro-crate-metadata.json` (as stored in the package) and
  `examples/output/ro-crate-metadata.ttl` (its Turtle serialization, which is
  easier to read): that way format changes show up as readable diffs.
  `just example` writes both, and the docs show them on two new pages, "Example
  metadata (JSON)" and "(Turtle)", left out of the site search (find things on
  them with the browser's search). A new CI job (`just examples::verify`) checks
  that both files match the package, that the package is valid, and that
  rebuilding it with the current code gives the same metadata.
- The validator warns when a track's times run past the video's
  `duration_seconds`: the largest `end_seconds`, or the largest `start_seconds`
  for tracks without `end_seconds`. A warning, not an error: existing packages
  stay valid.
- Every class and property in the ontology (`spec/mava.ttl`) has a Turtle
  example (`skos:example`), drawn from the example corpus, which the ontology
  page shows as a code block. The ontology description no longer says it is for
  linguistics tools.
- Every package also contains `ro-crate-metadata.json`, next to the unchanged
  `manifest.json`: an [RO-Crate 1.2](https://w3id.org/ro/crate/1.2) that
  conforms to the MAVA profile 0.3. So far it describes the package itself: its
  name, description, publication date, license and a package UUID. The writer
  has two new optional arguments: `name` (default: the file name without
  extension) and `package_id` (default: a new random UUID); a fixed `package_id`
  together with `created` gives byte-identical archives.
- `mediapkg-validate` checks `ro-crate-metadata.json` against the SHACL shapes
  of the MAVA profile when a package has one, offline. This adds `pyshacl` as a
  dependency. The example corpus's crate is committed as
  `examples/output/ro-crate-metadata.json` and checked by
  `just examples::verify`.
- `ro-crate-metadata.json` describes the package's videos: one `VideoObject` per
  video with its location (`contentUrl`), title (`name`, the video id when there
  is no title), width, height, duration (ISO 8601, e.g. `PT20.2S`) and frame
  rate. The frame rate reuses `frameRate` from the W3C Ontology for Media
  Resources and is a decimal written as a string (`"29.97"`), like width and
  height. The root data entity lists the videos in `about`. `mediapkg-validate`
  checks that the package is about at least one video, that each video has
  exactly one `contentUrl` (its source), and that a frame rate is a decimal
  number.
- Each video in `ro-crate-metadata.json` has a `position` (0, 1, ... in the
  order the videos were added), because RDF does not keep the order of JSON
  lists. `mediapkg-validate` checks that every video has exactly one position,
  that the positions are unique (gaps are allowed: positions only sort the
  videos), and that every video is listed in the root data entity's `about`.
- `ro-crate-metadata.json` describes the series: each track of a video is a
  Parquet `File` (`<video_id>/<track name>.parquet`), typed with its MAVA series
  class (for example `ObservationSeries`), with name, description, media type,
  size, the video it is `about`, its sampling interval (for ObservationSeries
  and RegionSeries) and a `position` within its video. The root data entity
  lists the series in `hasPart`. `mediapkg-validate` checks that each series is
  a `File` about exactly one video with one name, that it is listed in
  `hasPart`, and that it has exactly one position, unique within its video.
- Every rule of the MAVA profile has a name, such as `mp:RootLicense` or
  `mp:VideoPositionUnique`, and `ValidationResult.findings` lists each finding
  of the profile check with its rule, the entity at fault (its `@id`), the
  property and the value. The error messages are unchanged.
- `mediapkg-validate --strict` also reports the SHOULD rules of the MAVA
  profile, as warnings; without `--strict` they are not checked. The first one:
  an ObservationSeries or RegionSeries should declare its `samplingInterval`.
  When a sampling interval is given, it must be a single number (an error
  otherwise). Each finding in `ValidationResult.findings` has a `severity`
  (`error` or `warning`).
- `ro-crate-metadata.json` describes the columns of each series: the series
  lists them in `variableMeasured`, one `PropertyValue` per Parquet column with
  its `name`, its `position` in the file and, as `propertyID`, the MAVA property
  it holds (for example `mava:startTime` for `start_seconds` in an
  AnnotationSeries, `mava:atTime` in an ObservationSeries, `mava:numericValue`
  for a dimension). `mediapkg-validate` checks that each series lists its
  columns with `start_seconds` first, that names and positions are unique within
  a series, and that each column has one name, one position and one
  `propertyID`.
- Dimension columns in `ro-crate-metadata.json` are also typed `Dimension`, with
  the dimension's description and value range: `[lo,hi]`, `>=lo` and `<=hi`
  become `minValue` / `maxValue`, any other range text (for example
  `categorical`) is kept as `valueRange`. `mediapkg-validate` checks that each
  series has exactly one description, that interval series have `end_seconds`
  and `annotations` columns, that RegionSeries have `cluster_id` and `label`
  columns, that ObservationSeries and RegionSeries have at least one dimension,
  and that `minValue` / `maxValue` are single numbers. With `--strict` it warns
  about a dimension without a description.
- A series in `ro-crate-metadata.json` names the series it lives under
  (`hasParent`, the parent's file in the same video). The writer raises an error
  when a track's parent is not added to the same video. `mediapkg-validate`
  checks that a series has at most one parent, that the parent is a series of
  the same video, that the parents never lead back to a series (no cycle), and
  that series names are unique within a video.
- A series in `ro-crate-metadata.json` names the series it is computed from
  (`derivedFrom`, always a list of files in the same video) and how
  (`derivationMethod`). The writer raises an error when a track's source is not
  added to the same video. `mediapkg-validate` checks that the sources are
  series of the same video, that a series with sources has exactly one non-empty
  method, and that the sources never lead back to a series (no cycle). A method
  without sources is accepted.
- A series in `ro-crate-metadata.json` carries its `tool_data_model`: one
  `ToolDataModel` per tool (`hasToolDataModel`), with the tool's name
  (`toolName`) and its metadata as JSON text typed `rdf:JSON`
  (`toolDataModelMetadata`), as in the RDF export. `mediapkg-validate` checks
  that each has exactly one non-blank tool name and at most one JSON metadata,
  and that no tool appears twice on a series.

### Fixed

- Docs: the tutorial, the README and the start page of the docs describe format
  0.3: `ro-crate-metadata.json` instead of `manifest.json`, a new tutorial
  section on track names and file names, relationships by file name, the
  validator's checks and the profile rules. The tutorial called
  `reader.file_stats()`, which does not exist; it is `file_stats(path)`.

- Docs: the reference pages for writing, reading, validation and the CLI
  describe format 0.3: `ro-crate-metadata.json` instead of `manifest.json`,
  free-text track names and their file names, the profile rules and strict mode,
  with output from the example corpus. The reading page showed methods that do
  not exist (`version`, `description`, `export_manifest_as_rdf`) and `track_def`
  returning a dict; it now shows `manifest`, `export_rdf` and the track object.

- `mediapkg-validate` crashed with an `AttributeError` when the MAVA profile
  shapes could not be run (for example a SPARQL rule with `VALUES`). It now
  raises a `RuntimeError` that says the shapes are broken: a bug in the library,
  not in the package.
- Example corpus: intervals are trimmed to the excerpt, so no Tagesschau track
  runs past the 90 s clip any more (shots, shot sizes, face emotions and the
  transcript ended up to 5.5 s after it). The Silent Child entry now declares
  the clip's frame size (1280 × 720) instead of the source film's.
- The RDF export could write an invalid number: a small sampling interval such
  as 0.00001 came out as `"1e-05"^^xsd:decimal`, and decimals do not allow
  exponent notation. It is now an `xsd:double`.
- Ontology: `mava:samplingInterval` applies to `RegionSeries` as well as
  `ObservationSeries`, as the spec and the SHACL shapes already said. Before,
  its domain named `ObservationSeries` only.
- The ontology now says that the rows of the Parquet files are described in its
  terms (for example `mava:ObservationPoint`) but never converted to RDF: only
  the package metadata is RDF. This was always how the library worked.

### Changed

- Track names are free text: any characters, and several tracks may have the
  same name. A track's key and file name is its new `file_name` (`fileName` in
  `ro-crate-metadata.json`, new ontology term `mava:fileName`): lowercase
  letters, digits, `.`, `_` and `-`, unique within a video. Without one,
  `add_track` derives it from the name (`"Face regions"` -> `face-regions`,
  `series-<hash>` if nothing is left), numbers repeats within a video (`shots`,
  `shots-2`) and sets it on the track. `parent` and `derived_from` refer to file
  names, and the reader's `track_names`, `track_def` and `read_track` use them.
  The profile rule `mp:SeriesNamesUnique` is replaced by `mp:SeriesFileName` and
  `mp:SeriesFileNamesUnique`. Packages whose track names were already safe and
  unique keep the same file names.

- **Breaking — the MAVA ontology (`spec/mava.ttl`) is version 0.3.0**, for the
  RO-Crate form of the package. The terms that schema.org and RO-Crate now cover
  are removed: `VideoCorpus`, `Video` (now `schema:VideoObject`), `MediaPackage`
  (the root `Dataset`), `hasPackage`, `hasMember`, `hasVideo` (`schema:about`),
  `hasAnalysis` (`schema:hasPart` / `schema:about`), `hasDimension`
  (`schema:variableMeasured`), `dimensionName` (`schema:name`),
  `dimensionDescription` and `seriesDescription` (`schema:description`). Only
  the RDF export removed in this release wrote them. `numericValue` also applies
  to `RegionDetection`. The examples show the package metadata as the crate's
  RDF, without comments on manifest.json.
- The specification (`spec/SPEC.md`) is rewritten for format 0.3: about 300
  lines instead of 800, describing the package as an RO-Crate and naming, for
  each MUST and SHOULD, the profile rule or Parquet check behind it. Where the
  old text and the code disagreed (row order of annotation series, which series
  have `end_seconds`), it follows the code. The `manifest.json` sections are
  gone; motivation, related formats and design decisions are in the docs. A new
  docs page, "Profile rules", shows the rules (`shapes.ttl`), which the docs
  also publish as a file next to the ontology.
- `ro-crate-metadata.json` follows more of RO-Crate's recommendations:
  `derivedFrom` and `hasToolDataModel` are a single value when there is one
  entry (a list for several), and each tool data model is also a
  `StructuredValue` named "<tool> data model". Readers must accept a single
  value as well as a list; `MediaPackageReader` and the viewer already do. CI
  now runs `just rocrate-validate` at the recommended level, skipping two checks
  the example cannot meet yet: a `publisher` (the writer has no argument for it)
  and a license URL (the example's license is text). `just rocrate-validate`
  passes further options to roc-validator.
- `ro-crate-metadata.json` conforms to
  [RO-Crate 1.3](https://w3id.org/ro/crate/1.3) instead of 1.2: its context and
  the descriptor's `conformsTo` name 1.3, and the library bundles the 1.3
  context instead of the 1.2 one. The terms MAVA uses are the same in both.
- **Breaking — the RDF export is the crate's graph.** `export_rdf` replaces
  `export_manifest_as_rdf` (removed): it takes the parsed
  `ro-crate-metadata.json` (new `MediaPackageReader.metadata`) and writes its
  graph as Turtle, every IRI in full under the placeholder base
  `https://example.org/package/`; JSON-LD is the crate file itself.
  `mediapkg-inspect --format turtle|json-ld` uses it. The previous RDF
  vocabulary of the export (`mava:MediaPackage`, `hasVideo`, `hasAnalysis`, …)
  is no longer produced, and `spec/mava.shacl.ttl`, which only checked it, is
  removed; `ro-crate-metadata.json` is checked by the MAVA profile. The
  example's `manifest.ttl` is now `ro-crate-metadata.ttl`.
- **Breaking — format 0.3: packages are RO-Crates without `manifest.json`.** The
  writer writes `ro-crate-metadata.json` only; `manifest.json` is no longer
  written. `mediapkg-validate` requires `ro-crate-metadata.json` and checks it
  against the MAVA profile 0.3: a package written by 0.3.0 or earlier (only
  `manifest.json`) is reported as not a 0.3 package. The manifest checks are
  replaced by the profile rules, which now also require the root's
  `datePublished` (the old `created`) and that the root's `hasPart` holds only
  series of a known type. The reader and the viewer no longer read packages with
  only `manifest.json`. To migrate: tools that read `.mediapkg` files read
  `ro-crate-metadata.json` (or use `MediaPackageReader`); packages written by
  0.3.0 or earlier are rewritten with the current writer to become valid again.
- **Breaking for code that writes packages:** `MediaPackageWriter` requires a
  `license` argument; there is no default. Give a license URL (for example a
  Creative Commons license) or a free-text description of the terms of use (for
  example for internal sharing). To migrate, add `license="..."` to every
  `MediaPackageWriter(...)` call. The example corpus takes its name, description
  and license from a new `corpus` section in `examples/sources.yml`.
- **Breaking for code that writes packages:** video ids and track names may only
  use lowercase letters, digits, `.`, `_` and `-`, starting with a letter or
  digit, because they become folder and file names in the package. Before, any
  text was accepted, so a name like `../x` or `a/b` could create files outside
  the video's folder. Other names now raise a `ValueError`; titles and
  descriptions stay free text. Existing packages still read and validate.
- **Breaking for RDF consumers:** numbers are typed `xsd:double` instead of
  `xsd:decimal`, matching how they are stored (Parquet `DOUBLE`). This applies
  to the ontology ranges, the SHACL shapes, the ontology's examples and the
  JSON-LD context written into new packages. Packages written earlier keep
  `xsd:decimal` in their embedded context; they still validate and read.

- **Breaking for RDF consumers:** the ontology namespace moved from the
  placeholder `http://example.org/mava/ontology#` to
  `https://w3id.org/mava/ontology#`, which resolves to the ontology. Packages
  written earlier keep the old namespace: they still validate and read, but
  their RDF export keeps the old IRIs.
- Example pipeline: every curation decision (excerpts, included tracks, titles,
  derivations) moved into `examples/sources.yml`, and the extraction scripts
  moved to `examples/scripts/`. The raw TIBAVA exports and video clips live in
  the private `sdsc-ordes/mava-exchange-media` repository, checked out into the
  gitignored `examples/media/` with `just examples::fetch`.
  `just examples::check` rebuilds input and corpus and fails if they differ from
  what is committed. The extractor now also generates `tool_data_model` and
  finds result blobs by type, so it works on fresh TIBAVA exports.
- `MediaPackageReader` reads videos and tracks from `ro-crate-metadata.json`
  only: opening a package without it (written by 0.3.0 or earlier) raises
  `ValueError`. A few values come back in a normalised form: a range such as
  `"[0, 1]"` or `"[0.0,1.0]"` reads back as `"[0,1]"`, a video title equal to
  the video id reads back as no title, and an empty track description reads back
  as the track name.
- `mediapkg-validate` checks the Parquet files of a package with
  `ro-crate-metadata.json` as its series describe them (columns, types, ranges,
  times within the video). A series whose Parquet file is missing from the
  archive is an error. When the crate cannot be read (for example a reference to
  an entity it does not describe), the Parquet files are not checked and one
  error says so, next to the profile findings.
- The viewer reads `ro-crate-metadata.json` only: packages written by 0.3.0 or
  earlier (only `manifest.json`) are no longer shown. It shows the MAVA profile
  version (`0.3`) as the version, and the package name when there is no
  description. It shows each track's free-text name, followed by its file name
  in grey when the two differ, so tracks with the same name stay apart.
- `MediaPackageReader.manifest` is built from `ro-crate-metadata.json`, in the
  shape of `manifest.json`, so the RDF export and `mediapkg-inspect` read the
  crate too. The RDF export is unchanged; the version shown is the MAVA profile
  version (`0.3`). It no longer has the `context` key (the JSON-LD context of
  `manifest.json`'s columns).
- The hypothesis property tests (random packages per track type) are removed,
  and `hypothesis` is no longer a dev dependency. Every track type keeps its
  example roundtrip tests, and `just test` runs in less than half the time.

## [0.3.0] - 2026-12-07

Format version stays `0.2`. **Additive** — readers that ignore unknown manifest
fields are unaffected. Existing packages remain valid unless their manifest
contains `NaN` or `Infinity`, which were never valid JSON and are now rejected
(see _Changed_).

### Added

- `tool_data_model` on all four series types: an optional JSON object whose
  member names are tool names and whose values are objects defined by each tool,
  recording which tool-internal data model a series was produced from. Lets
  tools restore their original data model on import when several of them map to
  the same `mava` series type. Tools should leave other tools' entries
  unchanged.
- `mava:ToolDataModel` ontology class, linked from series via
  `mava:hasToolDataModel`, with `mava:toolName` and `mava:toolDataModelMetadata`
  (an `rdf:JSON` literal holding that tool's object). Each `tool_data_model`
  entry is exported as one `ToolDataModel`.
- SHACL shapes checking that `mava:hasToolDataModel` is only used on series,
  points to a `ToolDataModel`, and that tool names are unique within a series.
- `validate_mediapkg` now checks the field's shape, so it is enforced rather
  than assumed.

### Changed

- `validate_mediapkg` rejects a `manifest.json` containing `NaN`, `Infinity` or
  `-Infinity`. Python's `json` module accepts these, but they are not valid
  JSON.

### Fixed

- `MediaPackageWriter.write` refuses to write a manifest containing `NaN` or
  infinity (for example in `fps` or `duration_seconds`) and raises `ValueError`
  instead, so it can no longer produce a package the validator rejects. No file
  is written in that case.

### Security

- Update the locked `filelock` dev dependency to resolve `uv audit` findings.
  Runtime dependencies are unchanged.

## [0.2.1] - 2026-12-01

Format version stays `0.2`; no changes to the format, the ontology or the public
API.

### Added

- Releases are published to PyPI automatically when a GitHub release is created,
  and the release steps are documented in `development-guide.md`.

### Fixed

- `mava_exchange.__version__` reported `0.1.0`; it is now read from the
  installed package version.
- `CITATION.cff` named version `0.0.1`; it now follows the package version.

### Security

- Update 12 locked dev and docs dependencies to resolve all `uv audit` findings.
  Runtime dependencies are unchanged.

## [0.2.0] - 2026-07-05

Format version `0.1` → `0.2`. **Additive** — all `0.1` packages remain valid
`0.2` packages. The only backward-incompatibility is in the other direction: a
strict `0.1` reader rejects the new `mava:RegionSeries` track type and the new
manifest fields below. Readers that ignore unknown track types and fields are
unaffected.

### Added

- `RegionSeries` track type for spatial detections (bounding boxes), in long
  format — one row per detection. Geometry is `x` / `y` / `w` / `h` plus a
  `det_score`; geometry is always normalized to `[0,1]` of the frame.
- Per-row identity on `RegionSeries`: `cluster_id` (machine cluster, integer)
  and a nullable `label` (human identity; not unique, not 1:1 with cluster).
- Track hierarchy and provenance on every track type: `parent` (containment,
  acyclic), `derived_from` (sources) and `method` (derivation method, required
  when `derived_from` is present).
- Optional video frame metadata: `width`, `height`, `fps`.
- Ontology (`mava.ttl`): `mava:RegionSeries`, `mava:RegionDetection`, geometry
  and identity properties (`mava:x`, `mava:y`, `mava:width`, `mava:height`,
  `mava:detectionScore`, `mava:clusterId`, `mava:identityLabel`), and
  relationship properties (`mava:hasParent`, `mava:derivedFrom`,
  `mava:derivationMethod`). SHACL shapes for the new class and properties.
- Validator (`validate_mediapkg`): accepts version `"0.2"` and `RegionSeries`;
  checks region geometry/score ranges and the `parent` / `derived_from` /
  `method` relationship rules.

### Changed

- Ontology: `mava:atTime` domain widened to include `mava:RegionDetection`;
  `mava:hasAnalysis` range widened to include `mava:RegionSeries`.

## [0.1.1] - 2026-04-15

### Added

- Relax Python version requirement to >=3.12

## [0.1.0] - 2026-03-23

### Added

- Initial public release
- `MediaPackageWriter` for creating `.mediapkg` archives
- `MediaPackageReader` for reading and inspecting packages
- Three track types: `ObservationSeries`, `AnnotationSeries`,
  `AnnotationListSeries`
- CLI tools: `mediapkg-validate` and `mediapkg-inspect`
- Package validation against MAVA specification
- Comprehensive Sphinx documentation with Furo theme
- Interactive web viewer for `.mediapkg` files
- PyLODE-generated ontology documentation
- GitHub Actions workflow for automatic documentation deployment

[Unreleased]: https://github.com/sdsc-ordes/mava-exchange/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/sdsc-ordes/mava-exchange/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/sdsc-ordes/mava-exchange/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/sdsc-ordes/mava-exchange/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/sdsc-ordes/mava-exchange/releases/tag/v0.1.0
