"""Tests for the MAVA profile check of ro-crate-metadata.json (SHACL shapes, offline)."""

import json
import zipfile

import pytest
from rdflib import Graph, URIRef
from rdflib.namespace import RDF, SH

from mava_exchange.crate import (
    CRATE_METADATA,
    MAVA_CONTEXT,
    PROFILE_IRI,
    PROFILE_SHAPES,
)
from mava_exchange.jsonld import RO_CRATE_CONTEXT
from mava_exchange.validate import ProfileFinding, ValidationResult, validate_mediapkg

PACKAGE_UUID = "urn:uuid:6f1c2a7e-0b3d-4c1e-9a55-2d8f0e7b9c41"


def _video(video_id: str = "v001", position: object = 0) -> dict:
    """A VideoObject entity #<video_id> with the given position (None: without)."""
    video = {"@id": f"#{video_id}", "@type": "VideoObject", "name": video_id,
             "contentUrl": f"https://example.org/{video_id}.mp4"}
    if position is not None:
        video["position"] = position
    return video


#: The columns a hand-written series of each type lists: the required ones.
_COLUMNS = {
    "AnnotationSeries": ("start_seconds", "end_seconds", "annotations"),
    "AnnotationListSeries": ("start_seconds", "end_seconds", "annotations"),
    "ObservationSeries": ("start_seconds", "score"),
    "RegionSeries": ("start_seconds", "x", "cluster_id", "label"),
}
#: The propertyID of a column by name (the rules do not check which one).
_PROPERTIES = {"start_seconds": "mava:startTime", "end_seconds": "mava:endTime",
               "annotations": "mava:stringValue", "x": "mava:x",
               "cluster_id": "mava:clusterId", "label": "mava:identityLabel"}
#: The dimension columns among them.
_DIMENSIONS = {"score", "x"}


def _column(column_id: str, name: str = "start_seconds", position: int = 0,
            property_id: str = "mava:startTime", dimension: bool = False) -> dict:
    """
    A column (PropertyValue) entity, by default start_seconds as mava:startTime.

    A dimension column is also typed Dimension, with a description.
    """
    column = {"@id": column_id, "@type": "PropertyValue", "name": name, "position": position,
              "propertyID": {"@id": property_id}}
    if dimension:
        column["@type"] = ["PropertyValue", "Dimension"]
        column["description"] = f"The {name}"
    return column


def _default_column(column_id: str, position: int) -> dict:
    """The column entity for an @id #<video>/<series>/<column name> that _series lists."""
    name = column_id.rsplit("/", 1)[-1]
    return _column(column_id, name, position, _PROPERTIES.get(name, "mava:numericValue"),
                   dimension=name in _DIMENSIONS)


def _series(name: str = "transcript", video_id: str = "v001", position: object = 0,
            series_type: str = "AnnotationSeries") -> dict:
    """
    A series File <video_id>/<name>.parquet with a description (position None: without).

    It lists the required columns of its type as #<video_id>/<name>/<column>;
    _crate adds their entities.
    """
    series = {"@id": f"{video_id}/{name}.parquet", "@type": ["File", series_type],
              "name": name, "fileName": name, "description": f"The {name} track",
              "about": {"@id": f"#{video_id}"},
              "variableMeasured": [{"@id": f"#{video_id}/{name}/{column}"}
                                   for column in _COLUMNS[series_type]]}
    if position is not None:
        series["position"] = position
    return series


def _sampled_series(interval: object = 0.5, series_type: str = "ObservationSeries") -> dict:
    """A sampled series File v001/rms.parquet with that samplingInterval (None: without)."""
    series = _series("rms", series_type=series_type)
    if interval is not None:
        series["samplingInterval"] = interval
    return series


def _crate(*, conforms: bool = True, uuid_value: str = PACKAGE_UUID,
           licensed: bool = True, videos: tuple[dict, ...] = (_video(),),
           about: list[dict] | None = None, series: tuple[dict, ...] = (),
           has_part: list[dict] | None = None,
           columns: tuple[dict, ...] | None = None) -> dict:
    """
    A minimal crate: metadata descriptor, root data entity, package id, videos and series.

    The root is about all videos, or about ``about`` when given; its hasPart
    lists all series, or ``has_part`` when given. Each series gets the
    columns it lists (see _default_column), or the crate has ``columns`` when given.
    """
    root = {"@id": "./", "@type": "Dataset", "identifier": {"@id": "#package-id"},
            "datePublished": "2025-01-01T00:00:00+00:00"}
    if conforms:
        root["conformsTo"] = {"@id": PROFILE_IRI}
    if licensed:
        root["license"] = {"@id": "https://creativecommons.org/licenses/by/4.0/"}
    if about is None:
        about = [{"@id": video["@id"]} for video in videos]
    if about:
        root["about"] = about
    if has_part is None:
        has_part = [{"@id": entity["@id"]} for entity in series]
    if has_part:
        root["hasPart"] = has_part
    graph = [
        {
            "@id": CRATE_METADATA,
            "@type": "CreativeWork",
            "conformsTo": {"@id": "https://w3id.org/ro/crate/1.3"},
            "about": {"@id": "./"},
        },
        root,
        {"@id": "#package-id", "@type": "PropertyValue", "value": uuid_value},
        *videos,
        *series,
        *(columns if columns is not None else
          tuple(_default_column(ref["@id"], position) for s in series
                for position, ref in enumerate(s.get("variableMeasured", [])))),
    ]
    return {"@context": [RO_CRATE_CONTEXT, MAVA_CONTEXT], "@graph": graph}


