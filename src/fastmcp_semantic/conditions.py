"""What tools state beyond their fields: preconditions, as class expressions or Turtle shapes, and the facts tools declare."""

from dataclasses import dataclass
from typing import Any

from .errors import DeclarationError


@dataclass(frozen=True, eq=False)
class Condition:
    """A precondition, named in the tool set's namespace.

    As the refinement of a target (`Where[C, condition]`) it is a shape the target object meets; as a witness parameter
    (`Holds[condition]`) it is a shape the session's data meets, every instance of `every` checked. The shape is an Owlready2 class
    expression, or a shape in Turtle stated under the id `<prefix>:<name>`, for what OWL cannot say (SHACL-SPARQL, path sequences).
    """

    name: str
    expression: Any = None
    turtle: str | None = None
    description: str | None = None
    every: Any = None

    def __post_init__(self) -> None:
        subject = f"condition {self.name}"
        if (self.expression is None) == (self.turtle is None):
            raise DeclarationError(subject, None, "give a class expression or a Turtle shape, and not both")
        if self.turtle is not None and self.every is not None:
            raise DeclarationError(subject, None, "a Turtle shape states its own targets: drop every=")


@dataclass(frozen=True, eq=False)
class Fact:
    """A fact a tool declares as its output, named in the tool set's namespace, which the check tool tells holds per session."""

    name: str
    description: str | None = None
