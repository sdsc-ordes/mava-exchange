# Validation

Check if `.mediapkg` files conform to the MAVA specification.

## Basic Usage

```python
from mava_exchange.validate import validate_mediapkg

result = validate_mediapkg("corpus.mediapkg")

if result.valid:
    print("✓ Package is valid")
else:
    print(result.summary())
```

## What Gets Validated

The validator checks:

### Package

- The ZIP archive is readable.
- `ro-crate-metadata.json` is at its root, and is valid JSON (no `NaN` or
  `Infinity`). Packages written by mava-exchange 0.3.0 or earlier have only
  `manifest.json`: they are reported as not being 0.3 packages.

### Metadata

`ro-crate-metadata.json` is checked against the
[rules of the MAVA profile](../profile): the package itself (profile, license,
creation date, UUID), the videos, the series, their columns, their parents and
sources, and the tool data models. The [specification](../specification) names
the rule that checks each requirement, such as `mp:SeriesFileName`. Each finding
of these rules is also in `result.findings`, with its rule, the entity at fault
and the value.

### Parquet data

For every series:

- Its Parquet file is in the archive.
- Its columns match the declared ones: a missing column is an error, an
  unexpected one a warning.
- `start_seconds` is non-null, non-negative and sorted.
- `AnnotationSeries`: `end_seconds` is non-null and greater than
  `start_seconds`.
- `AnnotationListSeries`: `annotations` holds lists of strings.
- `ObservationSeries` and `RegionSeries`: dimensions are numeric (null values
  are a warning). `RegionSeries`: `x`, `y`, `w`, `h` and `det_score` are within
  [0,1].
- No row runs past the video's `duration_seconds` (a warning).
- A file with 0 rows is a warning.

## Common Validation Tasks

### Check if package is valid

```python
from mava_exchange.validate import validate_mediapkg

result = validate_mediapkg("pkg.mediapkg")

if result.valid:
    print(f"✓ Package passed {result.checks} checks")
else:
    print(f"✗ Found {len(result.errors)} errors")
    for error in result.errors:
        print(error)
```

### Use strict mode

Strict mode also checks the recommendations of the profile (its SHOULD rules)
and reports them as warnings:

```python
result = validate_mediapkg("pkg.mediapkg", strict=True)

# Also warns about:
# - a dimension without a description
# - an ObservationSeries or RegionSeries without samplingInterval

print(result.summary())
```

The warnings of the Parquet checks appear with and without strict mode.

### Command-line validation

```bash
# Basic validation
mediapkg-validate corpus.mediapkg

# Strict mode
mediapkg-validate corpus.mediapkg --strict

# Exit code: 0 if valid, 1 if invalid
mediapkg-validate corpus.mediapkg && echo "Valid!"
```

## Validation Output

### Valid package

```
════════════════════════════════════════════════════════════
  Validating: corpus.mediapkg
════════════════════════════════════════════════════════════

ro-crate-metadata.json (MAVA profile):

Parquet files:
  silent_child/shots.parquet...
  silent_child/person_identification.parquet...
  ...
  tagesschau/shots_modified.parquet...

✓ VALID  —  181 checks, 0 errors, 0 warnings
```

### Invalid package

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

Warnings:
  ⚠ #v001/emotions/happy: A dimension SHOULD have a description
  ⚠ v001/emotions.parquet: An ObservationSeries / RegionSeries SHOULD declare samplingInterval

✗ INVALID  —  18 checks, 2 errors, 2 warnings
```

(The warnings come from strict mode.) A finding of the profile names the entity
at fault, such as the column `#v001/emotions/happy`.

## Common Errors

| Error                                   | Cause                              | Fix                                    |
| --------------------------------------- | ---------------------------------- | -------------------------------------- |
| `start_seconds has negative values`     | Time values < 0                    | Ensure all timestamps ≥ 0              |
| `rows not ordered by start_seconds`     | Data not sorted                    | Sort DataFrame before writing          |
| `end_seconds <= start_seconds`          | Invalid intervals                  | Check interval logic                   |
| `missing columns`                       | DataFrame missing required columns | Add all columns from track definition  |
| `annotations column must contain lists` | Used strings instead of lists      | Use AnnotationSeries for single labels |

## Function and Class References

For complete function and class documentation, see:

- [validate_mediapkg()](../generated/mava_exchange.validate.validate_mediapkg) -
  Validation function
- [ValidationResult](../generated/mava_exchange.validate.ValidationResult) -
  Result object
