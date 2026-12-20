# 11. Names are free text, files are named by `fileName`

**Status:** accepted (2026-12-20)

## Context

Tools name their tracks freely. Names repeat (two tracks called "Shots") and use
any characters, such as Chinese. Until now the track name was also the track's
key and its file name in the package, so it had to be unique and safe.

## Decision

- `name` is the track name as the tool has it: free text, not unique.
- `fileName` is the track's key and its file name, without `.parquet`. It is a
  safe name and unique within a video. The same `fileName` in several videos is
  the same track.
- Parents and sources refer to other tracks by `fileName`.
- A tool that exports the same tracks again should give them the same
  `fileName`. When a tool sets none, the reference writer derives it from the
  name and numbers repeats within a video (`shots`, `shots-2`).

## Alternatives considered

- **A UUID per track as the key:** tools have one, but it is not readable as a
  file name. It can be added later, for example as an `identifier`.
- **Free-text file names:** they break on some file systems and in paths.

## Consequences

- Derived file names depend on the order of the tracks: a tool that reorders two
  tracks with the same name swaps their file names, unless it sets them itself.