def _found(result: ValidationResult) -> set[tuple[str, str]]:
    """The (entity @id, rule) pairs of the profile findings."""
    return {(f.focus, f.rule) for f in result.findings}


def _replace_crate(pkg_path, text: str | None) -> None:
    """Rewrite the package with another ro-crate-metadata.json (None: without one)."""
    with zipfile.ZipFile(pkg_path) as zf:
        entries = {n: zf.read(n) for n in zf.namelist() if n != CRATE_METADATA}
    with zipfile.ZipFile(pkg_path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
        if text is not None:
            zf.writestr(CRATE_METADATA, text)


@pytest.mark.parametrize("package", ["single_video_pkg", "corpus_pkg"])
def test_written_crate_conforms_to_the_profile(request, package, no_network):
    """The crate the writer produces passes the profile check."""
    result = validate_mediapkg(request.getfixturevalue(package))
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
    assert ("./", "mp:RootConformsTo") in _found(result)


def test_package_id_that_is_not_a_urn_uuid_is_an_error(single_video_pkg, no_network):
    """An identifier value other than urn:uuid:<uuid> is an error on './'."""
    _replace_crate(single_video_pkg, json.dumps(_crate(uuid_value="package-1")))
    result = validate_mediapkg(single_video_pkg)
    assert ("./", "mp:RootIdentifier") in _found(result)


def test_root_without_license_is_an_error(single_video_pkg, no_network):
    """A root data entity without a license is an error on './'."""
    _replace_crate(single_video_pkg, json.dumps(_crate(licensed=False)))
    result = validate_mediapkg(single_video_pkg)
    assert ("./", "mp:RootLicense") in _found(result)


def test_root_without_video_is_an_error(single_video_pkg, no_network):
    """A root data entity that is about no video is an error on './'."""
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=())))
    result = validate_mediapkg(single_video_pkg)
    assert ("./", "mp:RootAbout") in _found(result)


def test_root_about_something_else_than_a_video_is_an_error(single_video_pkg, no_network):
    """A root data entity about an entity that is not a VideoObject is an error on './'."""
    person = {"@id": "#someone", "@type": "Person", "name": "Someone"}
    crate = _crate(about=[{"@id": "#v001"}, {"@id": "#someone"}])
    crate["@graph"].append(person)
    _replace_crate(single_video_pkg, json.dumps(crate))
    result = validate_mediapkg(single_video_pkg)
    assert ("./", "mp:RootAboutVideos") in _found(result)


def test_video_without_content_url_is_an_error(single_video_pkg, no_network):
    """A VideoObject without contentUrl is an error on the video."""
    video = {k: v for k, v in _video().items() if k != "contentUrl"}
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=(video,))))
    result = validate_mediapkg(single_video_pkg)
    assert ("#v001", "mp:VideoContentUrl") in _found(result)


def test_frame_rate_that_is_not_a_decimal_is_an_error(single_video_pkg, no_network):
    """A frameRate that is not a decimal number is an error on the video."""
    video = {**_video(), "frameRate": "fast"}
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=(video,))))
    result = validate_mediapkg(single_video_pkg)
    assert ("#v001", "mp:VideoFrameRate") in _found(result)


def test_several_videos_in_order_are_valid(single_video_pkg, no_network):
    """Videos with positions 0, 1, 2 (in any JSON order) give no error."""
    videos = (_video("v003", 2), _video("v001", 0), _video("v002", 1))
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=videos)))
    result = validate_mediapkg(single_video_pkg)
    assert result.valid, result.summary()


def test_video_without_a_position_is_an_error(single_video_pkg, no_network):
    """position is required: a video without one is an error on that video."""
    videos = (_video("v001", 0), _video("v002", None))
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=videos)))
    result = validate_mediapkg(single_video_pkg)
    assert ("#v002", "mp:VideoPosition") in _found(result)
    assert ("#v001", "mp:VideoPosition") not in _found(result)


@pytest.mark.parametrize("position", [-1, "0", 1.5])
def test_video_with_an_invalid_position_is_an_error(single_video_pkg, no_network, position):
    """A negative, text or non-integer position is an error on the video."""
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=(_video("v001", position),))))
    result = validate_mediapkg(single_video_pkg)
    assert ("#v001", "mp:VideoPosition") in _found(result)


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
                if (video_id, "mp:VideoPositionUnique") in _found(result)]
    assert reported == ["#v002", "#v003"]


