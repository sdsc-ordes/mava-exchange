### Development Guide

This guide documents our procedures and policies for project maintenance tasks,
including managing our conventions, pull/merge-requests, continuous integration,
releasing.

## Commit Convention

We use the
[conventional commits](https://www.conventionalcommits.org/en/v1.0.0/)
specification for commit messages and pull/merge-request titles.

## Releasing

Publishing a GitHub release uploads the package to
[PyPI](https://pypi.org/project/mava-exchange/). The
[publish workflow](.github/workflows/publish.yaml) runs the tests, builds the
package and uploads it. PyPI uploads are permanent: a version number can never
be uploaded twice, so check the steps before publishing.

1. In a pull request, bump the version in all of these places together:
   - `version` in `pyproject.toml` (the package version; `__version__` is read
     from it),
   - `version` and `date-released` in `CITATION.cff`,
   - `uv.lock`: run `uv lock`, which records the new project version,
   - a new `## [x.y.z] - YYYY-MM-DD` section in `CHANGELOG.md`, moving the
     entries from `[Unreleased]` into it, plus the compare links at the bottom
     (`[Unreleased]` now starts at `vx.y.z`, and a new `[x.y.z]` link).

   `tests/test_version.py` fails if `pyproject.toml` and `CITATION.cff` differ,
   or if `CHANGELOG.md` has no section for the new version.

   Do **not** bump `owl:versionInfo` in `spec/mava.ttl` with the package. It is
   the ontology's own version and changes only when the ontology changes.

2. Merge the pull request into `main`.
3. On GitHub, create a release from `main` with the tag `vx.y.z`. The workflow
   refuses to publish if the tag does not match the version in `pyproject.toml`.
4. Check that the new version appears on PyPI.

The format version (`FORMAT_VERSION` in `writer.py`) is separate from the
package version. Changing it is a format change; see `CLAUDE.md`.

### One-time setup

A maintainer with owner access to both must do this once, before the first
release through the workflow.

- **PyPI:** in the `mava-exchange` project settings, under _Publishing_, add a
  GitHub trusted publisher: owner `sdsc-ordes`, repository `mava-exchange`,
  workflow `publish.yaml`, environment `pypi`.
- **GitHub:** in the repository settings, create an environment named `pypi`.
  Optionally require a reviewer, so every upload needs a second click.
