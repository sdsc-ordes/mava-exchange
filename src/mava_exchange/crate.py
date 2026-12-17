"""
The .mediapkg format as an RO-Crate: names, IRIs and files shared by the
writer, the validator and the reader.
"""

from pathlib import Path

from .namespaces import MAVA_NS

#: The RO-Crate metadata file at the root of the package.
CRATE_METADATA = "ro-crate-metadata.json"

#: RO-Crate version the metadata file conforms to.
RO_CRATE_SPEC = "https://w3id.org/ro/crate/1.2"

#: MAVA profile the root data entity conforms to.
PROFILE_VERSION = "0.3"
PROFILE_IRI = f"https://w3id.org/mava/profile/{PROFILE_VERSION}"

#: SHACL shapes of the MAVA profile (package data).
PROFILE_SHAPES = Path(__file__).resolve().parent / "profile" / "shapes.ttl"

#: Media type of the Parquet series files (IANA).
PARQUET_MEDIA_TYPE = "application/vnd.apache.parquet"

#: Terms the MAVA profile adds to the RO-Crate context. frameRate reuses the
#: W3C Ontology for Media Resources; it is a decimal, so the writer writes it
#: as a string ("29.97"), which every JSON-LD parser reads as a valid decimal.
#: The series classes, samplingInterval, Dimension (the type of a dimension
#: column), valueRange (a value range given as text), hasParent (the series
#: a series lives under), derivedFrom (the series a series is computed from),
#: derivationMethod (how) and ToolDataModel with its properties (a tool's record
#: of the data model a series came from) are MAVA ontology terms. The tool's
#: metadata is a JSON text typed rdf:JSON: a crate holds no nested objects.
MAVA_CONTEXT = {
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "ma": "http://www.w3.org/ns/ma-ont#",
    "mava": MAVA_NS,
    "frameRate": {"@id": "ma:frameRate", "@type": "xsd:decimal"},
    "AnnotationSeries": "mava:AnnotationSeries",
    "AnnotationListSeries": "mava:AnnotationListSeries",
    "ObservationSeries": "mava:ObservationSeries",
    "RegionSeries": "mava:RegionSeries",
    "samplingInterval": {"@id": "mava:samplingInterval", "@type": "xsd:double"},
    "Dimension": "mava:Dimension",
    "valueRange": "mava:valueRange",
    "hasParent": "mava:hasParent",
    "derivedFrom": "mava:derivedFrom",
    "derivationMethod": "mava:derivationMethod",
    "ToolDataModel": "mava:ToolDataModel",
    "hasToolDataModel": "mava:hasToolDataModel",
    "toolName": "mava:toolName",
    "toolDataModelMetadata": {"@id": "mava:toolDataModelMetadata", "@type": "rdf:JSON"},
}

#: The MAVA property a fixed column holds, per series type: the column's
#: propertyID. Any other column is a dimension (see DIMENSION_PROPERTY).
COLUMN_PROPERTIES: dict[str, dict[str, str]] = {
    "mava:AnnotationSeries": {
        "start_seconds": "mava:startTime",
        "end_seconds": "mava:endTime",
        "annotations": "mava:stringValue",
    },
    "mava:AnnotationListSeries": {
        "start_seconds": "mava:startTime",
        "end_seconds": "mava:endTime",
        "annotations": "mava:listValue",
    },
    "mava:ObservationSeries": {
        "start_seconds": "mava:atTime",
    },
    "mava:RegionSeries": {
        "start_seconds": "mava:atTime",
        "x": "mava:x",
        "y": "mava:y",
        "w": "mava:width",
        "h": "mava:height",
        "det_score": "mava:detectionScore",
        "cluster_id": "mava:clusterId",
        "label": "mava:identityLabel",
    },
}

#: The MAVA property of a dimension column (one measured quantity).
DIMENSION_PROPERTY = "mava:numericValue"
