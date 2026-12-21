# mava-exchange — AI Contributor Guide

`mava-exchange` is a Python library for reading and writing `.mediapkg` files:
ZIP-based containers for structured video annotations. It is part of the MAVA
project (SDSC national infrastructure).

## AI usage policy

This repo follows the standard AI usage policy in [AI_POLICY.md](AI_POLICY.md):
every contribution must be Human Code, edited and fully understood by its
author. The only exceptions are spike branches (see the "Spikes" section of
`AI_POLICY.md` and the spike rules below).

Rules for agents:

- Do not write commit messages, PR descriptions, issues or review comments. Give
  the author facts as short bullets: what changed, what was left out, what was
  verified.
- Do not commit. The author commits.
- Do not add `Co-Authored-By` lines or "Generated with" footers. AI use is
  disclosed by the author in the PR template's AI usage section.
- Before a PR is opened, offer a file-by-file walkthrough of the change, ending
  each step with a check question.

Rules for agents on spike branches:

- These rules apply only when the current branch name starts with `spike/`. On
  every other branch, the rules above apply unchanged.
- Code, tests, docs and spec text may be fully AI-generated.
- Agents may write the commit messages and the `SPIKE.md` file. `SPIKE.md`
  describes the goal and scope of the spike and says that it is AI-generated.
- Agents may commit on the spike branch.
- Agents may draft the PR description. It must say that the spike is
  AI-generated and on what parts AI was used.
- A `Co-Authored-By` line is allowed in spike commits.
- A spike PR is only ever opened as a draft. Never mark it ready for review and
  never merge it.
- No walkthrough is needed for a spike.
- When results from a spike are adopted on a normal branch, do not copy the
  spike code. Re-implement it under the rules above, including the walkthrough.

## Format and API files — flag before changing

Changing these files changes the format, the ontology or the public API, with
consequences for every tool that reads or writes packages. Always flag before
touching them, and change them only with explicit instruction. See "Format and
API changes" in [development-guide.md](development-guide.md).

| File                                   | Why                                                                                                                       |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| `spec/SPEC.md`                         | The format specification (RFC 2119), versioned deliberately                                                               |
| `src/mava_exchange/profile/shapes.ttl` | The MAVA profile rules: changing them changes what a valid package is                                                     |
| `spec/mava.ttl`                        | The ontology: adding or renaming terms is a breaking change for consumers                                                 |
| `src/mava_exchange/tracks.py`          | The public track types (`ObservationSeries`, `AnnotationSeries`, `AnnotationListSeries`, `RegionSeries`, `DimensionSpec`) |
| `src/mava_exchange/__init__.py`        | Public exports: only add here, never remove without a deprecation cycle                                                   |

## Development commands

```bash
just test          # run pytest (with coverage gate)
just lint          # ruff check
just typecheck     # mypy strict
just audit         # pip-audit vulnerability scan
just format        # treefmt (ruff + prettier + typos + yamllint)
just build         # uv build
just build-docs    # sphinx + pylode
just rocrate-validate <pkg>  # roc-validator: RO-Crate 1.3 checks (needs network)
```

All commands assume `uv` is available. In the Nix dev shell:
`just develop just <target>`.

## Adding a new track type

Use `/project:add-track-type` — it encodes the complete safe workflow:

1. Check the ontology (`spec/mava.ttl`) for existing patterns
2. Add the class to `tracks.py` following the dataclass conventions
3. Export from `__init__.py`
4. Add the type to `crate.py` and to the three places in
   `src/mava_exchange/profile/shapes.ttl` that list the series classes
5. Add a roundtrip test: write → `validate_mediapkg` → no errors, and write →
   read → DataFrame matches
6. Run `just test` — must pass before done
7. Flag if a new ontology term is needed

## Validator

`validate_mediapkg(path)` (in `validate.py`) checks a package against the spec
and the MAVA profile. The tests check written packages with it: if you change
the writer or the validator, run the full test suite. A test that now fails
means a format contract was broken.

## Conventions

- Python 3.12+, type hints required on all public functions
- Dataclasses for data-holding types (no attrs, no pydantic)
- No external HTTP calls, no global state
- Parquet column names must match the `DimensionSpec.name` values exactly
- `start_seconds` is always the first column in every track DataFrame
- `end_seconds` is required in AnnotationSeries and AnnotationListSeries but
  absent in ObservationSeries
- Test fixtures live in `tests/conftest.py` — add shared fixtures there, not
  inline
- Never delete existing tests without a reason
- Only ever tighten the validator's checks, never weaken them

## Format version

The current format version is `0.3`. How to bump it, and how it differs from the
package version, is in "Format and API changes" and "Releasing" in
[development-guide.md](development-guide.md).
