# Command Line Tools

Two CLI tools for working with `.mediapkg` files without writing code.

## mediapkg-inspect

Inspect package contents and display track data.

### Basic Usage

```bash
# Show package overview
mediapkg-inspect corpus.mediapkg
```

Output (for the example corpus, shortened):

```
════════════════════════════════════════════════════════════
  corpus.mediapkg
════════════════════════════════════════════════════════════

Package:     urn:uuid:6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41
Published:   2025-01-01T00:00:00+00:00
Name:        MAVA example corpus
Description: Example corpus: real segments (tagesschau hierarchy, silent_child face regions).
Videos:      2

Videos:
  silent_child  (silent_child.mp4)
    shots                  mava:AnnotationSeries
    person_identification  mava:AnnotationSeries
    joanne                 mava:ObservationSeries  @0.5s  [score]
    paul                   mava:ObservationSeries  @0.5s  [score]
    face_regions           mava:RegionSeries  @0.5s  [x, y, w, h, det_score]
  tagesschau  (tagesschau.mp4)
    shots                  mava:AnnotationSeries
    shot_density           mava:ObservationSeries  @0.1s  [density]
    dominant_colors        mava:ObservationSeries  @0.5s  [r, g, b]
    ...

Files:
  Path                                            Rows         Raw  Compressed   Saved
  --------------------------------------------- ------  ----------  ----------  ------
  silent_child/shots.parquet                         7       2.4KB       1.2KB     51%
  silent_child/person_identification.parquet         7       2.4KB       1.2KB     51%
  ...
  tagesschau/shots_modified.parquet                 11       2.4KB       1.2KB     50%

  TOTAL                                                    114.0KB      72.7KB     36%
```

If a video file is inside the package, its video line is followed by
`video file in package: <path>  sha256 <first 12 characters>…`. The `Files`
table lists Parquet files only.

### Inspect a Specific Track

```bash
# Show track definition and first 5 rows (default)
mediapkg-inspect corpus.mediapkg --track dominant_colors

# Show more rows
mediapkg-inspect corpus.mediapkg --track dominant_colors --head 20

# Specify which video (for multi-video packages)
mediapkg-inspect corpus.mediapkg --track dominant_colors --video tagesschau
```

Output:

```
Track:   dominant_colors  (mava:ObservationSeries)
Video:   tagesschau
Desc:    Dominant Color(s)
Rows:    181

Columns:
  start_seconds          float64
  r                      float64
  g                      float64
  b                      float64

First 3 rows:
 start_seconds        r        g        b
           0.0 0.070001 0.121187 0.178580
           0.5 0.069677 0.118246 0.171448
           1.0 0.070119 0.118845 0.172824

Dimensions:
  r                    Component r  [0,1]
  g                    Component g  [0,1]
  b                    Component b  [0,1]
```

### Export as RDF

```bash
# Export the metadata as Turtle
mediapkg-inspect corpus.mediapkg --format turtle > metadata.ttl

# Export as (expanded) JSON-LD
mediapkg-inspect corpus.mediapkg --format json-ld > metadata.jsonld
```

The export reads `ro-crate-metadata.json` as standard JSON-LD, offline. Ids are
resolved against `https://w3id.org/mava/package/<package uuid>/`. An excerpt for
one series of the example corpus (prefix `<…/>` stands for
`https://w3id.org/mava/package/6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41/`):

```text
<…/silent_child/joanne.parquet> a schema1:MediaObject,
        mava:ObservationSeries ;
    schema1:about <…/#silent_child> ;
    schema1:contentSize "2365" ;
    schema1:description "Joanne" ;
    schema1:encodingFormat "application/vnd.apache.parquet" ;
    schema1:name "joanne" ;
    schema1:variableMeasured <…/#silent_child/joanne/score>,
        <…/#silent_child/joanne/start_seconds> ;
    mava:hasParent <…/silent_child/person_identification.parquet> ;
    mava:samplingInterval 5e-01 ;
    mava:toolDataModelMetadata "{\"tibava\": {\"model\": \"SCALAR\"}}" .

<…/#silent_child/joanne/score> a schema1:PropertyValue,
        mava:Dimension ;
    schema1:description "Joanne" ;
    schema1:maxValue 1e+00 ;
    schema1:minValue 0e+00 ;
    schema1:name "score" ;
    schema1:position 1 ;
    schema1:propertyID mava:numericValue ;
    csvw:datatype xsd:double .
```

