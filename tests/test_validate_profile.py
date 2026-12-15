"""Tests for the MAVA profile check of ro-crate-metadata.json (SHACL shapes, offline)."""

import json
import zipfile

import pytest
from rdflib import Graph, URIRef
from rdflib.namespace import SH

from mava_exchange.crate import (
    CRATE_METADATA,
    MAVA_CONTEXT,
    PROFILE_IRI,
    PROFILE_SHAPES,
)
from mava_exchange.jsonld import RO_CRATE_CONTEXT
from mava_exchange.validate import validate_mediapkg

PACKAGE_UUID = "urn:uuid:6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41"


def _video(video_id: str = "v001", position: object = 0) -> dict:
    """A VideoObject entity #<video_id> with the given position (None: without)."""
    video = {"@id": f"#{video_id}", "@type": "VideoObject", "name": video_id,
             "contentUrl": f"https://example.org/{video_id}.mp4"}
    if position is not None:
        video["position"] = position
    return video


def _crate(*, conforms: bool = True, uuid_value: str = PACKAGE_UUID,
           licensed: bool = True, videos: tuple[dict, ...] = (_video(),),
           about: list[dict] | None = None) -> dict:
    """
    A minimal crate: metadata descriptor, root data entity, package id and videos.

    The root is about all videos, or about ``about`` when given.
    """
    root = {"@id": "./", "@type": "Dataset", "identifier": {"@id": "#package-id"}}
    if conforms:
        root["conformsTo"] = {"@id": PROFILE_IRI}
    if licensed:
        root["license"] = {"@id": "https://creativecommons.org/licenses/by/4.0/"}
    if about is None:
        about = [{"@id": video["@id"]} for video in videos]
    if about:
        root["about"] = about
    graph = [
        {
            "@id": CRATE_METADATA,
            "@type": "CreativeWork",
            "conformsTo": {"@id": "https://w3id.org/ro/crate/1.2"},
            "about": {"@id": "./"},
        },
        root,
        {"@id": "#package-id", "@type": "PropertyValue", "value": uuid_value},
        *videos,
    ]
    return {"@context": [RO_CRATE_CONTEXT, MAVA_CONTEXT], "@graph": graph}


def _replace_crate(pkg_path, text: str | None) -> None:
    """Rewrite the package with another ro-crate-metadata.json (None: without one)."""
    with zipfile.ZipFile(pkg_path) as zf:
        entries = {n: zf.read(n) for n in zf.namelist() if n != CRATE_METADATA}
    with zipfile.ZipFile(pkg_path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
        if text is not None:
            zf.writestr(CRATE_METADATA, text)


def test_written_crate_conforms_to_the_profile(single_video_pkg, no_network):
    """The crate the writer produces passes the profile check."""
    result = validate_mediapkg(single_video_pkg)
    assert result.valid, result.summary()


def test_minimal_conforming_crate_is_valid(single_video_pkg, no_network):
    """A hand-written crate with profile and package UUID gives no error."""
    _replace_crate(single_video_pkg, json.dumps(_crate()))
    result = validate_mediapkg(single_video_pkg)
    assert result.valid, result.summary()


def test_root_not_conforming_to_the_profile_is_an_error(single_video_pkg, no_network):
    """A root data entity without the MAVA profile in conformsTo is an error on './'."""
    _replace_crate(single_video_pkg, json.dumps(_crate(conforms=False)))
    result = validate_mediapkg(single_video_pkg)
    assert not result.valid
    assert any("./: The root data entity MUST conform to" in e for e in result.errors)


def test_package_id_that_is_not_a_urn_uuid_is_an_error(single_video_pkg, no_network):
    """An identifier value other than urn:uuid:<uuid> is an error on './'."""
    _replace_crate(single_video_pkg, json.dumps(_crate(uuid_value="package-1")))
    result = validate_mediapkg(single_video_pkg)
    assert any("./: The root data entity MUST have an identifier" in e for e in result.errors)


def test_root_without_license_is_an_error(single_video_pkg, no_network):
    """A root data entity without a license is an error on './'."""
    _replace_crate(single_video_pkg, json.dumps(_crate(licensed=False)))
    result = validate_mediapkg(single_video_pkg)
    assert any("./: The root data entity MUST have a license" in e for e in result.errors)


def test_root_without_video_is_an_error(single_video_pkg, no_network):
    """A root data entity that is about no video is an error on './'."""
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=())))
    result = validate_mediapkg(single_video_pkg)
    assert any("./: The root data entity MUST be about at least one video" in e
               for e in result.errors)


def test_root_about_something_else_than_a_video_is_an_error(single_video_pkg, no_network):
    """A root data entity about an entity that is not a VideoObject is an error on './'."""
    person = {"@id": "#someone", "@type": "Person", "name": "Someone"}
    crate = _crate(about=[{"@id": "#v001"}, {"@id": "#someone"}])
    crate["@graph"].append(person)
    _replace_crate(single_video_pkg, json.dumps(crate))
    result = validate_mediapkg(single_video_pkg)
    assert any("./: The root data entity MUST only be about VideoObjects" in e
               for e in result.errors)


def test_video_without_content_url_is_an_error(single_video_pkg, no_network):
    """A VideoObject without contentUrl is an error on the video."""
    video = {k: v for k, v in _video().items() if k != "contentUrl"}
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=(video,))))
    result = validate_mediapkg(single_video_pkg)
    assert any("#v001: A VideoObject MUST have exactly one contentUrl" in e
               for e in result.errors)


