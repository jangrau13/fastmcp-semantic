"""The depot's SPARQL endpoint as a client reads it: each query form, content negotiation, ASK as a client selecting sources
sends it, the dataset kept until a change, the limits, the refusals, and the ontology and the registry in their places."""

import io
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlencode

import httpx
import pytest
from rdflib import Graph, Literal, URIRef
from rdflib.compare import isomorphic
from rdflib.namespace import XSD
from rdflib.query import Result
from starlette.testclient import TestClient

from fastmcp_semantic.terms import SM
from tests import depot
from tests.depot import DATA, ONTO, TERMS, TOKEN, Reading
from tests.wire import call

JSON = "application/sparql-results+json"
FORM = "application/x-www-form-urlencoded"
PREFIXES = f"PREFIX onto: <{ONTO}>\nPREFIX depot: <{TERMS}>\nPREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n"
COUNT = PREFIXES + "SELECT (COUNT(?b) AS ?n) WHERE { ?b a onto:Battery }"


@pytest.fixture(autouse=True)
def stocked() -> Iterator[None]:
    """Every test starts from two batteries, the first with tags and a reading, and from endpoints that keep no dataset."""
    reading = Reading.model_validate({"volts": 12.6, "takenOn": "2026-12-30"})
    depot.keep(depot.battery("a", 80, tags=("spare", "tested"), reading=reading), depot.battery("b", 35, site=1))
    depot.endpoint.invalidate()
    depot.tight.invalidate()
    yield


def posted(client: TestClient, query: str, accept: str = JSON, path: str = "/sparql") -> httpx.Response:
    """`query` posted as a form field, with the headers a client federating endpoints sends."""
    headers = {"Authorization": TOKEN, "Accept": accept, "Content-Type": FORM}
    return client.post(path, content=urlencode({"query": query}), headers=headers)


def bindings(client: TestClient, query: str) -> list[dict[str, dict[str, str]]]:
    """The JSON bindings of a SELECT."""
    response = posted(client, query)
    assert response.status_code == 200, response.text
    found: list[dict[str, dict[str, str]]] = response.json()["results"]["bindings"]
    return found


def rows(client: TestClient, query: str) -> list[dict[str, str]]:
    """The values of each row of a SELECT, by variable."""
    return [{name: term["value"] for name, term in row.items()} for row in bindings(client, query)]


def asked(client: TestClient, query: str) -> bool:
    response = posted(client, query)
    assert response.status_code == 200, response.text
    answer: dict[str, Any] = response.json()
    assert answer["head"] == {}
    held: bool = answer["boolean"]
    return held


def counted(client: TestClient) -> int:
    return int(rows(client, COUNT)[0]["n"])


def refused(response: httpx.Response, status: int, reason: str) -> None:
    assert response.status_code == status, response.text
    assert reason in response.text


def test_a_select_reads_each_object_with_its_class_its_label_and_the_tbox_properties_its_fields_map_to(depot_client: TestClient) -> None:
    query = PREFIXES + "SELECT ?b ?label ?charge ?site WHERE { ?b a onto:Battery ; rdfs:label ?label ; onto:charge ?charge ; onto:kept_at ?site } ORDER BY ?b"
    assert rows(depot_client, query) == [
        {"b": f"{DATA}a", "label": "battery a", "charge": "80", "site": f"{DATA}north"},
        {"b": f"{DATA}b", "label": "battery b", "charge": "35", "site": f"{DATA}south"},
    ]