def test_video_not_in_the_root_about_is_an_error(single_video_pkg, no_network):
    """A VideoObject the root data entity is not about is an error on that video."""
    videos = (_video("v001", 0), _video("v002", 1))
    crate = _crate(videos=videos, about=[{"@id": "#v001"}])
    _replace_crate(single_video_pkg, json.dumps(crate))
    result = validate_mediapkg(single_video_pkg)
    assert ("#v002", "mp:VideoInRoot") in _found(result)
    assert ("#v001", "mp:VideoInRoot") not in _found(result)


def _series_found(pkg, crate: dict, rule: str) -> list[str]:
    """Replace the crate, validate, and return the ids of entities that rule found."""
    _replace_crate(pkg, json.dumps(crate))
    found = _found(validate_mediapkg(pkg))
    return [entity["@id"] for entity in crate["@graph"] if (entity["@id"], rule) in found]


def test_crate_with_series_is_valid(single_video_pkg, no_network):
    """Series of two videos, positions per video, all listed in hasPart: valid."""
    crate = _crate(videos=(_video("v001", 0), _video("v002", 1)),
                   series=(_series("a", "v001", 0), _series("b", "v001", 1),
                           _series("a", "v002", 0)))
    _replace_crate(single_video_pkg, json.dumps(crate))
    # The profile accepts it (the hand-made series have no Parquet files).
    result = validate_mediapkg(single_video_pkg)
    assert result.findings == [], result.summary()


def test_series_not_typed_file_is_an_error(single_video_pkg, no_network):
    """A series that is not also a File is an error on the series."""
    series = {**_series(), "@type": "AnnotationSeries"}
    crate = _crate(series=(series,))
    assert _series_found(single_video_pkg, crate, "mp:SeriesIsFile") == [
        "v001/transcript.parquet"]


def test_series_without_name_is_an_error(single_video_pkg, no_network):
    """A series without a name is an error on the series."""
    series = {k: v for k, v in _series().items() if k != "name"}
    crate = _crate(series=(series,))
    assert _series_found(single_video_pkg, crate, "mp:SeriesName") == [
        "v001/transcript.parquet"]


@pytest.mark.parametrize("about", [None, [{"@id": "#v001"}, {"@id": "#v002"}], {"@id": "./"}])
def test_series_not_about_exactly_one_video_is_an_error(single_video_pkg, no_network, about):
    """A series about no video, two videos, or something else than a video is an error."""
    series = {k: v for k, v in _series().items() if k != "about"}
    if about is not None:
        series["about"] = about
    crate = _crate(videos=(_video("v001", 0), _video("v002", 1)), series=(series,))
    assert _series_found(single_video_pkg, crate, "mp:SeriesAbout") == [
        "v001/transcript.parquet"]


def test_series_not_in_the_root_has_part_is_an_error(single_video_pkg, no_network):
    """A series the root's hasPart does not list is an error on that series."""
    crate = _crate(series=(_series("a", position=0), _series("b", position=1)),
                   has_part=[{"@id": "v001/a.parquet"}])
    assert _series_found(single_video_pkg, crate, "mp:SeriesInHasPart") == [
        "v001/b.parquet"]


def test_series_without_a_position_is_an_error(single_video_pkg, no_network):
    """position is required: a series without one is an error on that series."""
    crate = _crate(series=(_series("a", position=0), _series("b", position=None)))
    assert _series_found(single_video_pkg, crate, "mp:SeriesPosition") == ["v001/b.parquet"]


def test_series_positions_are_unique_per_video(single_video_pkg, no_network):
    """The same position twice in a video is an error; in another video it is not."""
    crate = _crate(videos=(_video("v001", 0), _video("v002", 1)),
                   series=(_series("a", "v001", 0), _series("b", "v001", 0),
                           _series("a", "v002", 0)))
    assert _series_found(single_video_pkg, crate, "mp:SeriesPositionUnique") == [
        "v001/a.parquet", "v001/b.parquet"]


@pytest.mark.parametrize("position", [-1, "0", 1.5])
def test_series_with_an_invalid_position_is_an_error(single_video_pkg, no_network, position):
    """A negative, text or non-integer series position is an error on the series."""
    crate = _crate(series=(_series(position=position),))
    assert _series_found(single_video_pkg, crate, "mp:SeriesPosition") == [
        "v001/transcript.parquet"]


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


def test_package_without_crate_is_an_error(single_video_pkg, no_network):
    """Without ro-crate-metadata.json a package is not a MAVA 0.3 package."""
    _replace_crate(single_video_pkg, None)
    result = validate_mediapkg(single_video_pkg)
    assert [e for e in result.errors if CRATE_METADATA in e and "not a MAVA 0.3" in e]
    assert result.findings == []


