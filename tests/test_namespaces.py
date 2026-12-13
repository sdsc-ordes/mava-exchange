"""Guard against the namespace in the code drifting from the ontology."""

from pathlib import Path

import rdflib
from rdflib import URIRef
from rdflib.namespace import OWL, RDF

from mava_exchange.namespaces import MAVA_NS

ROOT = Path(__file__).resolve().parents[1]


def test_ontology_defines_terms_in_code_namespace():
    """The ontology defines its classes in the namespace the code uses."""
    g = rdflib.Graph().parse(ROOT / "spec" / "mava.ttl", format="turtle")
    assert (URIRef(MAVA_NS + "MediaPackage"), RDF.type, OWL.Class) in g