def test_frame_rate_that_is_not_a_decimal_is_an_error(single_video_pkg, no_network):
    """A frameRate that is not a decimal number is an error on the video."""
    video = {**_video(), "frameRate": "fast"}
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=(video,))))
    result = validate_mediapkg(single_video_pkg)
    assert any("#v001: A VideoObject MAY have one frameRate" in e for e in result.errors)


def test_several_videos_in_order_are_valid(single_video_pkg, no_network):
    """Videos with positions 0, 1, 2 (in any JSON order) give no error."""
    videos = (_video("v003", 2), _video("v001", 0), _video("v002", 1))
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=videos)))
    result = validate_mediapkg(single_video_pkg)
    assert result.valid, result.summary()


def test_videos_without_positions_are_valid(single_video_pkg, no_network):
    """position is optional: videos without any position give no error."""
    videos = (_video("v001", None), _video("v002", None))
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=videos)))
    result = validate_mediapkg(single_video_pkg)
    assert result.valid, result.summary()


def test_some_videos_without_position_is_an_error(single_video_pkg, no_network):
    """All or none: when one video has a position, a video without one is an error."""
    videos = (_video("v001", 0), _video("v002", None))
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=videos)))
    result = validate_mediapkg(single_video_pkg)
    assert any("#v002: If one video has a position, all videos MUST have one" in e
               for e in result.errors)
    assert not any("#v001: If one video has a position" in e for e in result.errors)


@pytest.mark.parametrize("position", [-1, "0", 1.5])
def test_video_with_an_invalid_position_is_an_error(single_video_pkg, no_network, position):
    """A negative, text or non-integer position is an error on the video."""
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=(_video("v001", position),))))
    result = validate_mediapkg(single_video_pkg)
    assert any("#v001: A VideoObject MAY have one position, an integer >= 0" in e
               for e in result.errors)


@pytest.mark.parametrize("positions", [(0, 2), (1, 2), (5, 0)])
def test_video_positions_with_gaps_are_valid(single_video_pkg, no_network, positions):
    """Gaps are allowed, and positions need not start at 0: they only sort the videos."""
    videos = tuple(_video(f"v00{i + 1}", p) for i, p in enumerate(positions))
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=videos)))
    result = validate_mediapkg(single_video_pkg)
    assert result.valid, result.summary()


def test_duplicate_video_positions_are_an_error(single_video_pkg, no_network):
    """Two videos with the same position: both are reported, the third is not."""
    videos = (_video("v001", 0), _video("v002", 1), _video("v003", 1))
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=videos)))
    result = validate_mediapkg(single_video_pkg)
    reported = [video_id for video_id in ("#v001", "#v002", "#v003")
                if any(f"{video_id}: Video positions MUST be unique" in e for e in result.errors)]
    assert reported == ["#v002", "#v003"]


def test_video_not_in_the_root_about_is_an_error(single_video_pkg, no_network):
    """A VideoObject the root data entity is not about is an error on that video."""
    videos = (_video("v001", 0), _video("v002", 1))
    crate = _crate(videos=videos, about=[{"@id": "#v001"}])
    _replace_crate(single_video_pkg, json.dumps(crate))
    result = validate_mediapkg(single_video_pkg)
    assert any("#v002: A VideoObject MUST be listed in the root data entity's about" in e
               for e in result.errors)
    assert not any("#v001: A VideoObject MUST be listed" in e for e in result.errors)


def test_unsupported_context_is_a_validation_error(single_video_pkg, no_network):
    """An unbundled context is reported as an error, not raised, and not fetched."""
    crate = {**_crate(), "@context": "https://example.org/context"}
    _replace_crate(single_video_pkg, json.dumps(crate))
    result = validate_mediapkg(single_video_pkg)
    assert any(f"{CRATE_METADATA}: Unsupported @context" in e for e in result.errors)


def test_crate_that_is_not_json_is_a_validation_error(single_video_pkg, no_network):
    """ro-crate-metadata.json that is not valid JSON is reported as an error."""
    _replace_crate(single_video_pkg, "{not json")
    result = validate_mediapkg(single_video_pkg)
    assert any(f"{CRATE_METADATA} is not valid JSON" in e for e in result.errors)


def test_crate_that_is_not_a_json_object_is_a_validation_error(single_video_pkg, no_network):
    """ro-crate-metadata.json that is JSON but not an object is reported as an error."""
    _replace_crate(single_video_pkg, "[1, 2, 3]")
    result = validate_mediapkg(single_video_pkg)
    assert any(f"{CRATE_METADATA}: must be a JSON object" in e for e in result.errors)


def test_package_without_crate_has_no_profile_check(single_video_pkg, no_network):
    """A 0.2 package without ro-crate-metadata.json validates as before."""
    _replace_crate(single_video_pkg, None)
    result = validate_mediapkg(single_video_pkg)
    assert result.valid, result.summary()
    assert not any(CRATE_METADATA in e for e in result.errors)


def test_shapes_require_the_profile_iri_the_writer_writes():
    """The profile IRI in the shapes and in the writer are the same (no drift)."""
    shapes = Graph().parse(PROFILE_SHAPES, format="turtle")
    assert URIRef(PROFILE_IRI) in set(shapes.objects(None, SH.hasValue))
