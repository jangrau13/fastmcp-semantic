"""The Python types of field values with an XSD datatype, as SHACL states them and as MCP's input schema types them."""

from dataclasses import dataclass
from datetime import date, datetime, time

from rdflib import URIRef
from rdflib.namespace import XSD


@dataclass(frozen=True)
class Datatype:
    """A Python type's XSD datatype and JSON Schema type."""

    python: type
    xsd: URIRef
    json: str


DATATYPES: tuple[Datatype, ...] = (
    Datatype(bool, XSD.boolean, "boolean"),
    Datatype(int, XSD.integer, "integer"),
    Datatype(float, XSD.double, "number"),
    Datatype(str, XSD.string, "string"),
    Datatype(date, XSD.date, "string"),
    Datatype(datetime, XSD.dateTime, "string"),
    Datatype(time, XSD.time, "string"),
)


def datatype_of(python: object) -> Datatype | None:
    """The datatype of exactly the type `python`, so a subclass such as `bool` of `int` keeps its own."""
    return next((d for d in DATATYPES if d.python is python), None)
