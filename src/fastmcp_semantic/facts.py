"""Facts kept per session key: recorded by tool code where they become true, or computed on demand by a hook; and the witness parameters
and witness outputs of tools."""

import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from .conditions import Condition, Fact

Hook = Callable[[str], bool]
"""Whether a fact holds under a session key, computed when asked."""


class FactStore:
    """The facts of a tool set: those recorded under each session key, and hooks computing facts on demand. Safe across threads."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._recorded: dict[str, set[str]] = {}
        self._hooks: dict[str, Hook] = {}

    def record(self, key: str, fact: str) -> None:
        """Keeps the fact of IRI `fact` as holding under `key`."""
        with self._lock:
            self._recorded.setdefault(key, set()).add(fact)

    def hook(self, fact: str, computes: Hook) -> None:
        """Asks `computes` whether the fact of IRI `fact` holds under a key it was not recorded under."""
        with self._lock:
            self._hooks[fact] = computes

    def holds(self, key: str, fact: str) -> bool:
        """Whether the fact of IRI `fact` holds under `key`: recorded there, or so computed by its hook."""
        with self._lock:
            recorded = fact in self._recorded.get(key, set())
            computes = self._hooks.get(fact)
        return recorded or (computes is not None and computes(key))


@dataclass(frozen=True)
class Declared:
    """The receipt of a recorded fact, which a tool declaring the fact returns."""

    fact: Fact


@dataclass(frozen=True)
class DeclaresMark:
    """A tool output that is the fact `fact`, declared by the tool."""

    fact: Fact


class Declares:
    """`Declares[fact]`: the return type of a tool whose output is the witness of `fact`, which its code records."""

    def __class_getitem__(cls, fact: Fact) -> Any:
        return Annotated[Declared, DeclaresMark(fact)]


class Facts:
    """The facts of a single session, given to a tool that takes a parameter of this type."""

    def __init__(self, store: FactStore, key: str, namespace: str) -> None:
        self._store = store
        self._namespace = namespace
        self.key = key

    def iri(self, fact: Fact) -> str:
        """The IRI of `fact` in the tool set's namespace."""
        return self._namespace + fact.name

    def record(self, fact: Fact) -> Declared:
        """Keeps `fact` as holding for this session."""
        self._store.record(self.key, self.iri(fact))
        return Declared(fact)

    def holds(self, fact: Fact) -> bool:
        """Whether `fact` holds for this session."""
        return self._store.holds(self.key, self.iri(fact))

    def holds_iri(self, fact: str) -> bool:
        """Whether the fact of IRI `fact` holds for this session."""
        return self._store.holds(self.key, fact)


@dataclass(frozen=True)
class HoldsMark:
    """A witness parameter of the environment precondition `condition`."""

    condition: Condition


@dataclass(frozen=True)
class Holds:
    """The witness that the environment precondition `condition` held when the client made the call. `Holds[condition]` as a parameter's
    type makes `condition` the tool's precondition; the parameter is no input of the tool."""

    condition: Condition

    def __class_getitem__(cls, condition: Condition) -> Any:
        return Annotated[Holds, HoldsMark(condition)]