def test_shapes_require_the_profile_iri_the_writer_writes():
    """The profile IRI in the shapes and in the writer are the same (no drift)."""
    shapes = Graph().parse(PROFILE_SHAPES, format="turtle")
    assert URIRef(PROFILE_IRI) in set(shapes.objects(None, SH.hasValue))


def test_finding_names_rule_entity_and_property(single_video_pkg, no_network):
    """A finding has the rule, the entity, the property and no value for a missing property."""
    _replace_crate(single_video_pkg, json.dumps(_crate(licensed=False)))
    result = validate_mediapkg(single_video_pkg)
    [finding] = [f for f in result.findings if f.rule == "mp:RootLicense"]
    assert finding == ProfileFinding(
        severity="error", rule="mp:RootLicense", focus="./", path="schema:license", value=None,
        message=finding.message)
    assert f"./: {finding.message}" in result.errors[0]


def test_finding_of_a_sequence_path_shows_both_steps(single_video_pkg, no_network):
    """The package-id rule checks identifier/value: the finding's path shows both."""
    _replace_crate(single_video_pkg, json.dumps(_crate(uuid_value="package-1")))
    [finding] = validate_mediapkg(single_video_pkg).findings
    assert (finding.rule, finding.path) == ("mp:RootIdentifier", "schema:identifier/schema:value")


def test_finding_of_a_sparql_rule_has_the_value(single_video_pkg, no_network):
    """A SPARQL rule has no property; its finding has the value the query returned."""
    videos = (_video("v001", 1), _video("v002", 1))
    _replace_crate(single_video_pkg, json.dumps(_crate(videos=videos)))
    findings = validate_mediapkg(single_video_pkg).findings
    assert [(f.focus, f.rule, f.path, f.value) for f in findings] == [
        ("#v001", "mp:VideoPositionUnique", None, "1"),
        ("#v002", "mp:VideoPositionUnique", None, "1"),
    ]


def test_every_rule_has_one_name():
    """Every rule (NodeShape) has exactly one sh:name: it says what the rule checks."""
    shapes = Graph().parse(PROFILE_SHAPES, format="turtle")
    rules = set(shapes.subjects(RDF.type, SH.NodeShape))
    assert rules
    assert [r for r in rules if len(list(shapes.objects(r, SH.name))) != 1] == []


def test_every_rule_has_a_target():
    """Every rule (NodeShape) has a target: a rule without one checks nothing, silently."""
    shapes = Graph().parse(PROFILE_SHAPES, format="turtle")
    targets = (SH.target, SH.targetClass, SH.targetNode, SH.targetSubjectsOf, SH.targetObjectsOf)
    rules = set(shapes.subjects(RDF.type, SH.NodeShape))
    assert rules
    assert [r for r in rules if not any(shapes.value(r, t) for t in targets)] == []


@pytest.mark.parametrize("series_type", ["ObservationSeries", "RegionSeries"])
def test_missing_sampling_interval_is_a_warning_only_when_strict(
        single_video_pkg, no_network, series_type):
    """A sampled series SHOULD declare samplingInterval: a warning with strict, else nothing."""
    crate = _crate(series=(_sampled_series(None, series_type),))
    _replace_crate(single_video_pkg, json.dumps(crate))
    strict = validate_mediapkg(single_video_pkg, strict=True)
    assert [(f.severity, f.focus, f.rule) for f in strict.findings] == [
        ("warning", "v001/rms.parquet", "mp:SampledInterval")]
    assert any(f"v001/rms.parquet: {strict.findings[0].message}" in w for w in strict.warnings)
    assert validate_mediapkg(single_video_pkg).findings == []


@pytest.mark.parametrize("interval", ["often", [0.5, 1.0]])
def test_sampling_interval_that_is_not_one_double_is_an_error(
        single_video_pkg, no_network, interval):
    """samplingInterval MAY be given, but then once and as a number: else an error."""
    _replace_crate(single_video_pkg, json.dumps(_crate(series=(_sampled_series(interval),))))
    result = validate_mediapkg(single_video_pkg)
    assert not result.valid
    assert [(f.severity, f.focus, f.rule) for f in result.findings] == [
        ("error", "v001/rms.parquet", "mp:SampledIntervalType")]


def _use_shapes(monkeypatch, tmp_path, turtle: str) -> None:
    """Validate with these shapes instead of the profile's."""
    path = tmp_path / "shapes.ttl"
    path.write_text(turtle)
    monkeypatch.setattr("mava_exchange.validate.PROFILE_SHAPES", path)


