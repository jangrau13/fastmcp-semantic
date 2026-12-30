"""The statements of a tool set's semantic registry: per tool its target, precondition, input and output, each named shape and fact stated
by the first tool that names it and named by its id alone after, as a client reads them merged across the tool set."""

import inspect
from collections.abc import Mapping
from typing import Any

from owlready2 import ThingClass
from pydantic import BaseModel
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection
from rdflib.namespace import RDF, RDFS, SH

from .conditions import Condition, Fact
from .declaration import Declaration
from .errors import DeclarationError, OwnClassError
from .expressions import NOT_IN_TBOX, ShapeWriter
from .fields import Choice, FieldSpec, KindOf, ObjectOf, Record, Scalar, model_fields
from .ontology import AppOntology
from .refs import tbox_class
from .terms import SM
from .turtle import shape_statements

TARGETS = (SH.targetClass, SH.targetNode, SH.targetSubjectsOf, SH.targetObjectsOf, SH.target)


def type_name(tool: str) -> str:
    """A type name from a tool's name: its words capitalized and joined."""
    return "".join(word[:1].upper() + word[1:] for word in tool.replace("-", "_").split("_") if word)


class RegistryWriter:
    """Writes each tool's statements, keeping which named shapes and facts the tool set stated already."""

    def __init__(self, namespace: str, prefixes: Mapping[str, str], ontology: AppOntology) -> None:
        self.ns = Namespace(namespace)
        self.prefixes = prefixes
        self.ontology = ontology
        self.stated: set[URIRef] = set()
        self.conditions: dict[URIRef, tuple[Condition, URIRef]] = {}
        self.models: dict[str, type[BaseModel]] = {}

    def tool(self, declaration: Declaration) -> Graph:
        """The statements of `declaration`, ontologizing its input and its output model."""
        graph = Graph()
        node = self.ns[declaration.name]
        precondition = declaration.precondition
        if precondition is not None:
            on = SM.Target if declaration.target is not None and declaration.target.condition is precondition else SM.Environment
            graph.add((node, SM.precondition, self._condition(graph, precondition, on)))
        if declaration.target is not None:
            graph.add((node, SM.target, URIRef(declaration.target.cls.iri)))
        input_name = f"{type_name(declaration.name)}Input"
        inputs = [i.spec for i in declaration.inputs]
        self.ontology.add(declaration.subject, input_name, None, inputs, self.class_of)
        self._shape(graph, self.ns[input_name], None, inputs)
        graph.add((node, SM.input, self.ns[input_name]))
        output = declaration.output
        if isinstance(output, Fact):
            output_iri = self.ns[f"{type_name(declaration.name)}Output"]
            graph.add((output_iri, RDF.type, SH.NodeShape))
            graph.add((output_iri, SM.declares, self._fact(graph, output)))
        else:
            output_iri = self.model(graph, output)
        graph.add((node, SM.output, output_iri))
        if declaration.check:
            graph.add((node, SM.role, SM.Check))
        return graph

    def class_of(self, model: type[BaseModel]) -> Any:
        """The OWL class of `model`: the TBox class of a bound model, else the class of the app's own type, made when first asked."""
        bound = tbox_class(model)
        if bound is not model:
            return bound
        self._ontologize(model)
        return self.ontology.get(model.__name__)

    def model(self, graph: Graph, model: type[BaseModel]) -> URIRef:
        """The node shape of `model`, stated into `graph` unless stated before, with its class ontologized."""
        self._ontologize(model)
        iri = self.ns[model.__name__]
        if iri not in self.stated:
            self._shape(graph, iri, _doc(model), model_fields(model))
        return iri

    def _ontologize(self, model: type[BaseModel]) -> None:
        """Makes the class of `model` unless it was made, refusing a second model of the same name."""
        name = model.__name__
        known = self.models.get(name)
        if known is model:
            return
        if known is not None:
            raise DeclarationError(f"model {name}", None, f"{self.ns[name]} is taken by another model of the same name")
        self.models[name] = model
        self.ontology.add(f"model {name}", name, _doc(model), model_fields(model), self.class_of)

    def _shape(self, graph: Graph, iri: URIRef, description: str | None, fields: list[FieldSpec]) -> None:
        self.stated.add(iri)
        graph.add((iri, RDF.type, SH.NodeShape))
        if description:
            graph.add((iri, SH.description, Literal(description)))
        for spec in fields:
            self._property(graph, iri, spec)

    def _property(self, graph: Graph, shape: URIRef, spec: FieldSpec) -> None:
        p = BNode()
        graph.add((shape, SH.property, p))
        graph.add((p, SH.path, self.ns[spec.name]))
        graph.add((p, SH.name, Literal(spec.name)))
        match spec.value:
            case Scalar(datatype):
                graph.add((p, SH.datatype, datatype.xsd))
            case Choice(values):
                head = BNode()
                Collection(graph, head, [Literal(v) for v in values])
                graph.add((p, SH["in"], head))
            case ObjectOf(cls):
                graph.add((p, SH["class"], URIRef(cls.iri)))
            case KindOf(cls):
                kind, value, path = BNode(), BNode(), BNode()
                graph.add((p, SH.nodeKind, SH.IRI))
                graph.add((p, SH.node, kind))
                graph.add((kind, RDF.type, SH.NodeShape))
                graph.add((kind, SH.property, value))
                graph.add((value, SH.path, path))
                graph.add((path, SH.zeroOrMorePath, RDFS.subClassOf))
                graph.add((value, SH.hasValue, URIRef(cls.iri)))
            case Record(model):
                graph.add((p, SH.node, self.model(graph, model)))
        if spec.min_count is not None:
            graph.add((p, SH.minCount, Literal(spec.min_count)))
        if spec.max_count is not None:
            graph.add((p, SH.maxCount, Literal(spec.max_count)))
        if spec.description:
            graph.add((p, SH.description, Literal(spec.description)))
        for predicate, value in spec.facets:
            graph.add((p, predicate, Literal(value)))

    def _condition(self, graph: Graph, condition: Condition, on: URIRef) -> URIRef:
        """The shape of `condition` on the target or the environment, stated unless stated before."""
        iri = self.ns[condition.name]
        subject = f"condition {condition.name}"
        known = self.conditions.get(iri)
        if known is not None:
            if known[0] is not condition:
                raise DeclarationError(subject, None, f"{iri} is taken by another condition of the same name")
            if known[1] != on:
                raise DeclarationError(subject, None, "a condition is on the target or on the environment, and not both")
            return iri
        statements = self._condition_statements(subject, condition, iri, on)
        self.conditions[iri] = (condition, on)
        self.stated.add(iri)
        for triple in statements:
            graph.add(triple)
        return iri

    def _condition_statements(self, subject: str, condition: Condition, iri: URIRef, on: URIRef) -> Graph:
        statements = Graph()
        if condition.turtle is not None:
            for triple in shape_statements(subject, condition.turtle, iri, self.prefixes):
                statements.add(triple)
            targets = [o for t in TARGETS for o in statements.objects(iri, t)]
            for cls in statements.objects(iri, SH.targetClass):
                if self.ontology.owns(self.ontology.onto.world[str(cls)]):
                    raise OwnClassError(subject, None, f"{cls} {NOT_IN_TBOX}")
        else:
            writer = ShapeWriter(statements, subject, self.ontology.owns)
            targets = []
            if condition.every is not None:
                targets = [writer.class_iri(_tbox(subject, condition.every))]
                statements.add((iri, SH.targetClass, targets[0]))
            writer.constrain(iri, condition.expression)
        if on == SM.Environment and not targets:
            raise DeclarationError(subject, None, "an environment precondition targets nothing and so always holds: give it every=")
        if on == SM.Target and targets:
            raise DeclarationError(subject, None, "a target precondition's focus is the target, so it states no targets")
        statements.add((iri, RDF.type, SH.NodeShape))
        statements.add((iri, SM.on, on))
        if condition.description:
            statements.add((iri, SH.description, Literal(condition.description)))
        return statements

    def _fact(self, graph: Graph, fact: Fact) -> URIRef:
        iri = self.ns[fact.name]
        if iri not in self.stated:
            self.stated.add(iri)
            if fact.description:
                graph.add((iri, SH.description, Literal(fact.description)))
        return iri


def _tbox(subject: str, cls: Any) -> Any:
    """The TBox class `cls` stands for; a model of the app bound to no class is refused."""
    found = tbox_class(cls)
    if not isinstance(found, ThingClass):
        shown = getattr(cls, "__name__", repr(cls))
        raise OwnClassError(subject, None, f"{shown} {NOT_IN_TBOX}")
    return found


def _doc(model: type[BaseModel]) -> str | None:
    """The docstring `model` states itself, ignoring any it inherits."""
    text = model.__dict__.get("__doc__")
    return inspect.cleandoc(text) if isinstance(text, str) and text.strip() else None
