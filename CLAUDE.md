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

## Human core — do not modify without explicit instruction

These files encode deliberate design decisions. Changing them has downstream
consequences (breaking changes to the format, ontology, or public API). Always
flag before touching.

| File                            | Why it's human-owned                                                                                                                                                 |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `spec/SPEC.md`                  | Formal RFC 2119 format specification — versioned deliberately                                                                                                        |
| `spec/mava.ttl`                 | RDF ontology — adding/renaming terms is a breaking change for consumers                                                                                              |
| `spec/mava.shacl.ttl`           | SHACL constraint shapes for RDF exports — must stay in sync with the ontology                                                                                        |
| `src/mava_exchange/tracks.py`   | Public type hierarchy (`ObservationSeries`, `AnnotationSeries`, `AnnotationListSeries`, `DimensionSpec`) — changing signatures or semantics is a breaking API change |
| `src/mava_exchange/__init__.py` | Public exports — only add here, never remove without a deprecation cycle                                                                                             |

## AI-delegatable surface

Agents may draft changes to these files. Tests and guard layers catch
regressions, but the author must still review and own every line (see
`AI_POLICY.md`).

- `src/mava_exchange/writer.py` — MediaPackageWriter implementation
- `src/mava_exchange/reader.py` — MediaPackageReader implementation
- `src/mava_exchange/cli.py` — CLI entry points (`mediapkg-inspect`,
  `mediapkg-validate`)
- `src/mava_exchange/validate.py` — validation logic (but: `validate_mediapkg`
  is the correctness oracle — don't weaken its checks)
- `tests/` — extend freely; never delete existing tests without justification
- `docs/` — prose, examples, tutorials

## Development commands

```bash
just test          # run pytest (with coverage gate)
just lint          # ruff check
just typecheck     # mypy strict
just audit         # pip-audit vulnerability scan
just format        # treefmt (ruff + prettier + typos + yamllint)
just build         # uv build
just build-docs    # sphinx + pylode
```

All commands assume `uv` is available. In the Nix dev shell:
`just develop just <target>`.

## Adding a new track type

Use `/project:add-track-type` — it encodes the complete safe workflow:

1. Check the ontology (`spec/mava.ttl`) for existing patterns
2. Add the class to `tracks.py` following the dataclass conventions
3. Export from `__init__.py`
4. Add a roundtrip test: write → `validate_mediapkg` → no errors, and write →
   read → DataFrame matches
5. Run `just test` — must pass before done
6. Flag if a new ontology term is needed

## Checking spec compliance

Use `/project:check-spec-compliance` on any PR touching `writer.py`,
`reader.py`, or `validate.py`.

## Correctness oracle

`validate_mediapkg(path)` (in `validate.py`) is the ground truth for what a
valid `.mediapkg` looks like. The tests check written packages with it. If you
change the validator, run the full test suite — a test that now fails means a
format contract was broken.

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

## Format version

The current format version is `0.3`: the version of the MAVA profile that
`ro-crate-metadata.json` conforms to (`PROFILE_VERSION` in `crate.py`). Bumping
it requires a change to `SPEC.md`, the profile IRI and `mp:` namespace in
`src/mava_exchange/profile/shapes.ttl`, and a migration note in `CHANGELOG.md`.

The package version (`version` in `pyproject.toml`) is separate. When releasing,
bump it together with `version` and `date-released` in `CITATION.cff`;
`tests/test_version.py` fails if they drift.
