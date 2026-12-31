"""Entity sources: the app's objects as RDF instance data. Each object is an instance of its TBox class, labelled with its label,
and each field of its model is stated with the property IRI the add-on publishes for the field, or with the TBox property the
source maps the field to."""

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar, assert_never

from owlready2 import DataPropertyClass, ObjectPropertyClass
from pydantic import BaseModel
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS, XSD
from rdflib.term import Node

from .errors import DeclarationError
from .fields import Choice, FieldSpec, KindOf, ObjectOf, Record, Scalar, Value, model_fields
from .refs import SemanticModel

M = TypeVar("M", bound=BaseModel)


@dataclass(frozen=True)
class Entities(Generic[M]):
    """The objects `fetch` gives, each a value of `model`.

    A model bound to a TBox class (`class TicketRef(SemanticModel, of=onto.Ticket)`) is the object itself. Any other model is
    about the object in its field `subject`, a required field holding a single object, and states its other fields of that
    object; `properties` maps a field to the TBox property (an Owlready2 data or object property) it is stated with.
    """

    model: type[M]
    fetch: Callable[[], Iterable[M]]
    subject: str | None = None
    properties: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Stated:
    """A field of an entity model, stated with `predicate`."""

    spec: FieldSpec
    predicate: URIRef


@dataclass(frozen=True)
class EntityMap:
    """How the objects of `source` become statements: their class, the field naming them (none for a bound model) and the
    fields stated of them, nested models stated with the property IRIs of `namespace`."""

    source: Entities[Any]
    cls: URIRef
    subject: str | None
    stated: tuple[Stated, ...]
    namespace: Namespace

    def add_to(self, graph: Graph) -> None:
        """Adds the statements of every object the source gives now to `graph`."""
        for entity in self.source.fetch():
            data = entity.model_dump(mode="json", by_alias=True, exclude_none=True)
            ref = data if self.subject is None else data[self.subject]
            node = URIRef(ref["id"])
            graph.add((node, RDF.type, self.cls))
            if "label" in ref:
                graph.add((node, RDFS.label, Literal(ref["label"])))
            for field_ in self.stated:
                for raw in _values(data.get(field_.spec.name)):
                    graph.add((node, field_.predicate, self._term(graph, field_.spec.value, raw)))

    def _term(self, graph: Graph, value: Value, raw: Any) -> Node:
        """The RDF term of the JSON value `raw` of a field whose values are `value`, a nested model's statements added to `graph`."""
        match value:
            case Scalar(datatype):
                return _literal(raw, datatype.xsd)
            case Choice():
                return Literal(raw)
            case ObjectOf() | KindOf():
                return URIRef(raw["id"])
            case Record(model):
                return self._record(graph, model, raw)
            case _:
                assert_never(value)

    def _record(self, graph: Graph, model: type[BaseModel], raw: dict[str, Any]) -> BNode:
        """A blank node of the model's class in the namespace, with the statements of its fields."""
        node = BNode()
        graph.add((node, RDF.type, self.namespace[model.__name__]))
        for spec in model_fields(model):
            for item in _values(raw.get(spec.name)):
                graph.add((node, self.namespace[spec.name], self._term(graph, spec.value, item)))
        return node


def entity_map(source: Entities[Any], namespace: str, ontologize: Callable[[type[BaseModel]], Any]) -> EntityMap:
    """The map of `source` in the tool set's `namespace`, its model first ontologized by `ontologize` as the registry does."""
    ns = Namespace(namespace)
    model = source.model
    subject = f"entity source {model.__name__}"
    if issubclass(model, SemanticModel):
        if source.subject is not None or source.properties:
            raise DeclarationError(subject, None, "a bound model is the object itself, so it names no subject and maps no field")
        return EntityMap(source, URIRef(model.tbox.iri), None, (), ns)
    ontologize(model)
    specs = {spec.name: spec for spec in model_fields(model)}
    held, cls = _subject(subject, source.subject, specs)
    unknown = sorted(set(source.properties) - set(specs))
    if unknown:
        raise DeclarationError(subject, ", ".join(unknown), "the model has no field of this name to map")
    if held in source.properties:
        raise DeclarationError(subject, held, "the subject is the object itself and maps to no property")
    stated = tuple(_stated(subject, spec, source.properties.get(name), ns) for name, spec in specs.items() if name != held)
    return EntityMap(source, cls, held, stated, ns)


def _subject(subject: str, name: str | None, specs: dict[str, FieldSpec]) -> tuple[str, URIRef]:
    """The field `name` the entities are about, which must hold a single object and be required, and the class of its objects."""
    if name is None:
        raise DeclarationError(subject, None, "name the field holding the object each entity is about, as subject=")
    spec = specs.get(name)
    if spec is None or not isinstance(spec.value, ObjectOf) or spec.many or spec.min_count != 1:
        raise DeclarationError(subject, name, "the subject is a required field holding a single object, such as a bound model")
    return name, URIRef(spec.value.cls.iri)


def _stated(subject: str, spec: FieldSpec, mapped: Any, ns: Namespace) -> Stated:
    """The field `spec` stated with the TBox property `mapped`, or with its own property in `ns` when it maps to none."""
    if mapped is None:
        return Stated(spec, ns[spec.name])
    data = isinstance(spec.value, Scalar | Choice)
    if not isinstance(mapped, DataPropertyClass if data else ObjectPropertyClass):
        kind = "data" if data else "object"
        raise DeclarationError(subject, spec.name, f"the field's values are {kind} values, so it maps to an Owlready2 {kind} property")
    return Stated(spec, URIRef(mapped.iri))


def _values(raw: Any) -> Iterator[Any]:
    """The values of a field's JSON value: none when absent, each item of a list, else the value itself."""
    if raw is None:
        return
    if isinstance(raw, list):
        yield from raw
        return
    yield raw


def _literal(raw: Any, datatype: URIRef) -> Literal:
    """The literal of `raw` typed `datatype`; a string stays a plain literal, which is what a query's string literal matches."""
    return Literal(raw) if datatype == XSD.string else Literal(raw, datatype=datatype)
