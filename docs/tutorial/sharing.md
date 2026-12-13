# Sharing Packages: License and Video

This page is for groups that share annotations with each other, for example two
university departments. It covers two questions: how to state the terms of use,
and whether to put the video file into the package.

## State the terms of use

Every package needs a license. The writer has no default: you must say how the
package may be used.

If the annotations are public, give a license URL:

```python
MediaPackageWriter("talks.mediapkg",
                   license="https://creativecommons.org/licenses/by/4.0/")
```

If you share under your own agreement, write the terms as text:

```python
MediaPackageWriter(
    "talks.mediapkg",
    license="Internal research use between the Department of Media Studies "
            "and the Department of Linguistics. No redistribution.",
)
```

The text is stored as a small license entity (`#license`) in
`ro-crate-metadata.json`. RO-Crate 1.2 allows a license to be a description of
how the package may be used, so such a package is still a valid RO-Crate.

Keep the text short and concrete: who may use the data, for what, and whether
they may pass it on. If there is a written agreement, name it.

## Should the video go into the package?

By default the video file stays outside the package. `src` says where it is: a
URL, a file name or an internal id. This is the right choice when:

- both sides already have the video (for example the same archive);
- the video is large and only the annotations change;
- you may not pass the video on.

Put the video into the package when the receiver has no other way to get it, and
you are allowed to share it.

```python
from pathlib import Path
from mava_exchange import MediaPackageWriter

with MediaPackageWriter(
    "talk-with-video.mediapkg",
    license="Internal research use between departments X and Y. No redistribution.",
) as w:
    w.add_video(
        "talk_001",
        src="talk_001.mp4",
        file=Path("videos/talk_001.mp4"),
        file_license="(c) Broadcaster. Use for research only. Do not publish.",
    )
    w.add_track("talk_001", transcript_track, transcript_df)
```

### The video can have its own license

The annotations are often yours, while the video belongs to someone else, for
example a broadcaster. `file_license` gives the video file its own terms (a URL
or text). The package license then covers the annotations, and the video license
covers the video. Without `file_license`, the package license applies to the
video too.

### Size

- The video is stored uncompressed in the ZIP: video formats are already
  compressed, so compressing again only costs time.
- The package is about as large as the video plus the annotations.
- Files over 4 GB are written in ZIP64 format. Current unzip tools and Python
  read it.
- The writer and reader stream the video, so it is never fully in memory.

## Check a package you received

Validate it first. For an included video, this also checks that the file is
there and that its `sha256` matches, so you know it arrived complete and
unchanged:

```bash
mediapkg-validate talk-with-video.mediapkg
```

Then look at the terms and the video:

```python
import shutil
from mava_exchange import MediaPackageReader

with MediaPackageReader("talk-with-video.mediapkg") as r:
    # Terms of use of the package
    root = r.index.root
    print(r.index.get(root["license"]))
    # {'@id': '#license', '@type': 'CreativeWork', 'name': 'Terms of use',
    #  'description': 'Internal research use between departments X and Y. ...'}

    # The video file, if included
    meta = r.video_meta("talk_001")
    if "file" in meta:
        print(meta["file"], meta["sha256"], meta["size_bytes"])
        with r.open_video("talk_001") as src, open("talk_001.mp4", "wb") as dst:
            shutil.copyfileobj(src, dst)
    else:
        print("The video is not included. Get it from:", meta["src"])
```

If the video file has its own license, it is on the video file entity:

```python
with MediaPackageReader("talk-with-video.mediapkg") as r:
    video = next(v for v in r.index.videos() if v["@id"] == "#talk_001")
    video_file = r.index.get(video["encoding"])
    print(r.index.get(video_file.get("license")))
    # {'@id': '#license/talk_001', '@type': 'CreativeWork', 'name': 'Terms of use',
    #  'description': '(c) Broadcaster. Use for research only. Do not publish.'}
```

## Summary

| Situation                                  | What to do                               |
| ------------------------------------------ | ---------------------------------------- |
| Annotations are public                     | `license=` a license URL                 |
| Sharing under an agreement                 | `license=` the terms as text             |
| Receiver has the video already             | Leave the video out (default)            |
| Receiver needs the video and you may share | `file=` the video                        |
| The video has other terms than the data    | `file_license=` the video's terms        |
| Check what you received                    | `mediapkg-validate`, then `video_meta()` |
