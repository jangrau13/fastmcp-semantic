"""The app's own types ontologized: each model an OWL class in the tool set's namespace with its fields as properties, plus its node
shape; a field holding another model of the app a nested shape, a field holding an external class its class."""

from datetime import date
from typing import Annotated, Any, Literal

import pytest
from owlready2 import EXACTLY, MAX, ONLY, DataPropertyClass, ObjectPropertyClass, Restriction, ThingClass
from pydantic import BaseModel, Field
from rdflib import URIRef

from fastmcp_semantic import Condition, Holds, Kind, Object, Target, Where
from fastmcp_semantic.errors import DeclarationError, FieldTypeError, OwnClassError
from fastmcp_semantic.terms import SM
from tests.fleet import T, fleet, meta, tool_set
from tests.graphs import same, shape, shown, turtle


class Part(BaseModel):
    """a part of a vehicle"""

    label: str
    grams: float | None = None


def restrictions(cls: ThingClass, prop: Any) -> dict[int, Any]:
    """The restrictions of `cls` on `prop` by their type, with their value or cardinality."""
    found: dict[int, Any] = {}
    for r in cls.is_a:
        if isinstance(r, Restriction) and r.property is prop:
            found[r.type] = r.value if r.type == ONLY else r.cardinality
    return found


def sheet_model(ex: Any) -> type[BaseModel]:
    """Sheet with its owner a product of `ex` and its sort a kind of product."""

    class Sheet(BaseModel):
        """a sheet of parts"""

        title: Annotated[str, Field(description="the sheet's title")]
        parts: list[Part] = Field(default_factory=list)
        main: Part
        grade: Literal["A", "B"]
        issued: date
        owner: Object[ex.Product]  # type: ignore[name-defined]
        sort: Kind[ex.Product]  # type: ignore[name-defined]

    return Sheet


def declared(ex: Any) -> tuple[Any, type[BaseModel]]:
    tools = tool_set(ex)
    sheet = sheet_model(ex)

    @tools.tool(read_only=True)
    def read(code: str) -> sheet:  # type: ignore[valid-type]
        """reads a sheet"""
        raise AssertionError("not called")

    return tools, sheet


def test_a_model_is_an_owl_class_in_the_tool_sets_namespace() -> None:
    tools, sheet = declared(fleet())
    assert tools.class_of(sheet).iri == f"{T}Sheet"
    assert tools.class_of(Part).iri == f"{T}Part"
    assert tools.ontology.base_iri == T


def test_a_models_fields_are_properties_its_class_restricts() -> None:
    tools, sheet = declared(fleet())
    onto = tools.ontology
    cls = tools.class_of(sheet)
    assert isinstance(onto.title, DataPropertyClass)
    assert restrictions(cls, onto.title) == {ONLY: str, EXACTLY: 1}
    assert restrictions(cls, onto.issued) == {ONLY: date, EXACTLY: 1}
    assert restrictions(tools.class_of(Part), onto.grams) == {ONLY: float, MAX: 1}


def test_a_field_holding_another_model_is_an_object_property_to_its_class() -> None:
    tools, sheet = declared(fleet())
    onto = tools.ontology
    part = tools.class_of(Part)
    assert isinstance(onto.parts, ObjectPropertyClass)
    assert restrictions(tools.class_of(sheet), onto.parts) == {ONLY: part}
    assert restrictions(tools.class_of(sheet), onto.main) == {ONLY: part, EXACTLY: 1}


def test_a_field_holding_an_external_class_is_an_object_property_to_that_class() -> None:
    ex = fleet()
    tools, sheet = declared(ex)
    assert restrictions(tools.class_of(sheet), tools.ontology.owner) == {ONLY: ex.Product, EXACTLY: 1}


def test_a_tools_input_is_a_class_of_its_parameters() -> None:
    tools, _ = declared(fleet())
    cls = tools.ontology.ReadInput
    assert cls.iri == f"{T}ReadInput"
    assert restrictions(cls, tools.ontology.code) == {ONLY: str, EXACTLY: 1}


