"""
The .mediapkg format as an RO-Crate: names, IRIs and files shared by the
writer, the validator and the reader.
"""

from pathlib import Path

#: The RO-Crate metadata file at the root of the package.
CRATE_METADATA = "ro-crate-metadata.json"

#: RO-Crate version the metadata file conforms to.
RO_CRATE_SPEC = "https://w3id.org/ro/crate/1.2"

#: MAVA profile the root data entity conforms to.
PROFILE_VERSION = "0.3"
PROFILE_IRI = f"https://w3id.org/mava/profile/{PROFILE_VERSION}"

#: SHACL shapes of the MAVA profile (package data).
PROFILE_SHAPES = Path(__file__).resolve().parent / "profile" / "shapes.ttl"
