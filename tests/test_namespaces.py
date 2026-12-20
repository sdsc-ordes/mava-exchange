"""Guard against the namespace in the code drifting from the ontology."""

from pathlib import Path
from typing import get_args

import rdflib
import rdflib.collection
from rdflib import URIRef
from rdflib.namespace import OWL, RDF, SH

from mava_exchange.crate import (
    COLUMN_PROPERTIES,
    DIMENSION_PROPERTY,
    MAVA_CONTEXT,
    PROFILE_SHAPES,
)
from mava_exchange.namespaces import MAVA_NS
from mava_exchange.tracks import Track

#: Namespace of the profile's shapes (mp: in shapes.ttl).
PROFILE_SHAPES_NS = "https://w3id.org/mava/profile/0.3/shapes#"

ROOT = Path(__file__).resolve().parents[1]


def test_ontology_defines_terms_in_code_namespace():
    """The ontology defines its classes in the namespace the code uses."""
    g = rdflib.Graph().parse(ROOT / "spec" / "mava.ttl", format="turtle")
    assert (URIRef(MAVA_NS + "ObservationSeries"), RDF.type, OWL.Class) in g


def test_mava_terms_in_the_crate_context_are_defined_in_the_ontology():
    """Every mava: term the crate context uses is defined in spec/mava.ttl."""
    g = rdflib.Graph().parse(ROOT / "spec" / "mava.ttl", format="turtle")
    iris = [d["@id"] if isinstance(d, dict) else d for d in MAVA_CONTEXT.values()]
    mava_terms = [iri.removeprefix("mava:") for iri in iris if iri.startswith("mava:")]
    assert mava_terms, "the context uses no mava: terms"
    undefined = [t for t in mava_terms if (URIRef(MAVA_NS + t), RDF.type, None) not in g]
    assert undefined == []


def test_every_track_type_has_a_context_term_and_is_a_series_target():
    """A track type must be in the crate context and selected by the series rules' target."""
    shapes = rdflib.Graph().parse(PROFILE_SHAPES, format="turtle")
    select = shapes.value(URIRef(PROFILE_SHAPES_NS + "SeriesTarget"), SH.select)
    assert select is not None, "mp:SeriesTarget has no sh:select"
    for track_class in get_args(Track):
        track_type = track_class.__dataclass_fields__["type"].default
        term = track_type.removeprefix("mava:")
        assert MAVA_CONTEXT.get(term) == track_type, f"{term} missing in MAVA_CONTEXT"
        assert track_type in COLUMN_PROPERTIES, f"{term} missing in COLUMN_PROPERTIES"
        series = URIRef("https://example.org/series")
        data = rdflib.Graph()
        data.add((series, RDF.type, URIRef(MAVA_NS + term)))
        selected = {row[0] for row in data.query(str(select), initNs={"mava": MAVA_NS})}
        assert selected == {series}, f"{term} missing in mp:SeriesTarget"


def test_every_track_type_is_allowed_in_the_root_has_part():
    """A track type must be one of the classes mp:RootHasPartSeries accepts."""
    shapes = rdflib.Graph().parse(PROFILE_SHAPES, format="turtle")
    allowed = {shapes.value(item, SH["class"])
               for prop in shapes.objects(URIRef(PROFILE_SHAPES_NS + "RootHasPartSeries"),
                                          SH.property)
               for item in rdflib.collection.Collection(shapes, shapes.value(prop, SH["or"]))}
    for track_class in get_args(Track):
        track_type = track_class.__dataclass_fields__["type"].default
        assert URIRef(MAVA_NS + track_type.removeprefix("mava:")) in allowed, track_type


def test_column_properties_are_defined_in_the_ontology():
    """Every mava: property a column can hold (its propertyID) is defined in spec/mava.ttl."""
    g = rdflib.Graph().parse(ROOT / "spec" / "mava.ttl", format="turtle")
    properties = {DIMENSION_PROPERTY} | {
        prop for columns in COLUMN_PROPERTIES.values() for prop in columns.values()}
    undefined = sorted(p for p in properties
                       if (URIRef(MAVA_NS + p.removeprefix("mava:")), RDF.type, None) not in g)
    assert undefined == []
