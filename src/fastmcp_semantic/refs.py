"""Objects and classes of the session as tool values: `Object[C]` for an object of the class `C`, `Kind[C]` for a class under `C`, and
`Target[C]` or `Where[C, condition]` for the object a tool is called on."""

from dataclasses import dataclass
from typing import Annotated, Any, ClassVar

from owlready2 import ThingClass
from pydantic import BaseModel, ConfigDict

from .conditions import Condition
from .errors import DeclarationError


class Ref(BaseModel):
    """An object or a class by its IRI, as a client writes it, with the label an object goes by."""

    model_config = ConfigDict(frozen=True)

    id: str
    label: str | None = None


class SemanticModel(BaseModel):
    """A model of the app bound to a class of the agent's TBox: `class Ticket(SemanticModel, of=onto.Ticket)` is that class. Its values
    cross as their ids, with the label an object goes by; its other data lives in the session's sources, so it declares no other field.
    It may be a target (`Target[Ticket]`, `Where[Ticket, condition]`) and a precondition's focus (`every=Ticket`)."""

    model_config = ConfigDict(frozen=True)

    tbox: ClassVar[Any] = None
    """The TBox class the model is bound to."""

    id: str
    label: str | None = None

    def __init_subclass__(cls, of: Any = None, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if not isinstance(of, ThingClass):
            raise DeclarationError(f"model {cls.__name__}", None, "bind it to a class of the agent's TBox, as of=onto.Ticket")
        cls.tbox = of

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        super().__pydantic_init_subclass__(**kwargs)
        extra = sorted(set(cls.model_fields) - {"id", "label"})
        if extra:
            reason = "a model bound to a TBox class crosses as its id, and its data lives in the session's sources"
            raise DeclarationError(f"model {cls.__name__}", ", ".join(extra), reason)


def tbox_class(cls: Any) -> Any:
    """The class `cls` stands for: the TBox class of a bound model, else `cls` itself."""
    if isinstance(cls, type) and issubclass(cls, SemanticModel):
        return cls.tbox
    return cls


@dataclass(frozen=True)
class ObjectMark:
    """A field whose values are objects of `cls`."""

    cls: Any


@dataclass(frozen=True)
class KindMark:
    """A field whose values are classes under `cls`."""

    cls: Any


@dataclass(frozen=True)
class TargetMark:
    """The parameter a tool is called on: an object of `cls`, meeting `condition` when there is a condition."""

    cls: Any
    condition: Condition | None


class Object:
    """`Object[C]`: an object of the external class `C`, by its id."""

    def __class_getitem__(cls, item: Any) -> Any:
        return Annotated[Ref, ObjectMark(item)]


class Kind:
    """`Kind[C]`: a class under the external class `C`, by its IRI."""

    def __class_getitem__(cls, item: Any) -> Any:
        return Annotated[Ref, KindMark(item)]


class Target:
    """`Target[C]`: the object of the external class `C` the tool is called on."""

    def __class_getitem__(cls, item: Any) -> Any:
        return Annotated[Ref, TargetMark(item, None)]


class Where:
    """`Where[C, condition]`: the object of the external class `C` the tool is called on, which meets `condition`."""

    def __class_getitem__(cls, items: tuple[Any, Condition]) -> Any:
        target, condition = items
        return Annotated[Ref, TargetMark(target, condition)]
