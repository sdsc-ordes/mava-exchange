### Development Guide

This guide documents our procedures and policies for project maintenance tasks,
including managing our conventions, pull/merge-requests, continuous integration,
releasing.

## Architecture

### Modules

Each module exposes a small public interface and hides how it works. The public
API is what `src/mava_exchange/__init__.py` exports.

```mermaid
graph TD
    subgraph CORE["Human core: changes are format or API decisions"]
        tracks["tracks.py<br/>ObservationSeries · AnnotationSeries ·<br/>AnnotationListSeries · RegionSeries · DimensionSpec"]
        spec["spec/<br/>SPEC.md · mava.ttl · mava.shacl.ttl"]
    end

    writer["writer.py<br/>MediaPackageWriter: add_video · add_track<br/>hides ZIP, Parquet, manifest JSON, row order"]
    reader["reader.py<br/>MediaPackageReader: read_track · read_video · manifest …<br/>hides ZIP parsing, pyarrow, track reconstruction"]
    rdf["rdf.py<br/>export_manifest_as_rdf<br/>hides rdflib graph, URI scheme"]
    validate["validate.py<br/>validate_mediapkg<br/>the correctness oracle"]
    cli["cli.py<br/>mediapkg-inspect · mediapkg-validate"]

    writer --> tracks
    reader --> tracks
    cli --> reader
    cli --> rdf
    cli --> validate
    validate -. "implements" .-> spec
```

The human core (plus `__init__.py`, whose exports are never removed without a
deprecation cycle) is listed with reasons in [CLAUDE.md](CLAUDE.md). The example
corpus and how it is built are described in
[examples/README.md](examples/README.md).

### Guard layers

Changes to the delegatable surface (writer, reader, rdf, cli, tests) are guarded
by contracts rather than by review alone:

```mermaid
flowchart TD
    change([Pull request])

    subgraph CI["CI: each a separate job, all must pass"]
        lint["Ruff, incl. Bandit security rules<br/>just lint"]
        mypy["mypy strict<br/>just typecheck"]
        test["pytest + hypothesis, 85% coverage<br/>just test"]
        audit["pip-audit<br/>just audit"]
        build["package build<br/>just build"]
    end

    oracle[("validate_mediapkg()<br/>spec oracle")]

    change --> lint & mypy & test & audit & build
    test <-->|"generated packages must pass"| oracle
```

The roundtrip property tests in `tests/test_roundtrip.py` generate random
packages and check them with `validate_mediapkg`: if a change to the writer
breaks the format, they fail. Weakening the validator would weaken every test
that relies on it, so its checks are only ever tightened.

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

   `tests/test_version.py` fails if `pyproject.toml` and `CITATION.cff` differ.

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
