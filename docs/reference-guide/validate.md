# Validation

Check if `.mediapkg` files conform to the MAVA profile.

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

Validation runs offline, in three layers.

### 1. MAVA profile (always)

The rules of the MAVA profile are SHACL shapes in
[`spec/profiles/mava/0.3/`](https://github.com/sdsc-ordes/mava-exchange/tree/main/spec/profiles/mava/0.3).
The validator reads `ro-crate-metadata.json` as RDF and runs the shapes with
[pyshacl](https://github.com/RDFLib/pySHACL). Examples:

- the package has a license, a `urn:uuid:` identifier and at least one video;
- every series is a Parquet `File` about exactly one video, with its columns
  listed and `start_seconds` first;
- each series type has its required columns (`end_seconds`, `annotations`,
  Dimensions, ...);
- `hasParent` points to a series of the same video and has no cycles;
- a derived series states its `derivationMethod`;
- an included video file has a `sha256`.

One rule is checked in Python because SHACL cannot read JSON: `toolDataModel`
must hold a JSON object. The full list is on the
[Profile rules](profile-rules.md) page.

### 2. Files (always)

- every series file listed in the metadata is in the archive;
- Parquet columns match the declared columns (extra columns are a warning);
- `start_seconds` is non-null, non-negative and sorted;
- for annotations: `end_seconds > start_seconds`;
- for list annotations: values are lists of strings;
- dimensions are numeric and within their declared range;
- RegionSeries geometry and `det_score` are in [0, 1];
- no track runs past the video's duration (warning only);
- an included video file exists and matches its `sha256`.

### 3. General RO-Crate 1.2 rules (optional)

With `rocrate=True` the validator also runs
[roc-validator](https://github.com/crs4/rocrate-validator) with the RO-Crate 1.2
profile: metadata descriptor, required root properties (`name`, `description`,
`datePublished`, `license`), all files linked from the root, and so on. This
needs the `rocrate` extra and is slower:

```bash
pip install 'mava-exchange[rocrate]'
```

```python
result = validate_mediapkg("corpus.mediapkg", rocrate=True)
```

The profile directory also works with the standalone `rocrate-validator` as an
extra profile.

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

Strict mode also reports SHOULD-level rules as warnings:

```python
result = validate_mediapkg("pkg.mediapkg", strict=True)
print(result.summary())
```

From the MAVA profile, that is:

- an ObservationSeries or RegionSeries without `samplingInterval`;
- a Dimension without a description.

With `rocrate=True`, strict mode also shows the RO-Crate recommendations, for
example a publisher without a contact point.

### Command-line validation

```bash
# Basic validation
mediapkg-validate corpus.mediapkg

# Strict mode
mediapkg-validate corpus.mediapkg --strict

# Also the general RO-Crate 1.2 rules
mediapkg-validate corpus.mediapkg --rocrate

# Exit code: 0 if valid, 1 if invalid
mediapkg-validate corpus.mediapkg && echo "Valid!"
```

## Validation Output

### Valid package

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

### Invalid package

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

Each metadata message starts with the entity it is about (`./` is the package
itself) and ends with the profile that made the rule (`[mava-0.3]` or
`[ro-crate-1.2: ...]`).

## Common Errors

| Error                                   | Cause                              | Fix                                       |
| --------------------------------------- | ---------------------------------- | ----------------------------------------- |
| `MUST have a license`                   | Package without terms of use       | Write it with `license=`                  |
| `start_seconds has negative values`     | Time values < 0                    | Ensure all timestamps ≥ 0                 |
| `rows not ordered by start_seconds`     | Data not sorted                    | Sort DataFrame before writing             |
| `end_seconds <= start_seconds`          | Invalid intervals                  | Check interval logic                      |
| `missing columns`                       | DataFrame missing required columns | Add all columns from track definition     |
| `annotations column must contain lists` | Used strings instead of lists      | Use AnnotationSeries for single labels    |
| `sha256 does not match the file`        | Video file changed or damaged      | Re-create the package from the right file |
| `RO-Crate check needs roc-validator`    | `--rocrate` without the extra      | `pip install 'mava-exchange[rocrate]'`    |

## Function and Class References

For complete function and class documentation, see:

- [validate_mediapkg()](../generated/mava_exchange.validate.validate_mediapkg) -
  Validation function
- [ValidationResult](../generated/mava_exchange.validate.ValidationResult) -
  Result object