def test_info_finding_is_a_warning(single_video_pkg, no_network, monkeypatch, tmp_path):
    """A finding with severity sh:Info is reported as a warning (only when strict)."""
    _use_shapes(monkeypatch, tmp_path, """
        @prefix schema: <http://schema.org/> .
        @prefix sh:     <http://www.w3.org/ns/shacl#> .
        @prefix mp:     <https://w3id.org/mava/profile/0.3/shapes#> .
        mp:VideoDuration a sh:NodeShape ;
            sh:name "Video: duration" ;
            sh:targetClass schema:VideoObject ;
            sh:property [ sh:path schema:duration ; sh:minCount 1 ; sh:severity sh:Info ;
                          sh:message "A VideoObject MAY have a duration" ] .
    """)
    _replace_crate(single_video_pkg, json.dumps(_crate()))
    result = validate_mediapkg(single_video_pkg, strict=True)
    assert result.valid, result.summary()
    assert [(f.severity, f.rule) for f in result.findings] == [("warning", "mp:VideoDuration")]


def test_broken_shapes_raise_instead_of_blaming_the_package(
        single_video_pkg, no_network, monkeypatch, tmp_path):
    """Shapes pyshacl cannot run (a SPARQL rule with VALUES) raise a clear RuntimeError."""
    _use_shapes(monkeypatch, tmp_path, """
        @prefix schema: <http://schema.org/> .
        @prefix sh:     <http://www.w3.org/ns/shacl#> .
        @prefix mp:     <https://w3id.org/mava/profile/0.3/shapes#> .
        mp:Broken a sh:NodeShape ;
            sh:name "Broken" ;
            sh:targetClass schema:VideoObject ;
            sh:sparql [ a sh:SPARQLConstraint ;
                        sh:select "SELECT $this WHERE { VALUES ?x { 1 } }" ] .
    """)
    with pytest.raises(RuntimeError, match="MAVA profile shapes are broken"):
        validate_mediapkg(single_video_pkg)


SERIES = "v001/transcript.parquet"


def _columns_found(pkg, columns: tuple[dict, ...],
                   series: dict | None = None) -> set[tuple[str, str]]:
    """Validate a crate with one series listing these columns: the (entity, rule) found."""
    series = series or {**_series(), "variableMeasured": [{"@id": c["@id"]} for c in columns]}
    _replace_crate(pkg, json.dumps(_crate(series=(series,), columns=columns)))
    return _found(validate_mediapkg(pkg))


def test_series_with_several_columns_is_valid(single_video_pkg, no_network):
    """start_seconds first, the others in any JSON order, positions with a gap: valid."""
    columns = (_column("#c/annotations", "annotations", 3, "mava:stringValue"),
               _column("#c/start_seconds"),
               _column("#c/end_seconds", "end_seconds", 1, "mava:endTime"))
    assert _columns_found(single_video_pkg, columns) == set()


def test_series_without_columns_is_an_error(single_video_pkg, no_network):
    """A series that lists no columns is an error on the series."""
    series = {k: v for k, v in _series().items() if k != "variableMeasured"}
    assert (SERIES, "mp:SeriesColumns") in _columns_found(single_video_pkg, (), series)


@pytest.mark.parametrize("columns", [
    (_column("#c/score", "score", 0, "mava:numericValue"),),
    (_column("#c/score", "score", 0, "mava:numericValue"),
     _column("#c/start_seconds", position=1)),
])
def test_series_whose_first_column_is_not_start_seconds_is_an_error(
        single_video_pkg, no_network, columns):
    """start_seconds missing, or not at position 0: an error on the series."""
    assert (SERIES, "mp:SeriesStartColumn") in _columns_found(single_video_pkg, columns)


def test_duplicate_column_names_are_an_error(single_video_pkg, no_network):
    """Two columns with the same name in one series: an error on the series."""
    columns = (_column("#c/start_seconds"), _column("#c/again", position=1))
    assert (SERIES, "mp:SeriesColumnNamesUnique") in _columns_found(single_video_pkg, columns)


def test_duplicate_column_positions_are_an_error(single_video_pkg, no_network):
    """Two columns at the same position in one series: an error on the series."""
    columns = (_column("#c/start_seconds"), _column("#c/end_seconds", "end_seconds", 0))
    assert (SERIES, "mp:SeriesColumnPositionsUnique") in _columns_found(single_video_pkg, columns)


@pytest.mark.parametrize(("key", "value", "rule"), [
    ("name", None, "mp:ColumnName"),
    ("position", None, "mp:ColumnPosition"),
    ("position", -1, "mp:ColumnPosition"),
    ("position", "1", "mp:ColumnPosition"),
    ("position", 1.5, "mp:ColumnPosition"),
    ("propertyID", None, "mp:ColumnPropertyID"),
    ("propertyID", "endTime", "mp:ColumnPropertyID"),
])
def test_column_without_name_position_or_property_is_an_error(
        single_video_pkg, no_network, key, value, rule):
    """A column needs one name, one integer position >= 0 and one propertyID IRI (None: left out)."""
    column = _column("#c/end_seconds", "end_seconds", 1, "mava:endTime")
    column = {k: v for k, v in {**column, key: value}.items() if v is not None}
    columns = (_column("#c/start_seconds"), column)
    assert ("#c/end_seconds", rule) in _columns_found(single_video_pkg, columns)


