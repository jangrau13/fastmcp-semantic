"""Preconditions as the types of input parameters: Owlready2 class expressions translated to SHACL, on the target or on the
environment."""

from collections.abc import Callable
from typing import Any

import pytest
from owlready2 import And, Inverse, Not, OneOf, Or, Thing
from pydantic import BaseModel

from fastmcp_semantic import Condition, Holds, Where
from fastmcp_semantic.errors import DeclarationError, ExpressionError
from tests.fleet import T, fleet, meta, tool_set
from tests.graphs import same, shape, shown, turtle


class Done(BaseModel):
    ok: bool


def on_target(ex: Any, condition: Condition) -> Any:
    """The statements of `condition` as the target precondition of a tool on batteries."""
    tools = tool_set(ex)

    @tools.tool()
    def service(target: Where[ex.Battery, condition]) -> Done:  # type: ignore[valid-type]
        """services a battery"""
        raise AssertionError("not called")

    return shape(meta(tools, "service"), f"{T}{condition.name}")


def expected(body: str) -> Any:
    """A target precondition `t:C` of `body`."""
    return shape(turtle(f"t:C a sh:NodeShape ; sm:on sm:Target ; {body} ."), f"{T}C")


CASES: list[tuple[str, Callable[[Any], Any], str]] = [
    ("value of a literal", lambda ex: ex.note.value("spare"), 'sh:property [ sh:path ex:note ; sh:hasValue "spare" ]'),
    ("value of an individual", lambda ex: ex.part.value(ex.acme), "sh:property [ sh:path ex:part ; sh:hasValue ex:acme ]"),
    (
        "some of a class",
        lambda ex: ex.part.some(ex.Battery),
        "sh:property [ sh:path ex:part ; sh:qualifiedValueShape [ sh:class ex:Battery ] ; sh:qualifiedMinCount 1 ]",
    ),
    ("some of anything", lambda ex: ex.part.some(Thing), "sh:property [ sh:path ex:part ; sh:minCount 1 ]"),
    (
        "some of a datatype",
        lambda ex: ex.note.some(str),
        "sh:property [ sh:path ex:note ; sh:qualifiedValueShape [ sh:datatype xsd:string ] ; sh:qualifiedMinCount 1 ]",
    ),
    ("only of a class", lambda ex: ex.part.only(ex.Battery), "sh:property [ sh:path ex:part ; sh:class ex:Battery ]"),
    ("only of a datatype", lambda ex: ex.note.only(str), "sh:property [ sh:path ex:note ; sh:datatype xsd:string ]"),
    (
        "only of an expression",
        lambda ex: ex.part.only(ex.note.value("ok")),
        'sh:property [ sh:path ex:part ; sh:node [ sh:property [ sh:path ex:note ; sh:hasValue "ok" ] ] ]',
    ),
    ("min without a class", lambda ex: ex.note.min(2), "sh:property [ sh:path ex:note ; sh:minCount 2 ]"),
    ("max without a class", lambda ex: ex.note.max(1), "sh:property [ sh:path ex:note ; sh:maxCount 1 ]"),
    ("exactly without a class", lambda ex: ex.note.exactly(1), "sh:property [ sh:path ex:note ; sh:minCount 1 ; sh:maxCount 1 ]"),
    (
        "min of a class",
        lambda ex: ex.part.min(2, ex.Battery),
        "sh:property [ sh:path ex:part ; sh:qualifiedValueShape [ sh:class ex:Battery ] ; sh:qualifiedMinCount 2 ]",
    ),
    (
        "max of a class",
        lambda ex: ex.part.max(3, ex.Battery),
        "sh:property [ sh:path ex:part ; sh:qualifiedValueShape [ sh:class ex:Battery ] ; sh:qualifiedMaxCount 3 ]",
    ),
    (
        "exactly of a class",
        lambda ex: ex.part.exactly(1, ex.Battery),
        "sh:property [ sh:path ex:part ; sh:qualifiedValueShape [ sh:class ex:Battery ] ;"
        " sh:qualifiedMinCount 1 ; sh:qualifiedMaxCount 1 ]",
    ),
    (
        "and",
        lambda ex: ex.Battery & ex.note.value("spare"),
        'sh:and ( [ sh:class ex:Battery ] [ sh:property [ sh:path ex:note ; sh:hasValue "spare" ] ] )',
    ),
    ("and by its name", lambda ex: And([ex.Battery, ex.Component]), "sh:and ( [ sh:class ex:Battery ] [ sh:class ex:Component ] )"),
    ("or", lambda ex: ex.Battery | ex.Product, "sh:or ( [ sh:class ex:Battery ] [ sh:class ex:Product ] )"),
    ("or by its name", lambda ex: Or([ex.Battery, ex.Product]), "sh:or ( [ sh:class ex:Battery ] [ sh:class ex:Product ] )"),
    ("not", lambda ex: Not(ex.note.value("spare")), 'sh:not [ sh:property [ sh:path ex:note ; sh:hasValue "spare" ] ]'),
    (
        "inverse",
        lambda ex: Inverse(ex.part).some(ex.Product),
        "sh:property [ sh:path [ sh:inversePath ex:part ] ; sh:qualifiedValueShape [ sh:class ex:Product ] ;"
        " sh:qualifiedMinCount 1 ]",
    ),
    ("oneOf", lambda ex: OneOf([ex.acme]), "sh:in ( ex:acme )"),
    (
        "nested",
        lambda ex: ex.part.some(ex.Battery & Not(ex.note.value("spare"))),
        "sh:property [ sh:path ex:part ; sh:qualifiedMinCount 1 ; sh:qualifiedValueShape [ sh:and ( [ sh:class ex:Battery ]"
        ' [ sh:not [ sh:property [ sh:path ex:note ; sh:hasValue "spare" ] ] ] ) ] ]',
    ),
]