def test_a_models_node_shape_nests_the_apps_models_and_names_external_classes() -> None:
    tools, _ = declared(fleet())
    graph = meta(tools, "read")
    expected = turtle(
        """
        t:Sheet a sh:NodeShape ; sh:description "a sheet of parts" ;
          sh:property [ sh:path t:title ; sh:name "title" ; sh:datatype xsd:string ; sh:minCount 1 ; sh:maxCount 1 ;
                        sh:description "the sheet's title" ] ,
                      [ sh:path t:parts ; sh:name "parts" ; sh:node t:Part ] ,
                      [ sh:path t:main ; sh:name "main" ; sh:node t:Part ; sh:minCount 1 ; sh:maxCount 1 ] ,
                      [ sh:path t:grade ; sh:name "grade" ; sh:in ( "A" "B" ) ; sh:minCount 1 ; sh:maxCount 1 ] ,
                      [ sh:path t:issued ; sh:name "issued" ; sh:datatype xsd:date ; sh:minCount 1 ; sh:maxCount 1 ] ,
                      [ sh:path t:owner ; sh:name "owner" ; sh:class ex:Product ; sh:minCount 1 ; sh:maxCount 1 ] ,
                      [ sh:path t:sort ; sh:name "sort" ; sh:nodeKind sh:IRI ; sh:minCount 1 ; sh:maxCount 1 ;
                        sh:node [ a sh:NodeShape ;
                                  sh:property [ sh:path [ sh:zeroOrMorePath rdfs:subClassOf ] ; sh:hasValue ex:Product ] ] ] .
        """
    )
    assert same(shape(graph, f"{T}Sheet"), shape(expected, f"{T}Sheet")), shown(shape(graph, f"{T}Sheet"))
    part = turtle(
        """
        t:Part a sh:NodeShape ; sh:description "a part of a vehicle" ;
          sh:property [ sh:path t:label ; sh:name "label" ; sh:datatype xsd:string ; sh:minCount 1 ; sh:maxCount 1 ] ,
                      [ sh:path t:grams ; sh:name "grams" ; sh:datatype xsd:double ; sh:maxCount 1 ] .
        """
    )
    assert same(shape(graph, f"{T}Part"), part), shown(shape(graph, f"{T}Part"))


def test_a_shape_two_tools_name_is_stated_by_the_first_and_named_by_the_second() -> None:
    tools, sheet = declared(fleet())

    @tools.tool(read_only=True)
    def again(code: str) -> sheet:  # type: ignore[valid-type]
        """reads a sheet again"""
        raise AssertionError("not called")

    graph = meta(tools, "again")
    assert list(graph.predicate_objects(URIRef(f"{T}Sheet"))) == []
    assert (URIRef(f"{T}again"), SM.output, URIRef(f"{T}Sheet")) in graph


def test_a_class_of_the_app_cannot_be_a_target() -> None:
    tools, sheet = declared(fleet())
    own = tools.class_of(sheet)
    with pytest.raises(OwnClassError, match="mend") as raised:

        @tools.tool()
        def mend(target: Target[own]) -> Part:  # type: ignore[valid-type]
            """mends a sheet"""
            raise AssertionError("not called")

    assert "target" in str(raised.value)
    assert "not in the agent's TBox" in str(raised.value)


def test_a_model_of_the_app_cannot_be_a_target() -> None:
    tools = tool_set(fleet())
    with pytest.raises(OwnClassError, match="mend.*not in the agent's TBox"):

        @tools.tool()
        def mend(target: Target[Part]) -> Part:  # type: ignore[valid-type]
            """mends a part"""
            raise AssertionError("not called")


def test_a_class_of_the_app_cannot_be_an_environment_preconditions_focus() -> None:
    ex = fleet()
    tools, sheet = declared(ex)
    every_sheet = Condition("Sheeted", ex.note.min(1), every=tools.class_of(sheet))
    with pytest.raises(OwnClassError, match="Sheeted.*not in the agent's TBox"):

        @tools.tool()
        def file(sheeted: Holds[every_sheet]) -> Part:  # type: ignore[valid-type]
            """files the sheets"""
            raise AssertionError("not called")


def test_a_class_of_the_app_cannot_be_a_precondition_class() -> None:
    ex = fleet()
    tools, sheet = declared(ex)
    sheeted = Condition("OnSheet", ex.part.some(tools.class_of(sheet)))
    with pytest.raises(OwnClassError, match="OnSheet"):

        @tools.tool()
        def file(target: Where[ex.Battery, sheeted]) -> Part:  # type: ignore[valid-type]
            """files the battery"""
            raise AssertionError("not called")


def test_a_field_of_a_type_with_no_datatype_is_refused_naming_the_model_and_the_field() -> None:
    tools = tool_set(fleet())

    class Odd(BaseModel):
        blob: bytes

    with pytest.raises(FieldTypeError, match="Odd.*blob"):

        @tools.tool(read_only=True)
        def odd() -> Odd:
            """gives an odd value"""
            raise AssertionError("not called")


def test_a_field_that_may_be_null_without_a_default_is_refused() -> None:
    tools = tool_set(fleet())

    with pytest.raises(DeclarationError, match="weigh.*grams"):

        @tools.tool(read_only=True)
        def weigh(grams: float | None) -> Part:
            """weighs"""
            raise AssertionError("not called")


def test_a_tool_cannot_take_the_name_of_the_check_tool() -> None:
    tools = tool_set(fleet())
    with pytest.raises(DeclarationError, match="check"):

        @tools.tool(read_only=True)
        def check(witness: str) -> Part:
            """checks"""
            raise AssertionError("not called")


def test_a_tool_has_a_single_precondition() -> None:
    ex = fleet()
    tools = tool_set(ex)
    spare = Condition("Spare", ex.note.value("spare"))
    noted = Condition("Noted", ex.note.min(1), every=ex.Component)
    with pytest.raises(DeclarationError, match="swap.*precondition"):

        @tools.tool()
        def swap(target: Where[ex.Battery, spare], noted: Holds[noted]) -> Part:  # type: ignore[valid-type]
            """swaps"""
            raise AssertionError("not called")
