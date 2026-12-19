# 1. A package is a ZIP of Parquet files

**Status:** accepted (format 0.1)

## Context

A package holds the annotations of one or more videos, each with several series
of different shapes (scores, intervals, labels, boxes), and the metadata that
describes them. It is sent between tools, so its size matters.

## Decision

A package is a ZIP archive with one Parquet file per series per video, plus the
metadata file.

- **ZIP, not a single Parquet file:** one Parquet file cannot hold several
  videos with series of different schemas, nor package-level metadata. ZIP is
  supported everywhere, allows reading one file without unpacking the rest, and
  compresses on top of Parquet.
- **Parquet, not Arrow IPC:** Parquet compresses better and is supported more
  widely. Arrow IPC is faster to write but gives larger files. For an
  interchange format the transfer size matters more. Tools may still use Arrow
  internally.

## Consequences

- Reading one series needs only its Parquet file.
- The metadata must say which file is which series of which video (see
  [decision 6](0006-ro-crate-profile)).
