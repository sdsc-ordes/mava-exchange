"""Guard against the namespace in the code drifting from the ontology."""

from pathlib import Path
from typing import get_args

import rdflib
from rdflib import URIRef
from rdflib.namespace import OWL, RDF, SH

from mava_exchange.crate import MAVA_CONTEXT, PROFILE_SHAPES
from mava_exchange.namespaces import MAVA_NS
from mava_exchange.tracks import Track

#: Namespace of the profile's shapes (mp: in shapes.ttl).
PROFILE_SHAPES_NS = "https://w3id.org/mava/profile/0.3/shapes#"

ROOT = Path(__file__).resolve().parents[1]


def test_ontology_defines_terms_in_code_namespace():
    """The ontology defines its classes in the namespace the code uses."""
    g = rdflib.Graph().parse(ROOT / "spec" / "mava.ttl", format="turtle")
    assert (URIRef(MAVA_NS + "MediaPackage"), RDF.type, OWL.Class) in g


def test_mava_terms_in_the_crate_context_are_defined_in_the_ontology():
    """Every mava: term the crate context uses is defined in spec/mava.ttl."""
    g = rdflib.Graph().parse(ROOT / "spec" / "mava.ttl", format="turtle")
    iris = [d["@id"] if isinstance(d, dict) else d for d in MAVA_CONTEXT.values()]
    mava_terms = [iri.removeprefix("mava:") for iri in iris if iri.startswith("mava:")]
    assert mava_terms, "the context uses no mava: terms"
    undefined = [t for t in mava_terms if (URIRef(MAVA_NS + t), RDF.type, None) not in g]
    assert undefined == []


def test_every_track_type_has_a_context_term_and_a_series_shape():
    """A track type must be in the crate context and targeted by the series shape."""
    shapes = rdflib.Graph().parse(PROFILE_SHAPES, format="turtle")
    targets = set(shapes.objects(URIRef(PROFILE_SHAPES_NS + "Series"), SH.targetClass))
    for track_class in get_args(Track):
        track_type = track_class.__dataclass_fields__["type"].default
        term = track_type.removeprefix("mava:")
        assert MAVA_CONTEXT.get(term) == track_type, f"{term} missing in MAVA_CONTEXT"
        assert URIRef(MAVA_NS + term) in targets, f"{term} missing in the series shape"
