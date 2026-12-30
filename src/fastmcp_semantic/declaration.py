"""A tool function read as the semantic registry states a tool: its target and precondition from the types of its parameters, its input
fields, the parameters the add-on fills (the witness and the session's facts), and its output, a model or a declared fact."""

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, get_args, get_origin, get_type_hints

from owlready2 import ThingClass
from pydantic import BaseModel
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from .conditions import Condition, Fact
from .errors import DeclarationError, OwnClassError
from .expressions import NOT_IN_TBOX
from .facts import DeclaresMark, Facts, HoldsMark
from .fields import FieldSpec, read_field
from .refs import Ref, SemanticModel, TargetMark, tbox_class
from .schema import TARGET


@dataclass(frozen=True)
class TargetParam:
    """The parameter a tool is called on: its name, the TBox class of its object, the type its value is read as, and its condition."""

    name: str
    cls: Any
    value: type[BaseModel]
    condition: Condition | None


@dataclass(frozen=True)
class InputParam:
    """An input field of a tool: its parameter, its annotation and default for validation, and its field."""

    name: str
    annotation: Any
    default: Any
    spec: FieldSpec


@dataclass(frozen=True)
class Declaration:
    """A tool as the semantic registry states it, with the function that runs it."""

    name: str
    description: str
    function: Callable[..., Any]
    target: TargetParam | None
    witness: tuple[str, Condition] | None
    facts: str | None
    inputs: tuple[InputParam, ...]
    output: type[BaseModel] | Fact
    read_only: bool
    destructive: bool
    check: bool

    @property
    def subject(self) -> str:
        return f"tool {self.name}"

    @property
    def precondition(self) -> Condition | None:
        if self.target is not None and self.target.condition is not None:
            return self.target.condition
        return self.witness[1] if self.witness is not None else None


def declare(
    function: Callable[..., Any],
    name: str,
    description: str | None,
    read_only: bool,
    destructive: bool,
    check: bool,
    owns: Callable[[Any], bool],
) -> Declaration:
    """The declaration of `function` as the tool `name`; `owns` tells the classes of the app, which the client has no types of."""
    subject = f"tool {name}"
    if read_only and destructive:
        raise DeclarationError(subject, None, "a read-only tool changes nothing, so it destroys nothing")
    hints = get_type_hints(function, include_extras=True)
    target: TargetParam | None = None
    witness: tuple[str, Condition] | None = None
    facts: str | None = None
    inputs: list[InputParam] = []
    for param in inspect.signature(function).parameters.values():
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            raise DeclarationError(subject, param.name, "a tool takes named parameters alone")
        if param.name not in hints:
            raise DeclarationError(subject, param.name, "a parameter needs a type")
        hint = hints[param.name]
        marks = list(get_args(hint)[1:]) if get_origin(hint) is Annotated else []
        target_mark = next((m for m in marks if isinstance(m, TargetMark)), None)
        holds_mark = next((m for m in marks if isinstance(m, HoldsMark)), None)
        if target_mark is not None:
            if target is not None:
                raise DeclarationError(subject, param.name, "a tool is called on a single target")
            target = _target(subject, param.name, target_mark, owns)
        elif holds_mark is not None:
            if witness is not None:
                raise DeclarationError(subject, param.name, "a tool has a single precondition")
            witness = (param.name, holds_mark.condition)
        elif hint is Facts:
            facts = param.name
        else:
            default = PydanticUndefined if param.default is inspect.Parameter.empty else param.default
            spec = read_field(subject, param.name, FieldInfo.from_annotated_attribute(hint, default))
            inputs.append(InputParam(param.name, hint, default, spec))
    if target is not None and target.condition is not None and witness is not None:
        raise DeclarationError(subject, witness[0], "a tool has a single precondition, and this tool's target has a condition")
    if target is not None and any(i.spec.name == TARGET for i in inputs):
        raise DeclarationError(subject, TARGET, "the target goes by this name, so no input field may")
    output = _output(subject, hints.get("return"), facts)
    text = description if description is not None else inspect.cleandoc(function.__doc__ or "")
    return Declaration(name, text, function, target, witness, facts, tuple(inputs), output, read_only, destructive, check)


def _target(subject: str, name: str, mark: TargetMark, owns: Callable[[Any], bool]) -> TargetParam:
    cls = tbox_class(mark.cls)
    if not isinstance(cls, ThingClass) or owns(cls):
        shown = getattr(mark.cls, "iri", getattr(mark.cls, "__name__", repr(mark.cls)))
        raise OwnClassError(subject, name, f"the target {shown} {NOT_IN_TBOX}")
    value = mark.cls if isinstance(mark.cls, type) and issubclass(mark.cls, SemanticModel) else Ref
    return TargetParam(name, cls, value, mark.condition)


def _output(subject: str, hint: Any, facts: str | None) -> type[BaseModel] | Fact:
    if isinstance(hint, type) and issubclass(hint, SemanticModel):
        raise DeclarationError(subject, "return", "a tool gives a model of fields or declares a fact, and a bound model is an id")
    if isinstance(hint, type) and issubclass(hint, BaseModel):
        return hint
    marks = list(get_args(hint)[1:]) if get_origin(hint) is Annotated else []
    declares = next((m for m in marks if isinstance(m, DeclaresMark)), None)
    if declares is None:
        raise DeclarationError(subject, "return", "a tool returns a Pydantic model or Declares[fact]")
    if facts is None:
        raise DeclarationError(subject, "return", f"it declares {declares.fact.name}, so it takes Facts to record it")
    return declares.fact
