"""The app's own types as OWL, through Owlready2: each model and each tool input a class in the tool set's namespace, each field a
property its class restricts to the field's values and counts."""

import types
from collections.abc import Callable
from typing import Any

from owlready2 import DataProperty, DataPropertyClass, ObjectProperty, ObjectPropertyClass, OneOf, Ontology, Thing, ThingClass, World

from .errors import OntologyError
from .fields import Choice, FieldSpec, KindOf, ObjectOf, Record, Scalar


class AppOntology:
    """The OWL classes and properties of a tool set's own types, in its namespace, in the world of the ontologies it names."""

    def __init__(self, world: World, namespace: str) -> None:
        self.onto: Ontology = world.get_ontology(namespace)
        self._classes: dict[str, ThingClass] = {}

    def owns(self, cls: Any) -> bool:
        """Whether `cls` is a class of the app's own types."""
        return any(cls is mine for mine in self._classes.values())

    def get(self, name: str) -> ThingClass | None:
        """The class of the app's own type `name`, if it was made."""
        return self._classes.get(name)

    def add(
        self, subject: str, name: str, description: str | None, fields: list[FieldSpec], record: Callable[[Any], ThingClass]
    ) -> ThingClass:
        """The class `name`, described by `description`, restricting a property per field; `record` gives the class of a nested model."""
        if name in self._classes or self._entity(name) is not None:
            raise OntologyError(subject, None, f"{self.onto.base_iri}{name} is taken by another type or property")
        with self.onto:
            cls: ThingClass = types.new_class(name, (Thing,))
        self._classes[name] = cls
        if description:
            cls.comment = [description]
        for spec in fields:
            self._restrict(subject, cls, spec, record)
        return cls

    def _restrict(self, subject: str, cls: ThingClass, spec: FieldSpec, record: Callable[[Any], ThingClass]) -> None:
        value = spec.value
        data = isinstance(value, Scalar | Choice)
        prop = self._property(subject, spec.name, data)
        match value:
            case Scalar(datatype):
                cls.is_a.append(prop.only(datatype.python))
            case Choice(values):
                cls.is_a.append(prop.only(OneOf(list(values))))
            case ObjectOf(external):
                cls.is_a.append(prop.only(external))
            case Record(model):
                cls.is_a.append(prop.only(record(model)))
            case KindOf():
                # a kind's values are classes under a class, which OWL cannot restrict; its node shape states it
                pass
        if spec.min_count is not None and spec.min_count == spec.max_count:
            cls.is_a.append(prop.exactly(spec.min_count))
        else:
            if spec.min_count is not None:
                cls.is_a.append(prop.min(spec.min_count))
            if spec.max_count is not None:
                cls.is_a.append(prop.max(spec.max_count))

    def _property(self, subject: str, name: str, data: bool) -> Any:
        """The property `name`: a data property for datatype values, else an object property."""
        found = self._entity(name)
        wanted = DataPropertyClass if data else ObjectPropertyClass
        if found is None:
            with self.onto:
                made: Any = types.new_class(name, (DataProperty if data else ObjectProperty,))
            return made
        if not isinstance(found, wanted) or name in self._classes:
            kind = "data" if data else "object"
            raise OntologyError(subject, name, f"{self.onto.base_iri}{name} is taken by an entity that is no {kind} property")
        return found

    def _entity(self, name: str) -> Any:
        """The entity of IRI `<namespace><name>` in the world, if any; by IRI, since attributes of the ontology shadow its names."""
        return self.onto.world[self.onto.base_iri + name]
