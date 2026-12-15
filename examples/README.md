# Examples

A real-data example corpus for the `.mediapkg` format: two short excerpts
annotated in [TIBAVA](https://service.tib.eu/tibava).

| Video          | Excerpt                              | Shows                                                                 |
| -------------- | ------------------------------------ | --------------------------------------------------------------------- |
| `tagesschau`   | 0–90 s of _Tagesschau_, 15 July 2014 | Track hierarchy: shots, shot sizes, transcript, emotions, derivations |
| `silent_child` | 85–105.2 s of _The Silent Child_     | Face bounding boxes (`RegionSeries`) and person presence              |

## Build the corpus

```bash
just example               # examples/input/ -> examples/output/corpus.mediapkg
```

Anyone can run this: it only needs the committed `examples/input/`.

## How the examples are made

```mermaid
flowchart LR
    media["examples/media/ (private: TIBAVA exports, clips)"]
    sources["examples/sources.yml (what to extract)"]
    input["examples/input/"]
    corpus["examples/output/corpus.mediapkg"]
    media -->|"just examples::extract"| input
    sources --> input
    input -->|"just example"| corpus
```

| Where                                 | What                                                                                                                 | Public |
| ------------------------------------- | -------------------------------------------------------------------------------------------------------------------- | ------ |
| `examples/sources.yml`                | Every curation decision: excerpts, included tracks, titles, derivations; the package's name, description and license | yes    |
| `examples/scripts/`                   | `extract_segment.py`, `cut_clips.py`, `build_mediapkg.py`: carry them out                                            | yes    |
| `examples/input/`, `examples/output/` | Generated: never edit by hand, the next rebuild would undo it                                                        | yes    |
| `examples/media/`                     | Checkout of the private media repository: raw exports and the video clips                                            | **no** |

The raw exports and clips are copyrighted and show identifiable people, so they
live in the private repository
[`sdsc-ordes/mava-exchange-media`](https://github.com/sdsc-ordes/mava-exchange-media)
and are never committed here (`examples/media/` is gitignored). Ask the
maintainers for access.

The annotations refer to the clips (`videos/<id>.mp4` in the media repository),
not to the full source videos: times start at 0 at the start of each clip, and
the clips are the files to load in the viewer.

### Rebuilding from the raw exports (maintainers)

```bash
just examples::fetch       # clone the media repository into examples/media/
just examples::check       # extract + build + validate, fail if anything changed
```

To change the examples, edit `examples/sources.yml` (or the scripts), run
`just examples::extract` and `just example`, and commit the changed input and
corpus together with the change. To use an existing checkout of the media
repository elsewhere, set `MAVA_MEDIA=/path/to/mava-exchange-media`.

`just examples::cut-clips` re-cuts the clips from the full source videos. A
re-cut clip is re-encoded, so its checksum changes even when its frames don't:
only re-cut when an excerpt changes, then update `SHA256SUMS` in the media
repository and commit there.

### Raw TIBAVA exports

Each source needs two exports from TIBAVA, unpacked into
`examples/media/raw/<id>/` (gitignored in the media repository too):

<table>
<tr>
<td width="50%"><strong>Export project → <em>Include video</em></strong> produces <code>raw_data/</code>: the timeline tree, typed plugin results, result blobs, and the source video.</td>
<td width="50%"><strong>Individual CSVs → <em>Use seconds</em></strong> produces the per-track <code>tsv/</code> files. Both are needed: the project export only references hand-made annotation segments by ID; their times and labels are only in the CSVs.</td>
</tr>
<tr>
<td><img src="img/tibava_project_export.png" width="360" alt="TIBAVA Export project dialog with Include video checked"></td>
<td><img src="img/tibava_tsv_export.png" width="360" alt="TIBAVA Individual CSVs dialog with Use seconds checked"></td>
</tr>
</table>

```
raw/<id>/
  raw_data/                    # from "Export project" (Include video)
    <hash>.mp4                 #   the full source video (cut_clips.py reads this)
    video.yml                  #   width, height, fps, duration, file (=<hash>), ext
    timelines.yml              #   the track tree (parent_id, node type)
    plugin_run_results.yml     #   typed results (SCALAR, SHOTS, TYPE_BBOXES, …)
    data/                      #   result blobs (zips) referenced by data_id
  tsv/                         # from "Individual CSVs" (Use seconds)
    <Track Name>.tsv           #   per-track rows, one file per timeline node
```

## Input format (`examples/input/<id>/`)

The interface between extraction and the build. Written by `extract_segment.py`,
read by `build_mediapkg.py`.

| File          | Content                                                                                                                                                                                  |
| ------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `video.yml`   | `id`, `src` (clip file name), `title`, `width` / `height` / `fps` of the clip, `duration_seconds`, and `source_window` (where the clip was cut from the source; not yet in the manifest) |
| `tracks.yml`  | One entry per track: `type`, `description`, `parent`, and where they apply `sampling_interval_seconds`, `dimensions`, `derived_from` / `method`, `tool_data_model`                       |
| `<track>.tsv` | The track's rows, tab-separated, times in seconds from the clip start (see below)                                                                                                        |

TSV columns per track type:

- **ObservationSeries:** `start in seconds`, `annotations` (one number, or a
  vector such as `[r g b]` for several dimensions)
- **AnnotationSeries:** `start in seconds`, `duration in seconds`, `annotations`
  (a JSON list of labels, or empty)
- **RegionSeries:** `start in seconds`, `x`, `y`, `w`, `h` (normalized to
  `[0,1]` of the frame), `det_score`, `cluster_id` (`-1` if unclustered),
  `label`
