"""MCP's `inputSchema` of a tool, from the fields of its input shape: the target as an object, objects and kinds as objects with an id,
nested models as objects, fields holding a list as arrays, and the fields the shape needs as required."""

from typing import Any

from pydantic import BaseModel

from .fields import Choice, FieldSpec, KindOf, ObjectOf, Record, Scalar, model_fields

TARGET = "target"
"""The argument a client sends the target object under, as `{"id": iri}`."""


def input_schema(fields: list[FieldSpec], targeted: bool) -> dict[str, Any]:
    """The JSON Schema of a tool's arguments."""
    properties: dict[str, Any] = {}
    required: list[str] = []
    if targeted:
        properties[TARGET] = {"type": "object"}
        required.append(TARGET)
    return _object(fields, properties, required, set())


def _object(fields: list[FieldSpec], properties: dict[str, Any], required: list[str], seen: set[type[BaseModel]]) -> dict[str, Any]:
    for spec in fields:
        properties[spec.name] = _field(spec, seen)
        if (spec.min_count or 0) >= 1:
            required.append(spec.name)
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


def _field(spec: FieldSpec, seen: set[type[BaseModel]]) -> dict[str, Any]:
    single = _value(spec, seen)
    return {"type": "array", "items": single} if spec.many else single


def _value(spec: FieldSpec, seen: set[type[BaseModel]]) -> dict[str, Any]:
    match spec.value:
        case Scalar(datatype):
            return {"type": datatype.json}
        case Choice(values):
            return {"enum": list(values)}
        case ObjectOf() | KindOf():
            return {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}
        case Record(model):
            if model in seen:
                return {"type": "object"}
            return _object(model_fields(model), {}, [], seen | {model})