def test_the_other_fields_go_by_the_property_iris_the_registry_publishes_with_their_datatypes(depot_client: TestClient) -> None:
    query = PREFIXES + (
        f"SELECT ?charge ?grade ?tag ?volts ?on WHERE {{ <{DATA}a> onto:charge ?charge ; depot:grade ?grade ; depot:tags ?tag ;"
        " depot:reading [ a depot:Reading ; depot:volts ?volts ; depot:takenOn ?on ] } ORDER BY ?tag"
    )
    found = bindings(depot_client, query)
    assert [row["tag"]["value"] for row in found] == ["spare", "tested"]
    first = found[0]
    assert first["charge"]["datatype"] == str(XSD.integer)
    assert (first["grade"]["value"], "datatype" in first["grade"]) == ("A", False)
    assert (first["volts"]["value"], first["volts"]["datatype"]) == ("12.6", str(XSD.double))
    assert (first["on"]["value"], first["on"]["datatype"]) == ("2026-12-30", str(XSD.date))


def test_a_query_string_literal_matches_a_string_field(depot_client: TestClient) -> None:
    assert asked(depot_client, PREFIXES + f'ASK {{ <{DATA}a> depot:tags "spare" }}')


def test_a_bound_model_source_states_its_objects_with_their_class_and_label(depot_client: TestClient) -> None:
    query = PREFIXES + "SELECT ?s ?label WHERE { ?s a onto:Site ; rdfs:label ?label } ORDER BY ?s"
    assert rows(depot_client, query) == [{"s": f"{DATA}north", "label": "north yard"}, {"s": f"{DATA}south", "label": "south yard"}]


def test_an_ask_for_a_single_pattern_as_a_client_selecting_sources_sends_it_answers_true_or_false(depot_client: TestClient) -> None:
    assert asked(depot_client, f"ASK\nWHERE\n  {{ ?v0  <{ONTO}charge>  ?v2 }}\n")
    assert not asked(depot_client, "ASK\nWHERE\n  { ?v0  <https://elsewhere.example/terms#weight>  ?v2 }\n")


def test_an_ask_around_a_subquery_answers(depot_client: TestClient) -> None:
    assert asked(depot_client, f"ASK {{\n{{ SELECT ?b WHERE {{ ?b a <{ONTO}Battery> ; <{ONTO}charge> 35 }} }}\n}}")


def test_an_ask_for_a_property_held_outside_a_class_answers(depot_client: TestClient) -> None:
    assert not asked(depot_client, f"ASK {{ ?s <{ONTO}charge> ?o . FILTER NOT EXISTS {{ ?s a <{ONTO}Battery> }} }}")
    assert asked(depot_client, f"ASK {{ ?s <{ONTO}kept_at> ?o . FILTER NOT EXISTS {{ ?o a <{ONTO}Battery> }} }}")


def test_a_get_carries_the_query_as_a_parameter(depot_client: TestClient) -> None:
    response = depot_client.get("/sparql", params={"query": COUNT}, headers={"Authorization": TOKEN})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(JSON)
    assert response.json()["results"]["bindings"][0]["n"]["value"] == "2"


def test_a_post_carries_the_query_as_its_body(depot_client: TestClient) -> None:
    headers = {"Authorization": TOKEN, "Content-Type": "application/sparql-query"}
    response = depot_client.post("/sparql", content=COUNT, headers=headers)
    assert response.status_code == 200
    assert response.json()["results"]["bindings"][0]["n"]["value"] == "2"


def test_a_select_answers_as_xml_by_accept(depot_client: TestClient) -> None:
    response = posted(depot_client, COUNT, accept="application/sparql-results+xml")
    assert response.headers["content-type"].startswith("application/sparql-results+xml")
    result = Result.parse(io.BytesIO(response.content), format="xml")
    assert [int(row[0]) for row in result] == [2]


def test_the_accept_header_picks_the_offered_type_of_the_highest_quality(depot_client: TestClient) -> None:
    preferred = posted(depot_client, COUNT, accept="application/sparql-results+xml;q=0.5, application/sparql-results+json")
    assert preferred.headers["content-type"].startswith(JSON)
    assert posted(depot_client, COUNT, accept="*/*").headers["content-type"].startswith(JSON)
    assert posted(depot_client, COUNT, accept="application/*;q=0.1, application/sparql-results+xml").headers[
        "content-type"
    ].startswith("application/sparql-results+xml")