@pytest.mark.parametrize(("case", "expression", "body"), CASES, ids=[c[0] for c in CASES])
def test_a_class_expression_becomes_its_shacl_counterpart(case: str, expression: Callable[[Any], Any], body: str) -> None:
    ex = fleet()
    got = on_target(ex, Condition("C", expression(ex)))
    assert same(got, expected(body)), f"{case}:\n{shown(got)}"


def test_a_target_precondition_carries_its_description() -> None:
    ex = fleet()
    got = on_target(ex, Condition("C", ex.note.value("spare"), description="the battery is kept as a spare"))
    want = expected('sh:description "the battery is kept as a spare" ; sh:property [ sh:path ex:note ; sh:hasValue "spare" ]')
    assert same(got, want), shown(got)


def test_a_target_precondition_names_the_target_class_and_refines_it() -> None:
    ex = fleet()
    tools = tool_set(ex)
    spare = Condition("Spare", ex.note.value("spare"))

    @tools.tool()
    def recycle(target: Where[ex.Battery, spare]) -> Done:  # type: ignore[valid-type]
        """recycles"""
        raise AssertionError("not called")

    entry = next(t for t in tools.listing()["tools"] if t["name"] == "recycle")
    assert entry["inputSchema"] == {"type": "object", "properties": {"target": {"type": "object"}}, "required": ["target"]}
    graph = meta(tools, "recycle")
    want = turtle("t:recycle sm:target ex:Battery ; sm:precondition t:Spare ; sm:input t:RecycleInput .")
    assert all(triple in graph for triple in want)


def test_an_environment_precondition_targets_its_class_and_is_no_input() -> None:
    ex = fleet()
    tools = tool_set(ex)
    noted = Condition("Noted", ex.note.min(1), every=ex.Component, description="every component carries a note")

    @tools.tool(read_only=True)
    def tally(noted: Holds[noted]) -> Done:  # type: ignore[valid-type]
        """counts"""
        raise AssertionError("not called")

    entry = next(t for t in tools.listing()["tools"] if t["name"] == "tally")
    assert entry["inputSchema"] == {"type": "object", "properties": {}}
    got = shape(meta(tools, "tally"), f"{T}Noted")
    want = turtle(
        't:Noted a sh:NodeShape ; sm:on sm:Environment ; sh:description "every component carries a note" ;'
        " sh:targetClass ex:Component ; sh:property [ sh:path ex:note ; sh:minCount 1 ] ."
    )
    assert same(got, want), shown(got)


def test_an_environment_precondition_without_a_class_to_target_is_refused() -> None:
    ex = fleet()
    tools = tool_set(ex)
    loose = Condition("Loose", ex.note.min(1))
    with pytest.raises(DeclarationError, match="Loose"):

        @tools.tool(read_only=True)
        def tally(loose: Holds[loose]) -> Done:  # type: ignore[valid-type]
            """counts"""
            raise AssertionError("not called")


def test_a_target_precondition_with_a_class_to_target_is_refused() -> None:
    ex = fleet()
    tools = tool_set(ex)
    every = Condition("Every", ex.note.min(1), every=ex.Component)
    with pytest.raises(DeclarationError, match="Every"):

        @tools.tool()
        def service(target: Where[ex.Battery, every]) -> Done:  # type: ignore[valid-type]
            """services"""
            raise AssertionError("not called")


def test_an_expression_shacl_cannot_say_is_refused_pointing_to_a_turtle_shape() -> None:
    ex = fleet()
    with pytest.raises(ExpressionError, match="Selfish.*Turtle"):
        on_target(ex, Condition("Selfish", ex.part.has_self()))


def test_a_condition_needs_an_expression_or_a_turtle_shape() -> None:
    with pytest.raises(DeclarationError, match="Empty"):
        Condition("Empty")
