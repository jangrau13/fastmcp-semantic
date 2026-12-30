"""The generated check tool, and facts kept per session key: recorded by tool code or computed by a hook."""

from collections.abc import Iterator
from typing import Annotated

import pytest
from fastapi import FastAPI
from pydantic import BaseModel, Field
from starlette.testclient import TestClient

from fastmcp_semantic import Declares, Fact, Facts, FactStore, SemanticTools
from tests.fleet import T, fleet, meta, tool_set
from tests.graphs import same, shape, shown, turtle
from tests.wire import call, error_text, listed

STAMPED = "https://garage.example/terms#Stamped"


def holds(client: TestClient, witness: str, key: str | None) -> bool:
    result = call(client, "check", {"witness": witness}, key)
    assert result.get("isError") is not True, result
    held: bool = result["structuredContent"]["holds"]
    return held


def test_a_fact_holds_only_once_tool_code_recorded_it_under_the_session_key(garage_client: TestClient) -> None:
    assert not holds(garage_client, STAMPED, "trace-stamp")
    stamped = call(garage_client, "stamp", {"reason": "yearly"}, "trace-stamp")
    assert stamped.get("isError") is not True and stamped["structuredContent"] == {}
    assert holds(garage_client, STAMPED, "trace-stamp")


def test_facts_under_different_keys_are_kept_apart(garage_client: TestClient) -> None:
    call(garage_client, "stamp", {}, "trace-a")
    assert holds(garage_client, STAMPED, "trace-a")
    assert not holds(garage_client, STAMPED, "trace-b")


def test_a_fact_no_tool_declares_does_not_hold(garage_client: TestClient) -> None:
    call(garage_client, "stamp", {}, "trace-other")
    assert not holds(garage_client, "https://garage.example/terms#Polished", "trace-other")


def test_a_tool_that_records_facts_refuses_a_call_without_a_session_key(garage_client: TestClient) -> None:
    text = error_text(call(garage_client, "stamp", {}, None))
    assert "stamp" in text and "io.github.jangrau13/session" in text


def test_check_refuses_a_call_without_a_session_key(garage_client: TestClient) -> None:
    text = error_text(call(garage_client, "check", {"witness": STAMPED}, None))
    assert "check" in text and "io.github.jangrau13/session" in text


def test_every_tool_set_has_the_check_tool_marked_as_the_hosts() -> None:
    graph = meta(tool_set(fleet()), "check")
    expected = turtle(
        """
        t:check sm:role sm:Check ; sm:input t:CheckInput ; sm:output t:CheckOutput .
        t:CheckInput a sh:NodeShape ;
          sh:property [ sh:path t:witness ; sh:name "witness" ; sh:datatype xsd:string ; sh:minCount 1 ; sh:maxCount 1 ] .
        t:CheckOutput a sh:NodeShape ;
          sh:property [ sh:path t:holds ; sh:name "holds" ; sh:datatype xsd:boolean ; sh:minCount 1 ; sh:maxCount 1 ] .
        """
    )
    assert same(graph, expected), shown(graph)


def test_a_declared_witness_is_stated_with_its_description_in_the_output() -> None:
    tools = tool_set(fleet())
    polished = Fact("Polished", description="the car shines")

    @tools.tool()
    def polish(facts: Facts) -> Declares[polished]:  # type: ignore[valid-type]
        """polishes the car"""
        return facts.record(polished)

    graph = shape(meta(tools, "polish"), f"{T}PolishOutput")
    expected = shape(turtle('t:PolishOutput a sh:NodeShape ; sm:declares t:Polished . t:Polished sh:description "the car shines" .'), f"{T}PolishOutput")
    assert same(graph, expected), shown(graph)


class Level(BaseModel):
    litres: Annotated[float, Field(description="fuel in the tank")]


@pytest.fixture
def hooked() -> Iterator[TestClient]:
    """A tool set whose fact Fuelled is computed on demand from the litres a call to refuel recorded per session key."""
    app = FastAPI()
    tools = SemanticTools(app.mcp(), prefix="t", namespace=T, ontologies={"ex": fleet()})
    fuelled = Fact("Fuelled", description="the tank holds fuel")
    tanks: dict[str, float] = {}

    @tools.tool()
    def refuel(litres: float, facts: Facts) -> Level:
        """fills the tank"""
        tanks[facts.key] = litres
        return Level(litres=litres)

    @tools.computes(fuelled)
    def full(key: str) -> bool:
        return tanks.get(key, 0.0) > 0.0

    with TestClient(app, base_url="http://localhost") as client:
        yield client


def test_a_hook_computes_a_fact_on_demand_per_session_key(hooked: TestClient) -> None:
    assert [t["name"] for t in listed(hooked) if t["name"] == "check"] == ["check"]
    assert not holds(hooked, f"{T}Fuelled", "trace-hook")
    call(hooked, "refuel", {"litres": 20.0}, "trace-hook")
    assert holds(hooked, f"{T}Fuelled", "trace-hook")
    assert not holds(hooked, f"{T}Fuelled", "trace-dry")


def test_the_store_keeps_facts_per_key() -> None:
    store = FactStore()
    store.record("trace-1", f"{T}Stamped")
    assert store.holds("trace-1", f"{T}Stamped")
    assert not store.holds("trace-2", f"{T}Stamped")
    assert not store.holds("trace-1", f"{T}Polished")


def test_the_store_asks_a_hook_for_a_fact_it_did_not_record() -> None:
    store = FactStore()
    store.hook(f"{T}Even", lambda key: key.endswith("2"))
    assert store.holds("trace-2", f"{T}Even")
    assert not store.holds("trace-1", f"{T}Even")
