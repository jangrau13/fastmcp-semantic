"""A small fleet ontology in a world of its own, and tool sets over it, so every test declares its tools afresh."""

import types

from fastmcp import FastMCP
from owlready2 import DataProperty, ObjectProperty, Ontology, Thing, World
from rdflib import Graph

from fastmcp_semantic import SemanticTools
from fastmcp_semantic.terms import SEMANTIC_KEY
from tests.graphs import statements

EX = "https://fleet.example/terms#"
T = "https://tools.example/terms#"


def fleet() -> Ontology:
    """Products and components, batteries among the components, tickets with a status, a note on anything and parts of anything; acme is
    a product."""
    world = World()
    ex = world.get_ontology(EX)
    with ex:
        product = types.new_class("Product", (Thing,))
        component = types.new_class("Component", (Thing,))
        types.new_class("Battery", (component,))
        note = types.new_class("note", (DataProperty,))
        note.range = [str]
        types.new_class("part", (ObjectProperty,))
        types.new_class("Ticket", (Thing,))
        status = types.new_class("status", (DataProperty,))
        status.range = [str]
        product("acme")
    return ex


def tool_set(ex: Ontology) -> SemanticTools:
    """An empty tool set `t` over `ex`."""
    return SemanticTools(FastMCP("tests"), prefix="t", namespace=T, ontologies={"ex": ex})


def meta(tools: SemanticTools, name: str) -> Graph:
    """The statements of the tool `name`'s semantic metadata."""
    entry = next(t for t in tools.listing()["tools"] if t["name"] == name)
    return statements(entry["_meta"][SEMANTIC_KEY])
