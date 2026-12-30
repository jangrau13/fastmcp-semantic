"""Shapes given in Turtle, for what OWL cannot say: the statements of a shape by its id and of every node they lead to."""

from collections.abc import Mapping

from rdflib import BNode, Graph, URIRef
from rdflib.plugins.parsers.notation3 import BadSyntax
from rdflib.term import Node

from .errors import TurtleShapeError


def shape_statements(subject: str, text: str, iri: URIRef, prefixes: Mapping[str, str]) -> Graph:
    """The statements of the shape `iri` in the Turtle `text`, read under `prefixes` and the prefixes `text` declares, with the
    statements of every node they lead to that `text` states something of."""
    header = "".join(f"@prefix {prefix}: <{namespace}> .\n" for prefix, namespace in prefixes.items())
    try:
        parsed = Graph().parse(data=header + text, format="turtle")
    except BadSyntax as broken:
        raise TurtleShapeError(subject, None, f"the Turtle does not parse: {broken}") from broken
    if (iri, None, None) not in parsed:
        raise TurtleShapeError(subject, None, f"the Turtle states nothing of {iri}")
    found = Graph()
    todo: list[Node] = [iri]
    seen: set[Node] = {iri}
    while todo:
        node = todo.pop()
        for p, o in parsed.predicate_objects(node):
            found.add((node, p, o))
            if isinstance(o, BNode | URIRef) and o not in seen and (o, None, None) in parsed:
                seen.add(o)
                todo.append(o)
    return found
