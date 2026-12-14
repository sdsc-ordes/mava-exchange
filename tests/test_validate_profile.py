"""Tests for the MAVA profile check of ro-crate-metadata.json (SHACL shapes, offline)."""

import json
import zipfile

from mava_exchange.jsonld import RO_CRATE_CONTEXT
from mava_exchange.validate import CRATE_METADATA, validate_mediapkg

MAVA_PROFILE = "https://w3id.org/mava/profile/0.3"


def _crate(**root_properties) -> dict:
    """A minimal crate: the metadata descriptor and a root data entity."""
    return {
        "@context": RO_CRATE_CONTEXT,
        "@graph": [
            {
                "@id": CRATE_METADATA,
                "@type": "CreativeWork",
                "conformsTo": {"@id": "https://w3id.org/ro/crate/1.2"},
                "about": {"@id": "./"},
            },
            {"@id": "./", "@type": "Dataset", **root_properties},
        ],
    }


def _add_to_package(pkg_path, text: str) -> None:
    """Add ro-crate-metadata.json to an existing (0.2) package."""
    with zipfile.ZipFile(pkg_path, "a") as zf:
        zf.writestr(CRATE_METADATA, text)


def test_crate_conforming_to_the_profile_is_valid(single_video_pkg, no_network):
    """A root data entity that conforms to the MAVA profile gives no error."""
    _add_to_package(single_video_pkg,
                    json.dumps(_crate(conformsTo={"@id": MAVA_PROFILE})))
    result = validate_mediapkg(single_video_pkg)
    assert result.valid, result.summary()


def test_root_not_conforming_to_the_profile_is_an_error(single_video_pkg, no_network):
    """A root data entity without the MAVA profile in conformsTo is an error on './'."""
    _add_to_package(single_video_pkg, json.dumps(_crate()))
    result = validate_mediapkg(single_video_pkg)
    assert not result.valid
    assert any("./: The root data entity MUST conform to" in e for e in result.errors)


def test_unsupported_context_is_a_validation_error(single_video_pkg, no_network):
    """An unbundled context is reported as an error, not raised, and not fetched."""
    crate = {**_crate(conformsTo={"@id": MAVA_PROFILE}), "@context": "https://example.org/context"}
    _add_to_package(single_video_pkg, json.dumps(crate))
    result = validate_mediapkg(single_video_pkg)
    assert any(f"{CRATE_METADATA}: Unsupported @context" in e for e in result.errors)


def test_crate_that_is_not_json_is_a_validation_error(single_video_pkg, no_network):
    """ro-crate-metadata.json that is not valid JSON is reported as an error."""
    _add_to_package(single_video_pkg, "{not json")
    result = validate_mediapkg(single_video_pkg)
    assert any(f"{CRATE_METADATA} is not valid JSON" in e for e in result.errors)


def test_crate_that_is_not_a_json_object_is_a_validation_error(single_video_pkg, no_network):
    """ro-crate-metadata.json that is JSON but not an object is reported as an error."""
    _add_to_package(single_video_pkg, "[1, 2, 3]")
    result = validate_mediapkg(single_video_pkg)
    assert any(f"{CRATE_METADATA}: must be a JSON object" in e for e in result.errors)


def test_package_without_crate_has_no_profile_check(single_video_pkg, no_network):
    """A 0.2 package without ro-crate-metadata.json validates as before."""
    result = validate_mediapkg(single_video_pkg)
    assert result.valid, result.summary()
    assert not any(CRATE_METADATA in e for e in result.errors)
