"""RDF helpers of the tests: semantic metadata read as statements, and the statements of a shape."""

import json
from typing import Any

from rdflib import BNode, Graph, URIRef
from rdflib.compare import isomorphic, to_isomorphic

PREFIXES = """
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
@prefix sm: <https://jangrau13.github.io/semantic-mcp/terms#> .
@prefix ex: <https://fleet.example/terms#> .
@prefix t: <https://tools.example/terms#> .
"""


def statements(jsonld: dict[str, Any]) -> Graph:
    """The statements of a JSON-LD document."""
    return Graph().parse(data=json.dumps(jsonld), format="json-ld")


def turtle(text: str) -> Graph:
    """The statements of Turtle under the tests' prefixes."""
    return Graph().parse(data=PREFIXES + text, format="turtle")


def shape(graph: Graph, iri: str) -> Graph:
    """The statements of the node `iri` and of every node without an IRI they lead to."""
    found = Graph()
    todo: list[URIRef | BNode] = [URIRef(iri)]
    seen: set[URIRef | BNode] = set()
    while todo:
        node = todo.pop()
        if node in seen:
            continue
        seen.add(node)
        for p, o in graph.predicate_objects(node):
            found.add((node, p, o))
            if isinstance(o, BNode):
                todo.append(o)
    return found


def same(left: Graph, right: Graph) -> bool:
    """Whether two graphs hold the same statements up to the labels of nodes without an IRI."""
    return isomorphic(to_isomorphic(left), to_isomorphic(right))


def shown(graph: Graph) -> str:
    """A graph as Turtle, for failure messages."""
    return graph.serialize(format="turtle")