def test_an_accept_header_taking_no_offered_type_is_refused(depot_client: TestClient) -> None:
    refused(posted(depot_client, COUNT, accept="text/csv"), 406, "application/sparql-results+json")
    refused(posted(depot_client, f"CONSTRUCT WHERE {{ <{DATA}b> ?p ?o }}", accept=JSON), 406, "text/turtle")


def test_a_construct_answers_as_turtle_and_as_n_triples_by_accept(depot_client: TestClient) -> None:
    query = PREFIXES + "CONSTRUCT { ?b onto:charge ?c } WHERE { ?b onto:charge ?c }"
    turtle = posted(depot_client, query, accept="text/turtle")
    assert turtle.headers["content-type"].startswith("text/turtle")
    triples = posted(depot_client, query, accept="application/n-triples")
    assert triples.headers["content-type"].startswith("application/n-triples")
    graph = Graph().parse(data=turtle.text, format="turtle")
    assert isomorphic(graph, Graph().parse(data=triples.text, format="nt"))
    assert (URIRef(f"{DATA}b"), URIRef(f"{ONTO}charge"), Literal(35)) in graph


def test_a_describe_answers_with_the_statements_of_the_object(depot_client: TestClient) -> None:
    response = posted(depot_client, f"DESCRIBE <{DATA}b>", accept="text/turtle")
    assert response.status_code == 200, response.text
    graph = Graph().parse(data=response.text, format="turtle")
    assert (URIRef(f"{DATA}b"), URIRef(f"{ONTO}kept_at"), URIRef(f"{DATA}south")) in graph
    assert all(subject == URIRef(f"{DATA}b") for subject in graph.subjects())


def test_the_ontology_is_a_named_graph_of_its_base_iri_apart_from_the_data(depot_client: TestClient) -> None:
    owl = "PREFIX owl: <http://www.w3.org/2002/07/owl#>\n"
    assert not asked(depot_client, owl + "ASK { ?c a owl:Class }")
    assert asked(depot_client, owl + f"ASK {{ GRAPH <{ONTO}> {{ <{ONTO}Battery> a owl:Class }} }}")
    assert rows(depot_client, "SELECT DISTINCT ?g WHERE { GRAPH ?g { ?s ?p ?o } }") == [{"g": ONTO}]


def test_the_tool_registry_is_in_no_graph(depot_client: TestClient) -> None:
    query = (
        "PREFIX sh: <http://www.w3.org/ns/shacl#>\n"
        "ASK { { ?s ?p ?o } UNION { GRAPH ?g { ?s ?p ?o } }"
        f" FILTER(STRSTARTS(STR(?p), '{SM}') || sameTerm(?o, sh:NodeShape) || (isIRI(?s) && STRSTARTS(STR(?s), '{TERMS}'))) }}"
    )
    assert not asked(depot_client, query)


def test_a_changing_tool_call_drops_the_kept_dataset(depot_client: TestClient) -> None:
    assert counted(depot_client) == 2
    assert call(depot_client, "retire", {"target": {"id": f"{DATA}a"}}, None).get("isError") is not True
    assert counted(depot_client) == 1


def test_the_dataset_is_kept_through_reads_until_the_app_invalidates_it(depot_client: TestClient) -> None:
    assert counted(depot_client) == 2
    depot.keep(depot.battery("c"))
    assert call(depot_client, "tally", {}, None)["structuredContent"] == {"count": 1}
    assert counted(depot_client) == 2
    depot.endpoint.invalidate()
    assert counted(depot_client) == 1


def test_a_rest_write_that_invalidates_shows_in_the_next_query(depot_client: TestClient) -> None:
    assert counted(depot_client) == 2
    added = depot.battery("d", 60).model_dump(mode="json", by_alias=True)
    assert depot_client.post("/batteries", json=added).status_code == 201
    assert counted(depot_client) == 3


