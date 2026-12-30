"""Owlready2 class expressions as SHACL: a named class as `sh:class`, `&`, `|` and `Not` as `sh:and`, `sh:or` and `sh:not`, `OneOf` as
`sh:in`, restrictions as property shapes (`some` and qualified counts as qualified value shapes, `only` as the values' class, datatype or
shape, `value` as `sh:hasValue`) and `Inverse` as an inverse path."""

from collections.abc import Callable, Sequence
from typing import Any

from owlready2 import EXACTLY, MAX, MIN, ONLY, SOME, VALUE, And, Inverse, Not, OneOf, Or, Restriction, Thing, ThingClass
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.collection import Collection
from rdflib.namespace import RDF, SH
from rdflib.term import Node

from .datatypes import datatype_of
from .errors import ExpressionError, OwnClassError

NOT_IN_TBOX = "is a class of the app, which is not in the agent's TBox: the client's vocabulary is fixed in advance and no tool server's ontology joins it"
"""Why a class of the app cannot be a target or a precondition's class."""


class ShapeWriter:
    """Writes the SHACL counterpart of class expressions into `graph`, for the condition `subject`, refusing classes `owns` claims."""

    def __init__(self, graph: Graph, subject: str, owns: Callable[[Any], bool]) -> None:
        self.graph = graph
        self.subject = subject
        self.owns = owns

    def constrain(self, shape: Node, expression: Any) -> None:
        """States on `shape` that its focus is an instance of `expression`."""
        if expression is Thing:
            return
        if isinstance(expression, ThingClass):
            self.graph.add((shape, SH["class"], self.class_iri(expression)))
        elif isinstance(expression, Restriction):
            self._restriction(shape, expression)
        elif isinstance(expression, And):
            self.graph.add((shape, SH["and"], self._shapes(expression.Classes)))
        elif isinstance(expression, Or):
            self.graph.add((shape, SH["or"], self._shapes(expression.Classes)))
        elif isinstance(expression, Not):
            negated = BNode()
            self.constrain(negated, expression.Class)
            self.graph.add((shape, SH["not"], negated))
        elif isinstance(expression, OneOf):
            self.graph.add((shape, SH["in"], self._list([self.term(i) for i in expression.instances])))
        else:
            raise ExpressionError(self.subject, None, f"{expression!r} has no SHACL counterpart: state it as a Turtle shape")

    def class_iri(self, cls: Any) -> URIRef:
        """The IRI of a class of the agent's TBox; a class of the app is refused."""
        if self.owns(cls):
            raise OwnClassError(self.subject, None, f"{cls.iri} {NOT_IN_TBOX}")
        return URIRef(cls.iri)

    def term(self, value: Any) -> Node:
        """An individual by its IRI, or a literal with its language when it has a language."""
        if isinstance(value, Thing):
            return URIRef(value.iri)
        language = getattr(value, "lang", None)
        if isinstance(value, str) and language:
            return Literal(str(value), lang=language)
        return Literal(value)

    def _restriction(self, shape: Node, r: Restriction) -> None:
        values = BNode()
        self.graph.add((shape, SH.property, values))
        self.graph.add((values, SH.path, self._path(r.property)))
        kind = r.type
        if kind == VALUE:
            self.graph.add((values, SH.hasValue, self.term(r.value)))
        elif kind == ONLY:
            self._each(values, r.value)
        elif kind == SOME:
            self._counted(values, r.value, 1, None)
        elif kind == MIN:
            self._counted(values, r.value, r.cardinality, None)
        elif kind == MAX:
            self._counted(values, r.value, None, r.cardinality)
        elif kind == EXACTLY:
            self._counted(values, r.value, r.cardinality, r.cardinality)
        else:
            raise ExpressionError(self.subject, None, f"{r!r} has no SHACL Core counterpart: state it as a Turtle shape")

    def _path(self, prop: Any) -> Node:
        if isinstance(prop, Inverse):
            inverse = BNode()
            self.graph.add((inverse, SH.inversePath, URIRef(prop.property.iri)))
            return inverse
        return URIRef(prop.iri)

    def _each(self, values: Node, filler: Any) -> None:
        """States that each value is an instance of `filler`."""
        if filler is None or filler is Thing:
            return
        datatype = datatype_of(filler)
        if datatype is not None:
            self.graph.add((values, SH.datatype, datatype.xsd))
        elif isinstance(filler, ThingClass):
            self.graph.add((values, SH["class"], self.class_iri(filler)))
        else:
            nested = BNode()
            self.constrain(nested, filler)
            self.graph.add((values, SH.node, nested))

    def _counted(self, values: Node, filler: Any, least: int | None, most: int | None) -> None:
        """States that between `least` and `most` values are instances of `filler`, any value when there is no filler."""
        if filler is None or filler is Thing:
            if least is not None:
                self.graph.add((values, SH.minCount, Literal(least)))
            if most is not None:
                self.graph.add((values, SH.maxCount, Literal(most)))
            return
        self.graph.add((values, SH.qualifiedValueShape, self._filler(filler)))
        if least is not None:
            self.graph.add((values, SH.qualifiedMinCount, Literal(least)))
        if most is not None:
            self.graph.add((values, SH.qualifiedMaxCount, Literal(most)))

    def _filler(self, filler: Any) -> Node:
        """A shape each value counted meets: of a datatype, or an instance of a class expression."""
        shape = BNode()
        datatype = datatype_of(filler)
        if datatype is not None:
            self.graph.add((shape, SH.datatype, datatype.xsd))
        else:
            self.constrain(shape, filler)
        return shape

    def _shapes(self, expressions: Sequence[Any]) -> Node:
        """A list of shapes, each of an expression."""
        shapes: list[Node] = []
        for e in expressions:
            shape = BNode()
            self.constrain(shape, e)
            shapes.append(shape)
        return self._list(shapes)

    def _list(self, items: list[Node]) -> Node:
        if not items:
            return RDF.nil
        head = BNode()
        Collection(self.graph, head, items)
        return head
