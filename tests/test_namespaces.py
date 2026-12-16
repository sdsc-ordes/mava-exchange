"""Guard against the namespace in the code drifting from the ontology."""

from pathlib import Path

import rdflib
from rdflib import URIRef
from rdflib.namespace import OWL, RDF

from mava_exchange.crate import MAVA_CONTEXT
from mava_exchange.namespaces import MAVA_NS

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
