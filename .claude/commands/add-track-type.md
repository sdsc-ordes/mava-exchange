# Add a new track type

Use this skill when adding a new track type class to mava-exchange. It lists
every place a new type must be added, so the checks pass before the work is
done.

## Inputs

The user must supply:

- **Track type name** (e.g., `ScoreSeries`, `KeyframeSeries`)
- **Description** of what it models
- **Data shape**: what columns does a conforming DataFrame have?
- **Relationship to existing types**: is it closest to `ObservationSeries`
  (dense numeric), `AnnotationSeries` (sparse string intervals), or
  `AnnotationListSeries` (sparse multi-label intervals)?

If any of these are unclear, ask before proceeding.

## Steps

### 1. Read the spec and ontology

Before writing any code, read:

- `spec/SPEC.md` — §4 Series, with the table of series classes and their fixed
  columns
- `spec/mava.ttl` — look at how existing track types are modelled (search for
  `mava:ObservationSeries`)
- `src/mava_exchange/tracks.py` — read the full file to understand the dataclass
  conventions

**Flag**: if the new track type requires a new ontology term in `spec/mava.ttl`,
stop and note this explicitly. An ontology change is a format decision — propose
the addition but do not make it without approval. The same holds for
`spec/SPEC.md` and `src/mava_exchange/profile/shapes.ttl` (see "Format and API
changes" in `development-guide.md`).

### 2. Add the class to `tracks.py`

Follow the exact conventions of the existing dataclasses:

- Use `@dataclass`
- Set `type: Literal["mava:YourType"]` as a field with `init=False`
- Implement `columns` as a `@property` returning the list of required column
  names
- Implement `to_dict()` returning the manifest-compatible dict
- Add a docstring with an example `DataFrame`

The `type` must also be added to `MAVA_CONTEXT` and `COLUMN_PROPERTIES` in
`crate.py`, and in three places in `src/mava_exchange/profile/shapes.ttl`:
`mp:SeriesTarget`, the `FILTER` of `mp:SeriesPositionUnique` and the `sh:or` of
`mp:RootHasPartSeries`. The tests in `tests/test_namespaces.py` fail if
`crate.py`, `mp:SeriesTarget` or `mp:RootHasPartSeries` misses it; nothing
checks the `FILTER`.

### 3. Export from `__init__.py`

Add the new class to:

- The import block in `src/mava_exchange/__init__.py`
- The `__all__` list

### 4. Update the validator if needed

If the new type has unique data constraints (e.g., new required columns, value
constraints), add a `_check_<type>` function in `validate.py` and call it from
`_validate_parquet`.

Only add a check if it enforces something the spec requires. Do not add
defensive checks for things that "might be nice."

### 5. Add roundtrip tests

In a test file for the new type (see `tests/test_region_series.py`,
`tests/test_annotation_list_series.py`), with an example track and DataFrame as
fixtures in `tests/conftest.py`:

- write → `validate_mediapkg` → no errors
- write → read → DataFrame matches

### 6. Run the checks

```bash
just test       # must pass with ≥85% coverage
just lint       # must pass clean
just typecheck  # must pass clean
```

Do not declare the task done until all three pass.

### 7. Checklist before finishing

- [ ] New class follows the `@dataclass` conventions in `tracks.py`
- [ ] `type` is in `crate.py` and in the three places in `shapes.ttl`
- [ ] Exported from `__init__.py` and in `__all__`
- [ ] Both roundtrip tests pass
- [ ] `just test` passes with coverage gate
- [ ] `just lint` and `just typecheck` pass clean
- [ ] If a new ontology term is needed: flagged for review, not added silently
