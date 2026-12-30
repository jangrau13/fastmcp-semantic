"""Fields of the app's models and of tool inputs, read from their Pydantic declarations: the name they go by, what their values are,
their counts, their description and their facets."""

import types
from dataclasses import dataclass
from enum import Enum
from typing import Annotated, Any, Literal, Union, get_args, get_origin

import annotated_types as at
from owlready2 import ThingClass
from pydantic import BaseModel
from pydantic.fields import FieldInfo
from rdflib import URIRef
from rdflib.namespace import SH

from .datatypes import Datatype, datatype_of
from .errors import DeclarationError, FieldTypeError
from .refs import KindMark, ObjectMark, Ref, SemanticModel, tbox_class


@dataclass(frozen=True)
class Scalar:
    """Values of a datatype."""

    datatype: Datatype


@dataclass(frozen=True)
class Choice:
    """A value among `values`."""

    values: tuple[Any, ...]


@dataclass(frozen=True)
class ObjectOf:
    """Objects of the Owlready2 class `cls`."""

    cls: Any


@dataclass(frozen=True)
class KindOf:
    """Classes under the Owlready2 class `cls`."""

    cls: Any


@dataclass(frozen=True)
class Record:
    """Values of another model of the app."""

    model: type[BaseModel]


Value = Scalar | Choice | ObjectOf | KindOf | Record


@dataclass(frozen=True)
class FieldSpec:
    """A field: the name it goes by in JSON and in its shape, what its values are, whether it holds a list, its counts, its description
    and its facets as SHACL predicates with their values."""

    name: str
    value: Value
    many: bool
    min_count: int | None
    max_count: int | None
    description: str | None
    facets: tuple[tuple[URIRef, Any], ...]


def model_fields(model: type[BaseModel]) -> list[FieldSpec]:
    """The fields of `model`."""
    return [read_field(f"model {model.__name__}", name, info) for name, info in model.model_fields.items()]


def read_field(subject: str, name: str, info: FieldInfo) -> FieldSpec:
    """The field `name` of `subject`, as Pydantic declares it in `info`. A field that holds a list must hold at least a single value
    or have a default, and a field that may be null must have a default, so that a field the shape lets be absent may be absent."""
    key = info.serialization_alias or info.alias or name
    annotation, nullable = _optional(subject, key, info.annotation)
    many = get_origin(annotation) in (list, set, frozenset)
    if many:
        items = get_args(annotation)
        if len(items) != 1:
            raise FieldTypeError(subject, key, "a list needs the type of its items")
        annotation = items[0]
    inner, inner_meta = _annotated(annotation)
    if many and _optional(subject, key, inner)[1]:
        raise FieldTypeError(subject, key, "a list holds no null items")
    outer = list(info.metadata)
    value_meta = inner_meta + ([] if many else outer)
    value = _value(subject, key, inner, value_meta)
    facets = _facets(subject, key, value_meta)
    description = info.description or _described(inner_meta)
    if many:
        min_count, max_count = _counts(outer)
        if info.is_required() and not min_count:
            raise DeclarationError(subject, key, "a list without a value is absent: give it a default, as Field(default_factory=list)")
        return FieldSpec(key, value, True, min_count, max_count, description, facets)
    if nullable and info.is_required():
        raise DeclarationError(subject, key, "a value that may be null is absent: give it a default")
    return FieldSpec(key, value, False, 1 if info.is_required() else None, 1, description, facets)


def _optional(subject: str, key: str, annotation: Any) -> tuple[Any, bool]:
    """The type of `annotation` without None, and whether it admits None."""
    if get_origin(annotation) in (Union, types.UnionType):
        args = get_args(annotation)
        rest = [a for a in args if a is not type(None)]
        if len(rest) == 1 and len(rest) < len(args):
            return rest[0], True
        raise FieldTypeError(subject, key, "a union of several types has no single shape")
    return annotation, False


def _annotated(annotation: Any) -> tuple[Any, list[Any]]:
    """The type `annotation` annotates and its metadata, the constraints of a `Field` among it spread out."""
    if get_origin(annotation) is not Annotated:
        return annotation, []
    base, *meta = get_args(annotation)
    spread: list[Any] = []
    for m in meta:
        spread.append(m)
        if isinstance(m, FieldInfo):
            spread.extend(m.metadata)
    return base, spread


def _described(meta: list[Any]) -> str | None:
    return next((m.description for m in meta if isinstance(m, FieldInfo) and m.description), None)


def _value(subject: str, key: str, inner: Any, meta: list[Any]) -> Value:
    marks = [m for m in meta if isinstance(m, ObjectMark | KindMark)]
    if marks:
        mark = marks[0]
        cls = tbox_class(mark.cls)
        if not isinstance(cls, ThingClass):
            raise FieldTypeError(subject, key, f"{_shown(cls)} is no Owlready2 class; a model of the app is a field's type itself")
        return ObjectOf(cls) if isinstance(mark, ObjectMark) else KindOf(cls)
    if get_origin(inner) is Literal:
        return _choice(subject, key, get_args(inner))
    if isinstance(inner, type) and issubclass(inner, Enum):
        return _choice(subject, key, tuple(member.value for member in inner))
    if isinstance(inner, type) and issubclass(inner, SemanticModel):
        return ObjectOf(inner.tbox)
    if isinstance(inner, type) and issubclass(inner, BaseModel):
        if inner is Ref:
            raise FieldTypeError(subject, key, "a reference is an Object[C] or a Kind[C]")
        return Record(inner)
    datatype = datatype_of(inner)
    if datatype is None:
        raise FieldTypeError(subject, key, f"{_shown(inner)} has no XSD datatype and is no model of the app")
    return Scalar(datatype)


def _choice(subject: str, key: str, values: tuple[Any, ...]) -> Choice:
    kinds = {type(v) for v in values}
    if len(kinds) != 1 or datatype_of(kinds.pop()) is None:
        raise FieldTypeError(subject, key, "the allowed values must share a single datatype")
    return Choice(values)


def _facets(subject: str, key: str, meta: list[Any]) -> tuple[tuple[URIRef, Any], ...]:
    """The SHACL facets of a value's constraints."""
    found: list[tuple[URIRef, Any]] = []
    for m in meta:
        pattern = getattr(m, "pattern", None)
        if isinstance(pattern, str):
            found.append((SH.pattern, pattern))
        elif isinstance(m, at.Ge):
            found.append((SH.minInclusive, m.ge))
        elif isinstance(m, at.Gt):
            found.append((SH.minExclusive, m.gt))
        elif isinstance(m, at.Le):
            found.append((SH.maxInclusive, m.le))
        elif isinstance(m, at.Lt):
            found.append((SH.maxExclusive, m.lt))
        elif isinstance(m, at.MinLen):
            found.append((SH.minLength, m.min_length))
        elif isinstance(m, at.MaxLen) and m.max_length is not None:
            found.append((SH.maxLength, m.max_length))
        elif isinstance(m, at.MultipleOf | at.Predicate):
            raise FieldTypeError(subject, key, f"the constraint {m!r} has no SHACL counterpart")
    return tuple(found)


def _counts(meta: list[Any]) -> tuple[int | None, int | None]:
    """The least and most values of a list, from its length constraints."""
    least = next((m.min_length for m in meta if isinstance(m, at.MinLen)), None)
    most = next((m.max_length for m in meta if isinstance(m, at.MaxLen)), None)
    return (least or None), most


def _shown(t: Any) -> str:
    return str(getattr(t, "__name__", repr(t)))
