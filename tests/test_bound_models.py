"""App models bound to a class of the agent's TBox are that class: fields of their type name the class, values cross as ids, and they may
be targets and precondition focuses. Models bound to no class stay the app's own types: nested shapes, never targets."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import BaseModel
from rdflib import URIRef
from starlette.testclient import TestClient

from fastmcp_semantic import Condition, Holds, SemanticModel, SemanticTools, Target, Where
from fastmcp_semantic.errors import DeclarationError, OwnClassError
from fastmcp_semantic.terms import SM
from tests.fleet import EX, T, fleet, meta, tool_set
from tests.graphs import same, shape, shown, turtle
from tests.wire import call


def ticket_model(ex: Any) -> type[SemanticModel]:
    class Ticket(SemanticModel, of=ex.Ticket):
        """a repair ticket"""

    return Ticket


class Note(BaseModel):
    text: str


def test_a_bound_model_is_its_tbox_class_and_no_class_of_the_app() -> None:
    ex = fleet()
    ticket = ticket_model(ex)
    tools = tool_set(ex)

    class Board(BaseModel):
        open: ticket  # type: ignore[valid-type]

    @tools.tool(read_only=True)
    def board() -> Board:
        """shows the board"""
        raise AssertionError("not called")

    assert tools.class_of(ticket) is ex.Ticket
    assert tools.ontology.world[f"{T}Ticket"] is None


def test_a_field_of_a_bound_model_names_its_class_and_crosses_as_an_id() -> None:
    ex = fleet()
    ticket = ticket_model(ex)
    tools = tool_set(ex)

    class Board(BaseModel):
        open: ticket  # type: ignore[valid-type]
        note: Note

    @tools.tool(read_only=True)
    def board() -> Board:
        """shows the board"""
        raise AssertionError("not called")

    got = shape(meta(tools, "board"), f"{T}Board")
    want = turtle(
        """
        t:Board a sh:NodeShape ;
          sh:property [ sh:path t:open ; sh:name "open" ; sh:class ex:Ticket ; sh:minCount 1 ; sh:maxCount 1 ] ,
                      [ sh:path t:note ; sh:name "note" ; sh:node t:Note ; sh:minCount 1 ; sh:maxCount 1 ] .
        """
    )
    assert same(got, want), shown(got)


def test_a_bound_model_may_be_a_target_and_a_precondition_focus() -> None:
    ex = fleet()
    ticket = ticket_model(ex)
    tools = tool_set(ex)
    opened = Condition("Open", ex.Ticket & ex.status.value("open"), description="the ticket is open")

    @tools.tool()
    def close(target: Where[ticket, opened]) -> Note:  # type: ignore[valid-type]
        """closes a ticket"""
        raise AssertionError("not called")

    graph = meta(tools, "close")
    assert (URIRef(f"{T}close"), SM.target, URIRef(f"{EX}Ticket")) in graph
    got = shape(graph, f"{T}Open")
    want = turtle(
        't:Open a sh:NodeShape ; sm:on sm:Target ; sh:description "the ticket is open" ;'
        ' sh:and ( [ sh:class ex:Ticket ] [ sh:property [ sh:path ex:status ; sh:hasValue "open" ] ] ) .'
    )
    assert same(got, want), shown(got)


def test_an_environment_precondition_may_target_a_bound_model() -> None:
    ex = fleet()
    ticket = ticket_model(ex)
    tools = tool_set(ex)
    filed = Condition("Filed", ex.status.min(1), every=ticket)

    @tools.tool(read_only=True)
    def count(filed: Holds[filed]) -> Note:  # type: ignore[valid-type]
        """counts tickets"""
        raise AssertionError("not called")

    assert (URIRef(f"{T}Filed"), URIRef("http://www.w3.org/ns/shacl#targetClass"), URIRef(f"{EX}Ticket")) in meta(tools, "count")


def test_a_model_bound_to_no_class_is_no_target() -> None:
    tools = tool_set(fleet())
    with pytest.raises(OwnClassError, match="annotate.*not in the agent's TBox"):

        @tools.tool()
        def annotate(target: Target[Note]) -> Note:  # type: ignore[valid-type]
            """annotates"""
            raise AssertionError("not called")


def test_a_semantic_model_needs_a_class_to_be_bound_to() -> None:
    with pytest.raises(DeclarationError, match="Loose"):

        class Loose(SemanticModel):
            pass


def test_a_bound_model_has_no_fields_beside_its_id_and_label() -> None:
    ex = fleet()
    with pytest.raises(DeclarationError, match="Fat.*status"):

        class Fat(SemanticModel, of=ex.Ticket):
            status: str


@pytest.fixture
def ticket_client() -> Iterator[TestClient]:
    """A tool set with a tool on open tickets, giving back the ticket it was called on."""
    ex = fleet()
    bound = ticket_model(ex)
    app = FastAPI()
    tools = SemanticTools(app.mcp(), prefix="t", namespace=T, ontologies={"ex": ex})
    opened = Condition("Open", ex.status.value("open"))

    class Closed(BaseModel):
        ticket: bound  # type: ignore[valid-type]

    @tools.tool()
    def close(target: Where[bound, opened]) -> Closed:  # type: ignore[valid-type]
        """closes a ticket"""
        assert isinstance(target, bound)
        return Closed(ticket=target)

    with TestClient(app, base_url="http://localhost") as client:
        yield client


def test_a_tool_on_a_bound_model_takes_and_gives_the_ticket_by_its_id(ticket_client: TestClient) -> None:
    result = call(ticket_client, "close", {"target": {"id": f"{EX}ticket7"}}, None)
    assert result["structuredContent"] == {"ticket": {"id": f"{EX}ticket7"}}