def _without_column(series: dict, column: str) -> dict:
    """The series, not listing that column."""
    return {**series, "variableMeasured": [ref for ref in series["variableMeasured"]
                                           if not ref["@id"].endswith(f"/{column}")]}


def _series_rules(pkg, series: dict, *, strict: bool = False) -> set[tuple[str, str, str]]:
    """Validate a crate with this one series: the (severity, entity, rule) found."""
    _replace_crate(pkg, json.dumps(_crate(series=(series,))))
    return {(f.severity, f.focus, f.rule) for f in validate_mediapkg(pkg, strict=strict).findings}


@pytest.mark.parametrize("series_type", list(_COLUMNS))
def test_series_with_the_required_columns_is_valid(single_video_pkg, no_network, series_type):
    """Each series type with its required columns gives no finding, also when strict."""
    series = _series(series_type=series_type)
    if series_type in ("ObservationSeries", "RegionSeries"):
        series["samplingInterval"] = 0.5
    assert _series_rules(single_video_pkg, series, strict=True) == set()


@pytest.mark.parametrize("description", [None, ["One", "Two"]])
def test_series_without_exactly_one_description_is_an_error(
        single_video_pkg, no_network, description):
    """A series without a description, or with two, is an error on the series."""
    series = {k: v for k, v in _series().items() if k != "description"}
    if description is not None:
        series["description"] = description
    assert _series_rules(single_video_pkg, series) == {
        ("error", SERIES, "mp:SeriesDescription")}


@pytest.mark.parametrize(("series_type", "column", "rule"), [
    ("AnnotationSeries", "end_seconds", "mp:IntervalEndColumn"),
    ("AnnotationSeries", "annotations", "mp:IntervalAnnotationsColumn"),
    ("AnnotationListSeries", "end_seconds", "mp:IntervalEndColumn"),
    ("AnnotationListSeries", "annotations", "mp:IntervalAnnotationsColumn"),
    ("RegionSeries", "cluster_id", "mp:RegionClusterColumn"),
    ("RegionSeries", "label", "mp:RegionLabelColumn"),
    ("RegionSeries", "x", "mp:SampledDimensionColumn"),
    ("ObservationSeries", "score", "mp:SampledDimensionColumn"),
])
def test_series_without_a_required_column_is_an_error(
        single_video_pkg, no_network, series_type, column, rule):
    """A series that does not list a column its type requires: an error on the series."""
    series = _without_column(_series(series_type=series_type), column)
    assert _series_rules(single_video_pkg, series) == {("error", SERIES, rule)}


def _dimension(**change) -> tuple[dict, ...]:
    """The columns of an ObservationSeries v001/rms: start_seconds and a changed score."""
    score = _column("#v001/rms/score", "score", 1, "mava:numericValue", dimension=True)
    score = {k: v for k, v in {**score, **change}.items() if v is not None}
    return _column("#v001/rms/start_seconds", property_id="mava:atTime"), score


def _dimension_rules(pkg, columns: tuple[dict, ...], *, strict: bool = False) -> set:
    """Validate a crate with an ObservationSeries with these columns: (severity, entity, rule)."""
    _replace_crate(pkg, json.dumps(_crate(series=(_sampled_series(),), columns=columns)))
    return {(f.severity, f.focus, f.rule) for f in validate_mediapkg(pkg, strict=strict).findings}


def test_dimension_without_description_is_a_warning_only_when_strict(
        single_video_pkg, no_network):
    """A dimension SHOULD have a description: a warning when strict, else nothing."""
    columns = _dimension(description=None)
    assert _dimension_rules(single_video_pkg, columns, strict=True) == {
        ("warning", "#v001/rms/score", "mp:DimensionDescription")}
    assert _dimension_rules(single_video_pkg, columns) == set()


@pytest.mark.parametrize("value", [0, 0.5, -3])
def test_dimension_range_with_numbers_is_valid(single_video_pkg, no_network, value):
    """minValue and maxValue may be integers or decimals."""
    columns = _dimension(minValue=value, maxValue=value + 1)
    assert _dimension_rules(single_video_pkg, columns) == set()


@pytest.mark.parametrize(("field", "value", "rule"), [
    ("minValue", "low", "mp:DimensionMinValue"),
    ("minValue", [0, 0.1], "mp:DimensionMinValue"),
    ("maxValue", "high", "mp:DimensionMaxValue"),
    ("maxValue", [1, 2], "mp:DimensionMaxValue"),
])
def test_dimension_range_that_is_not_one_number_is_an_error(
        single_video_pkg, no_network, field, value, rule):
    """A minValue / maxValue that is text, or given twice, is an error on the dimension."""
    columns = _dimension(**{field: value})
    assert _dimension_rules(single_video_pkg, columns) == {("error", "#v001/rms/score", rule)}


