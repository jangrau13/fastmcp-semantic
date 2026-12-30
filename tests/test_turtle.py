"""The Turtle escape: a precondition given as a shape by its id in Turtle, for what OWL cannot say."""

from typing import Any

import pytest
from pydantic import BaseModel

from fastmcp_semantic import Condition, Holds, Where
from fastmcp_semantic.errors import DeclarationError, OwnClassError, TurtleShapeError
from tests.fleet import T, fleet, meta, tool_set
from tests.graphs import same, shape, shown, turtle

RECENT = """
t:Recent a sh:NodeShape ;
  sh:description "every product was noted this year" ;
  sh:targetClass ex:Product ;
  sh:sparql [ a sh:SPARQLConstraint ;
    sh:select "SELECT $this WHERE { FILTER NOT EXISTS { $this <https://fleet.example/terms#note> ?n } }" ] .
"""

CHAINED = """
t:Chained a sh:NodeShape ;
  sh:property [ sh:path ( ex:part ex:part ) ; sh:class ex:Battery ; sh:minCount 1 ] .
"""


class Done(BaseModel):
    ok: bool


def statements_of(text: str, iri: str) -> Any:
    return shape(turtle(text), iri)


def test_an_environment_precondition_in_turtle_keeps_its_sparql_constraint() -> None:
    ex = fleet()
    tools = tool_set(ex)
    recent = Condition("Recent", turtle=RECENT)

    @tools.tool(read_only=True)
    def audit(recent: Holds[recent]) -> Done:  # type: ignore[valid-type]
        """audits"""
        raise AssertionError("not called")

    got = shape(meta(tools, "audit"), f"{T}Recent")
    want = statements_of(RECENT + "t:Recent sm:on sm:Environment .", f"{T}Recent")
    assert same(got, want), shown(got)


def test_a_target_precondition_in_turtle_keeps_its_path_sequence() -> None:
    ex = fleet()
    tools = tool_set(ex)
    chained = Condition("Chained", turtle=CHAINED, description="a part of a part is a battery")

    @tools.tool()
    def strip(target: Where[ex.Product, chained]) -> Done:  # type: ignore[valid-type]
        """strips"""
        raise AssertionError("not called")

    got = shape(meta(tools, "strip"), f"{T}Chained")
    want = statements_of(CHAINED + 't:Chained sm:on sm:Target ; sh:description "a part of a part is a battery" .', f"{T}Chained")
    assert same(got, want), shown(got)


def test_a_turtle_shape_missing_its_id_is_refused_naming_the_condition() -> None:
    ex = fleet()
    tools = tool_set(ex)
    missing = Condition("Missing", turtle=CHAINED)
    with pytest.raises(TurtleShapeError, match="Missing"):

        @tools.tool()
        def strip(target: Where[ex.Product, missing]) -> Done:  # type: ignore[valid-type]
            """strips"""
            raise AssertionError("not called")


def test_turtle_that_does_not_parse_is_refused_naming_the_condition() -> None:
    ex = fleet()
    tools = tool_set(ex)
    broken = Condition("Broken", turtle="t:Broken a sh:NodeShape ; sh:property [ sh:path ")
    with pytest.raises(TurtleShapeError, match="Broken"):

        @tools.tool()
        def strip(target: Where[ex.Product, broken]) -> Done:  # type: ignore[valid-type]
            """strips"""
            raise AssertionError("not called")


def test_a_turtle_shape_and_a_class_to_target_are_refused_together() -> None:
    ex = fleet()
    with pytest.raises(DeclarationError, match="Recent"):
        Condition("Recent", turtle=RECENT, every=ex.Product)


def test_a_turtle_environment_shape_that_targets_nothing_is_refused() -> None:
    ex = fleet()
    tools = tool_set(ex)
    chained = Condition("Chained", turtle=CHAINED)
    with pytest.raises(DeclarationError, match="Chained"):

        @tools.tool(read_only=True)
        def audit(chained: Holds[chained]) -> Done:  # type: ignore[valid-type]
            """audits"""
            raise AssertionError("not called")


def test_a_turtle_shape_that_targets_a_class_of_the_app_is_refused() -> None:
    ex = fleet()
    tools = tool_set(ex)

    @tools.tool(read_only=True)
    def finish() -> Done:
        """finishes"""
        raise AssertionError("not called")

    own = Condition("Own", turtle="t:Own a sh:NodeShape ; sh:targetClass t:Done ; sh:property [ sh:path t:ok ; sh:minCount 1 ] .")
    with pytest.raises(OwnClassError, match="Own"):

        @tools.tool(read_only=True)
        def audit(own: Holds[own]) -> Done:  # type: ignore[valid-type]
            """audits"""
            raise AssertionError("not called")