`rdflib` is a core dependency, so no extra install is needed.

### Options

| Option         | Description                             | Default                |
| -------------- | --------------------------------------- | ---------------------- |
| `--track NAME` | Show specific track details             | None (shows overview)  |
| `--video ID`   | Video to use with --track               | First video in package |
| `--head N`     | Number of rows to display               | 5                      |
| `--format FMT` | Output format: summary, turtle, json-ld | summary                |

---

## mediapkg-validate

Validate the package against the MAVA profile, and check its files.

### Basic Usage

```bash
mediapkg-validate corpus.mediapkg
```

### Valid Package Output

```
════════════════════════════════════════════════════════════
  Validating: corpus.mediapkg
════════════════════════════════════════════════════════════

Metadata (mava-0.3 profile, pyshacl)...

Parquet files:
  silent_child/shots.parquet...
  silent_child/person_identification.parquet...
  ...
  tagesschau/shots_modified.parquet...

✓ VALID  —  142 checks, 0 errors, 0 warnings
```

Exit code: `0`

### Invalid Package Output

```
════════════════════════════════════════════════════════════
  Validating: bad.mediapkg
════════════════════════════════════════════════════════════

Metadata (mava-0.3 profile, pyshacl)...

Parquet files:
  v001/shots.parquet...
  v001/emotions.parquet...

Errors:
  ✗ ./: The root data entity MUST have a license (a license URL or a CreativeWork describing the terms of use)  [mava-0.3]
  ✗ v001/emotions.parquet: 'start_seconds' has negative values
  ✗ v001/emotions.parquet: 'happy' has values outside [0.0, 1.0]

✗ INVALID  —  47 checks, 3 errors, 0 warnings
```

Exit code: `1`

### Strict Mode

Also reports SHOULD-level rules as warnings:

```bash
mediapkg-validate corpus.mediapkg --strict
```

From the MAVA profile: a missing `samplingInterval` on an ObservationSeries or
RegionSeries, and a Dimension without a description. Unexpected extra Parquet
columns are always a warning.

### RO-Crate Check

```bash
pip install 'mava-exchange[rocrate]'
mediapkg-validate corpus.mediapkg --rocrate
```

Also runs roc-validator with the general RO-Crate 1.2 rules. It is slower (a few
seconds per package). With `--strict` it also lists RO-Crate recommendations,
for example:

```
  ⚠ https://www.datascience.ch/: The organization SHOULD have a URL.  [ro-crate-1.2: Organization: RECOMMENDED url property]
```

### Use in CI/CD

```bash
# Fail build if invalid
mediapkg-validate corpus.mediapkg || exit 1

# GitHub Actions example
- name: Validate package
  run: mediapkg-validate output/corpus.mediapkg
```

### Options

| Option      | Description                                                   |
| ----------- | ------------------------------------------------------------- |
| `--strict`  | Also report SHOULD-level rules as warnings                    |
| `--rocrate` | Also check the RO-Crate 1.2 rules (needs the `rocrate` extra) |

### Exit Codes

| Code | Meaning            |
| ---- | ------------------ |
| 0    | Package is valid   |
| 1    | Package has errors |

---

## Common Workflows

### Quick validation before sharing

```bash
mediapkg-validate corpus.mediapkg && echo "Ready to share!"
```

### Inspect then validate

```bash
# See what's in the package
mediapkg-inspect corpus.mediapkg

# Make sure it's valid
mediapkg-validate corpus.mediapkg --strict
```

### Check specific track data

```bash
# Overview
mediapkg-inspect corpus.mediapkg

# Drill into suspicious track
mediapkg-inspect corpus.mediapkg --track dominant_colors --head 20
```

### Export metadata for archiving

```bash
# Create human-readable summary
mediapkg-inspect corpus.mediapkg > corpus_summary.txt

# Create machine-readable RDF
mediapkg-inspect corpus.mediapkg --format turtle > corpus_metadata.ttl
```
