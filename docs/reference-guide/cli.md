# Command Line Tools

Two CLI tools for working with `.mediapkg` files without writing code.

## mediapkg-inspect

Inspect package contents and display track data.

### Basic Usage

```bash
# Show package overview
mediapkg-inspect corpus.mediapkg
```

Output (the example corpus, shortened):

```
════════════════════════════════════════════════════════════
  corpus.mediapkg
════════════════════════════════════════════════════════════

Version:     0.3
Created:     2025-01-01T00:00:00+00:00
Ontology:    https://w3id.org/mava/ontology#
Description: Example corpus: real segments (tagesschau hierarchy, silent_child face regions).
Videos:      2

Tracks:
  shots                  mava:AnnotationSeries
  person_identification  mava:AnnotationSeries
  joanne                 mava:ObservationSeries  @0.5s  [score]
  face_regions           mava:RegionSeries  @0.5s  [x, y, w, h, det_score]
  dominant_colors        mava:ObservationSeries  @0.5s  [r, g, b]
  ...

Videos:
  silent_child
    src:    silent_child.mp4
    tracks: shots, person_identification, joanne, paul, face_regions
  tagesschau
    src:    tagesschau.mp4
    tracks: shots, shot_density, dominant_colors, shot_sizes, ...

Files:
  Path                                            Rows         Raw  Compressed   Saved
  --------------------------------------------- ------  ----------  ----------  ------
  silent_child/shots.parquet                         7       2.4KB       1.2KB     51%
  ...
```

`Version` is the format version. Tracks are listed by their file name.

### Inspect a Specific Track

```bash
# Show track definition and first 5 rows (default)
mediapkg-inspect corpus.mediapkg --track emotions

# Show more rows
mediapkg-inspect corpus.mediapkg --track emotions --head 20

# Specify which video (for multi-video packages)
mediapkg-inspect corpus.mediapkg --track emotions --video video_001
```

Output of
`mediapkg-inspect corpus.mediapkg --track dominant_colors --video tagesschau --head 3`
on the example corpus:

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

`--track` takes the track's file name.

### Export as RDF

```bash
# The metadata as Turtle
mediapkg-inspect corpus.mediapkg --format turtle > corpus.ttl

# As JSON-LD: ro-crate-metadata.json as it is
mediapkg-inspect corpus.mediapkg --format json-ld > corpus.jsonld
```

### Options

| Option         | Description                             | Default                |
| -------------- | --------------------------------------- | ---------------------- |
| `--track NAME` | Show a track, by its file name          | None (shows overview)  |
| `--video ID`   | Video to use with --track               | First video in package |
| `--head N`     | Number of rows to display               | 5                      |
| `--format FMT` | Output format: summary, turtle, json-ld | summary                |

---

## mediapkg-validate

Validate package structure and data integrity.

### Basic Usage

```bash
mediapkg-validate corpus.mediapkg
```

### Valid Package Output

```
════════════════════════════════════════════════════════════
  Validating: corpus.mediapkg
════════════════════════════════════════════════════════════

ro-crate-metadata.json (MAVA profile):

Parquet files:
  silent_child/shots.parquet...
  ...
  tagesschau/shots_modified.parquet...

✓ VALID  —  181 checks, 0 errors, 0 warnings
```

Exit code: `0`

### Invalid Package Output

```
════════════════════════════════════════════════════════════
  Validating: bad.mediapkg
════════════════════════════════════════════════════════════

ro-crate-metadata.json (MAVA profile):

Parquet files:
  v001/emotions.parquet...
  v001/transcript.parquet...

Errors:
  ✗ v001/emotions.parquet: 'start_seconds' has negative values
  ✗ v001/transcript.parquet: 1 row(s) where end_seconds <= start_seconds

✗ INVALID  —  17 checks, 2 errors, 0 warnings
```

Exit code: `1`

### Strict Mode

Also checks the recommendations of the profile (its SHOULD rules), as warnings:

```bash
mediapkg-validate corpus.mediapkg --strict
```

Additional warnings for:

- a dimension without a description
- an ObservationSeries or RegionSeries without `samplingInterval`

See [Validation](validate.md) for everything that is checked.

### Use in CI/CD

```bash
# Fail build if invalid
mediapkg-validate corpus.mediapkg || exit 1

# GitHub Actions example
- name: Validate package
  run: mediapkg-validate output/corpus.mediapkg
```

### Options

| Option     | Description                           |
| ---------- | ------------------------------------- |
| `--strict` | Also check the profile's SHOULD rules |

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
mediapkg-inspect corpus.mediapkg --track emotions --head 20
```

### Export metadata for archiving

```bash
# Create human-readable summary
mediapkg-inspect corpus.mediapkg > corpus_summary.txt

# Create machine-readable RDF
mediapkg-inspect corpus.mediapkg --format turtle > corpus.ttl
```