def test_an_answer_over_the_row_cap_is_refused_and_a_paged_query_answers(depot_client: TestClient) -> None:
    refused(posted(depot_client, "SELECT * WHERE { ?s ?p ?o }"), 400, "LIMIT")
    assert len(rows(depot_client, "SELECT * WHERE { ?s ?p ?o } LIMIT 5")) == 5
    refused(posted(depot_client, "CONSTRUCT WHERE { ?s ?p ?o }", accept="text/turtle"), 400, "statements")


def test_a_query_past_the_time_limit_is_refused(depot_client: TestClient) -> None:
    query = "SELECT (COUNT(*) AS ?n) WHERE { ?a ?b ?c . ?d ?e ?f . ?g ?h ?i . ?j ?k ?l . ?m ?n ?o }"
    refused(posted(depot_client, query, path="/sparql/tight"), 503, "ran out of time")
    assert counted(depot_client) == 2


@pytest.mark.parametrize(
    "update",
    [f"INSERT DATA {{ <{DATA}z> a <{ONTO}Battery> }}", f"DELETE WHERE {{ <{DATA}a> ?p ?o }}", "LOAD <https://depot.example/more.ttl>"],
)
def test_an_update_sent_as_a_query_is_refused(depot_client: TestClient, update: str) -> None:
    refused(posted(depot_client, update), 400, "read-only")
    assert counted(depot_client) == 2


def test_an_update_field_or_body_is_refused(depot_client: TestClient) -> None:
    update = f"INSERT DATA {{ <{DATA}z> a <{ONTO}Battery> }}"
    headers = {"Authorization": TOKEN, "Content-Type": FORM}
    refused(depot_client.post("/sparql", content=urlencode({"update": update}), headers=headers), 400, "read-only")
    headers = {"Authorization": TOKEN, "Content-Type": "application/sparql-update"}
    refused(depot_client.post("/sparql", content=update, headers=headers), 400, "read-only")
    assert counted(depot_client) == 2


def test_service_is_refused(depot_client: TestClient) -> None:
    query = "SELECT * WHERE { SERVICE <https://elsewhere.example/sparql> { ?s ?p ?o } }"
    refused(posted(depot_client, query), 400, "SERVICE")
    joined = f"SELECT * WHERE {{ ?b a <{ONTO}Battery> . SERVICE <https://elsewhere.example/sparql> {{ ?b ?p ?o }} }}"
    refused(posted(depot_client, joined), 400, "SERVICE")
    nested = "ASK { { SELECT ?s WHERE { SERVICE <https://elsewhere.example/sparql> { ?s ?p ?o } } } }"
    refused(posted(depot_client, nested), 400, "SERVICE")


def test_a_dataset_of_the_requests_own_is_refused(depot_client: TestClient) -> None:
    refused(posted(depot_client, "SELECT * FROM <https://elsewhere.example/data.ttl> WHERE { ?s ?p ?o }"), 400, "FROM")
    params = {"query": COUNT, "default-graph-uri": "https://elsewhere.example/data.ttl"}
    refused(depot_client.get("/sparql", params=params, headers={"Authorization": TOKEN}), 400, "default-graph-uri")


def test_a_request_without_a_single_well_formed_query_is_refused(depot_client: TestClient) -> None:
    headers = {"Authorization": TOKEN}
    refused(posted(depot_client, "SELEC ?s WHERE { ?s ?p ?o }"), 400, "does not parse")
    refused(depot_client.get("/sparql", headers=headers), 400, "a single query")
    refused(depot_client.get("/sparql", params=[("query", COUNT), ("query", COUNT)], headers=headers), 400, "a single query")
    plain = {**headers, "Content-Type": "text/plain"}
    refused(depot_client.post("/sparql", content=COUNT, headers=plain), 415, "application/sparql-query")


def test_the_endpoint_runs_behind_the_dependencies_the_app_gives_it(depot_client: TestClient) -> None:
    assert depot_client.get("/sparql", params={"query": COUNT}).status_code == 401