def test_series_with_a_parent_in_the_same_video_is_valid(single_video_pkg, no_network):
    """A child under a parent of the same video, the parent without one: valid."""
    child = {**_series("b", position=1), "hasParent": {"@id": "v001/a.parquet"}}
    _replace_crate(single_video_pkg, json.dumps(_crate(series=(_series("a"), child))))
    assert validate_mediapkg(single_video_pkg).findings == []


def test_series_with_two_parents_is_an_error(single_video_pkg, no_network):
    """At most one parent."""
    child = {**_series("c", position=2),
             "hasParent": [{"@id": "v001/a.parquet"}, {"@id": "v001/b.parquet"}]}
    crate = _crate(series=(_series("a"), _series("b", position=1), child))
    assert _series_found(single_video_pkg, crate, "mp:SeriesParent") == ["v001/c.parquet"]


@pytest.mark.parametrize("parent", ["v002/a.parquet", "#ghost", "./"])
def test_parent_that_is_not_a_series_of_the_same_video_is_an_error(
        single_video_pkg, no_network, parent):
    """A series of another video, an undescribed entity, or the root: not a parent."""
    child = {**_series("b", position=1), "hasParent": {"@id": parent}}
    crate = _crate(videos=(_video("v001", 0), _video("v002", 1)),
                   series=(_series("a"), child, _series("a", "v002")))
    assert _series_found(single_video_pkg, crate, "mp:SeriesParentSameVideo") == [
        "v001/b.parquet"]


def test_cycle_of_parents_is_an_error(single_video_pkg, no_network):
    """a under b and b under a: both are reported; c under a is not."""
    crate = _crate(series=(
        {**_series("a"), "hasParent": {"@id": "v001/b.parquet"}},
        {**_series("b", position=1), "hasParent": {"@id": "v001/a.parquet"}},
        {**_series("c", position=2), "hasParent": {"@id": "v001/a.parquet"}},
    ))
    assert _series_found(single_video_pkg, crate, "mp:SeriesParentNoCycle") == [
        "v001/a.parquet", "v001/b.parquet"]


def test_duplicate_series_file_names_in_a_video_are_an_error(single_video_pkg, no_network):
    """Two series with fileName a in v001 are reported; a in v002 is not."""
    twin = {**_series("a", position=1), "@id": "v001/a-twin.parquet"}
    crate = _crate(videos=(_video("v001", 0), _video("v002", 1)),
                   series=(_series("a"), twin, _series("a", "v002")))
    assert _series_found(single_video_pkg, crate, "mp:SeriesFileNamesUnique") == [
        "v001/a.parquet", "v001/a-twin.parquet"]


def test_duplicate_series_names_in_a_video_are_valid(single_video_pkg, no_network):
    """The name is free text: two series named "Shots 1" with their own fileName are valid."""
    crate = _crate(series=({**_series("shots"), "name": "Shots 1"},
                           {**_series("shots-2", position=1), "name": "Shots 1"}))
    _replace_crate(single_video_pkg, json.dumps(crate))
    # The profile accepts it (the hand-made series have no Parquet files).
    result = validate_mediapkg(single_video_pkg)
    assert result.findings == [], result.summary()


@pytest.mark.parametrize("file_name", [None, "Shots", "a/b", "-a", ["a", "b"], 3])
def test_series_without_one_safe_file_name_is_an_error(single_video_pkg, no_network, file_name):
    """A missing, unsafe, repeated or non-text fileName is an error on the series."""
    series = {k: v for k, v in _series("a").items() if k != "fileName"}
    if file_name is not None:
        series["fileName"] = file_name
    assert _series_found(single_video_pkg, _crate(series=(series,)), "mp:SeriesFileName") == [
        "v001/a.parquet"]


def _derived(name: str, *sources: str, position: int = 1, **fields) -> dict:
    """Series <name> of v001 derived from the given source @ids (by argmax, unless overridden)."""
    return {**_series(name, position=position),
            "derivedFrom": [{"@id": source} for source in sources],
            "derivationMethod": "argmax", **fields}


def test_series_derived_from_a_series_of_the_same_video_is_valid(single_video_pkg, no_network):
    """Sources in the same video and one method: valid, even with strict."""
    crate = _crate(series=(_series("a"), _series("b", position=1),
                           _derived("c", "v001/a.parquet", "v001/b.parquet", position=2)))
    _replace_crate(single_video_pkg, json.dumps(crate))
    assert validate_mediapkg(single_video_pkg, strict=True).findings == []


@pytest.mark.parametrize("source", ["v002/a.parquet", "#ghost", "./"])
def test_source_that_is_not_a_series_of_the_same_video_is_an_error(
        single_video_pkg, no_network, source):
    """A series of another video, an undescribed entity, or the root: not a source."""
    crate = _crate(videos=(_video("v001", 0), _video("v002", 1)),
                   series=(_series("a"), _derived("b", source), _series("a", "v002")))
    assert _series_found(single_video_pkg, crate, "mp:SeriesSourceSameVideo") == [
        "v001/b.parquet"]


