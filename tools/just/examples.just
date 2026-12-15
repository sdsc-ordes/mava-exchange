set positional-arguments
set shell := ["bash", "-cue"]

root_dir := `git rev-parse --show-toplevel`

# Checkout of the private media repository (raw TIBAVA exports and clips).
media := env("MAVA_MEDIA", root_dir / "examples" / "media")
media_repo := "https://github.com/sdsc-ordes/mava-exchange-media.git"

default:
    just --list --unsorted -f "{{source_file()}}"

# (maintainers) Clone or update the private media repository (needs access).
fetch:
    if [ -d "{{media}}/.git" ]; then git -C "{{media}}" pull --ff-only; \
    else git clone "{{media_repo}}" "{{media}}"; fi
    git -C "{{media}}" lfs pull

# (maintainers) Rebuild examples/input/ from the raw exports, as decided in examples/sources.yml.
extract:
    cd "{{root_dir}}" && MAVA_MEDIA="{{media}}" uv run examples/scripts/extract_segment.py
    cd "{{root_dir}}" && just format examples/input

# (maintainers) Re-cut the clips in the media repository (needs ffmpeg; changes their checksums).
cut-clips:
    cd "{{root_dir}}" && MAVA_MEDIA="{{media}}" uv run examples/scripts/cut_clips.py

# Write the example package's metadata as readable files: manifest.json, manifest.ttl, ro-crate-metadata.json.
extract-manifest:
    cd "{{root_dir}}" && uv run python -c 'import sys, zipfile; sys.stdout.buffer.write(zipfile.ZipFile(sys.argv[1]).read("manifest.json"))' \
        examples/output/corpus.mediapkg > examples/output/manifest.json
    cd "{{root_dir}}" && uv run python -c 'import sys, zipfile; sys.stdout.buffer.write(zipfile.ZipFile(sys.argv[1]).read("ro-crate-metadata.json"))' \
        examples/output/corpus.mediapkg > examples/output/ro-crate-metadata.json
    cd "{{root_dir}}" && uv run mediapkg-inspect examples/output/corpus.mediapkg --format turtle \
        > examples/output/manifest.ttl

# (CI) Check corpus.mediapkg: the manifest files match it, it is valid, it is up to date.
verify:
    cd "{{root_dir}}" && just examples::extract-manifest
    cd "{{root_dir}}" && git diff --exit-code -- examples/output/manifest.json examples/output/manifest.ttl examples/output/ro-crate-metadata.json
    cd "{{root_dir}}" && uv run mediapkg-validate examples/output/corpus.mediapkg
    cd "{{root_dir}}" && just example
    cd "{{root_dir}}" && git diff --exit-code -- examples/output/manifest.json examples/output/manifest.ttl examples/output/ro-crate-metadata.json
    @echo "✓ example corpus is valid, current with the code, and its views match"

# (maintainers) Rebuild input and corpus, and fail if they differ from what is committed.
check: extract
    cd "{{root_dir}}" && just example
    cd "{{root_dir}}" && uv run mediapkg-validate examples/output/corpus.mediapkg
    cd "{{root_dir}}" && git diff --exit-code --stat -- examples/input examples/output \
        && test -z "$(git status --porcelain -- examples/input)" \
        && echo "✓ examples reproduce exactly"
