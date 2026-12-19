# 3. Time is given in seconds, as start and end

**Status:** accepted (format 0.1)

## Context

Every row is anchored in time on its video. Tools display times differently
(seconds, frames, timecodes such as `HH:MM:SS.ms`) and need to query them, for
example "which annotations overlap second X?".

## Decision

- Times are seconds from the start of the video, in `start_seconds` and, for
  intervals, `end_seconds`.
- **End, not duration:** "overlaps X" is
  `start_seconds <= X AND end_seconds >= X`. With a duration, every query would
  have to compute `start + duration`. The duration is simply `end - start`.
- **No timecode columns:** timecodes follow from seconds, add no information,
  make files larger and can contradict the seconds. Tools compute them for
  display.

## Consequences

- One time base for all tools. Frames and timecodes are derived when needed.