@pytest.mark.parametrize("method", [None, "", ["argmax", "mean"]])
def test_sources_without_exactly_one_method_are_an_error(
        single_video_pkg, no_network, method):
    """Sources need one non-empty method: missing, empty, or two are errors."""
    derived = _derived("b", "v001/a.parquet", derivationMethod=method)
    if method is None:
        del derived["derivationMethod"]
    crate = _crate(series=(_series("a"), derived))
    assert _series_found(single_video_pkg, crate, "mp:SeriesMethod") == ["v001/b.parquet"]


def test_method_without_sources_is_valid(single_video_pkg, no_network):
    """A method alone is accepted, even with strict."""
    crate = _crate(series=({**_series("a"), "derivationMethod": "manual"},))
    _replace_crate(single_video_pkg, json.dumps(crate))
    assert validate_mediapkg(single_video_pkg, strict=True).findings == []


def test_cycle_of_sources_is_an_error(single_video_pkg, no_network):
    """a from b and b from a, and d from itself, are reported; c from a is not."""
    crate = _crate(series=(
        _derived("a", "v001/b.parquet", position=0),
        _derived("b", "v001/a.parquet", position=1),
        _derived("c", "v001/a.parquet", position=2),
        _derived("d", "v001/d.parquet", position=3),
    ))
    assert _series_found(single_video_pkg, crate, "mp:SeriesDerivationNoCycle") == [
        "v001/a.parquet", "v001/b.parquet", "v001/d.parquet"]


def _tool_model(tool: object = "tibava", metadata: object = '{"model":"SCALAR"}',
                series: str = "a") -> dict:
    """A ToolDataModel of v001/<series> for the given tool (None: without that field)."""
    model = {"@id": f"#v001/{series}/tool-data-model/{tool}", "@type": "ToolDataModel"}
    if tool is not None:
        model["toolName"] = tool
    if metadata is not None:
        model["toolDataModelMetadata"] = metadata
    return model


def _tool_crate(*models: dict) -> dict:
    """A crate whose series v001/a has the given tool data models."""
    series = {**_series("a"), "hasToolDataModel": [{"@id": m["@id"]} for m in models]}
    crate = _crate(series=(series,))
    crate["@graph"] += [m for m in models if m["@id"].startswith("#v001/a/tool")]
    return crate


def test_series_with_tool_data_models_is_valid(single_video_pkg, no_network):
    """One ToolDataModel per tool, with a name and JSON metadata: valid, even with strict."""
    crate = _tool_crate(_tool_model("tibava"), _tool_model("vian", "{}"))
    _replace_crate(single_video_pkg, json.dumps(crate))
    assert validate_mediapkg(single_video_pkg, strict=True).findings == []


@pytest.mark.parametrize("target", ["#v001", "#ghost"])
def test_tool_data_model_that_is_not_a_tool_data_model_is_an_error(
        single_video_pkg, no_network, target):
    """hasToolDataModel referring to a video or an undescribed entity is an error."""
    series = {**_series("a"), "hasToolDataModel": [{"@id": target}]}
    crate = _crate(series=(series,))
    assert _series_found(single_video_pkg, crate, "mp:SeriesToolDataModel") == [
        "v001/a.parquet"]


def test_two_tool_data_models_of_one_tool_are_an_error(single_video_pkg, no_network):
    """The same toolName twice on a series is an error on the series."""
    twin = {**_tool_model("tibava"), "@id": "#v001/a/tool-data-model/tibava-2"}
    crate = _tool_crate(_tool_model("tibava"), twin)
    assert _series_found(single_video_pkg, crate, "mp:SeriesToolNamesUnique") == [
        "v001/a.parquet"]


@pytest.mark.parametrize("tool", [None, "", "  ", ["tibava", "vian"]])
def test_tool_data_model_without_exactly_one_name_is_an_error(
        single_video_pkg, no_network, tool):
    """A missing, empty or blank toolName, or two, is an error on the ToolDataModel."""
    model = {**_tool_model(), "@id": "#v001/a/tool-data-model/x"}
    if tool is None:
        del model["toolName"]
    else:
        model["toolName"] = tool
    crate = _tool_crate(model)
    assert _series_found(single_video_pkg, crate, "mp:ToolDataModelName") == [
        "#v001/a/tool-data-model/x"]


@pytest.mark.parametrize("metadata", [
    {"@value": '{"a":1}', "@type": "xsd:string"},
    ['{"a":1}', '{"b":2}'],
])
def test_tool_data_model_metadata_that_is_not_one_json_text_is_an_error(
        single_video_pkg, no_network, metadata):
    """Metadata typed as a plain string (not rdf:JSON), or given twice, is an error."""
    crate = _tool_crate(_tool_model(metadata=metadata))
    assert _series_found(single_video_pkg, crate, "mp:ToolDataModelMetadata") == [
        "#v001/a/tool-data-model/tibava"]
