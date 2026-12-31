"""Read-only SPARQL over an endpoint's dataset with rdflib: a query is refused when it updates, calls a service or names a dataset
of its own, and runs within a time limit and a cap on the rows or statements of its answer."""

import itertools
import time
from collections.abc import Generator, Iterator
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from rdflib import Dataset
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.evaluate import evalQuery
from rdflib.plugins.sparql.parser import parseUpdate
from rdflib.plugins.sparql.parserutils import CompValue
from rdflib.plugins.sparql.processor import SPARQLResult
from rdflib.plugins.sparql.sparql import Query
from rdflib.plugins.stores.memory import Memory

from .errors import QueryRefused

UPDATE_REFUSED = "the endpoint is read-only: SPARQL Update, LOAD among it, is refused"

GRAPH_FORMS = frozenset({"ConstructQuery", "DescribeQuery"})
"""The query forms whose answer is a graph; SELECT and ASK answer with results."""

_DEADLINE: ContextVar[float | None] = ContextVar("sparql_deadline", default=None)
"""When the query evaluated in the current context runs out of time, on the clock of `time.monotonic`."""


@dataclass(frozen=True)
class Limits:
    """How long a query may run, in seconds, and how many rows, or statements of a graph, its answer may hold."""

    timeout: float
    rows: int


class TimedMemory(Memory):
    """rdflib's in-memory store, whose every lookup fails the query evaluated in the current context once it runs out of time."""

    def triples(self, triple_pattern: Any, context: Any = None) -> Generator[Any, None, None]:
        _in_time()
        for found in super().triples(triple_pattern, context):
            _in_time()
            yield found


def parsed(text: str) -> Query:
    """The query `text`, refused when it does not parse, is an update, calls a service or names a dataset of its own."""
    try:
        query = prepareQuery(text)
    except Exception as error:  # rdflib raises pyparsing's errors, and plain exceptions for a query it cannot translate
        if _updates(text):
            raise QueryRefused(400, UPDATE_REFUSED) from error
        raise QueryRefused(400, f"the query does not parse: {error}") from error
    if query.algebra.datasetClause:
        reason = "FROM and FROM NAMED are refused: the default graph holds the data, and each ontology is a named graph"
        raise QueryRefused(400, reason)
    if "ServiceGraphPattern" in _names(query.algebra):
        raise QueryRefused(400, "SERVICE is refused: the endpoint answers from its own data alone")
    return query


def form(query: Query) -> str:
    """The query's form: SelectQuery, AskQuery, ConstructQuery or DescribeQuery."""
    name: str = query.algebra.name
    return name


def answer(dataset: Dataset, query: Query, limits: Limits) -> SPARQLResult:
    """The answer of `query` over `dataset` within `limits`."""
    token = _DEADLINE.set(time.monotonic() + limits.timeout)
    try:
        found = dict(evalQuery(dataset, query))
        _cap(found, limits.rows)
        return SPARQLResult(found)
    finally:
        _DEADLINE.reset(token)


def _cap(found: dict[str, Any], rows: int) -> None:
    """Reads the rows of a SELECT answer into `found`, refusing an answer of more than `rows` rows, or a graph of more statements."""
    if found["type_"] == "SELECT":
        read = list(itertools.islice(found["bindings"], rows + 1))
        if len(read) > rows:
            raise QueryRefused(400, f"the answer holds more than {rows} rows: page it with LIMIT and OFFSET")
        found["bindings"] = read
    elif found["type_"] in ("CONSTRUCT", "DESCRIBE") and len(found["graph"]) > rows:
        raise QueryRefused(400, f"the answer holds more than {rows} statements: narrow the query or page it with LIMIT")


def _in_time() -> None:
    deadline = _DEADLINE.get()
    if deadline is not None and time.monotonic() > deadline:
        raise QueryRefused(503, "the query ran out of time: narrow it or page it with LIMIT")


def _updates(text: str) -> bool:
    """Whether `text` parses as a SPARQL Update."""
    try:
        parseUpdate(text)
    except Exception:  # pyparsing's errors, as for a query
        return False
    return True


def _names(node: Any) -> set[str]:
    """The names of the algebra nodes in the tree under `node`."""
    return set(_walk(node))


def _walk(node: Any) -> Iterator[str]:
    if isinstance(node, CompValue):
        yield node.name
        for child in node.values():
            yield from _walk(child)
    elif isinstance(node, list | tuple):
        for child in node:
            yield from _walk(child)
