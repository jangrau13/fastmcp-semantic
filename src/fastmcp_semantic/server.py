"""The add-on's entry: a tool set on a FastMCP server, such as the server FastAPI's `app.mcp()` creates, whose tools are declared with types,
targets, preconditions and witnesses and listed with the semantic registry a client reads, and the read-only SPARQL endpoints
over the app's data."""

import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any, TypeVar

from fastapi import APIRouter, FastAPI, params
from fastmcp import FastMCP
from owlready2 import Ontology, ThingClass, World
from pydantic import BaseModel

from . import check as checking
from .call import ToolCall
from .conditions import Fact
from .declaration import declare
from .endpoint import SparqlEndpoint, ontology_graph
from .entities import Entities, entity_map
from .errors import DeclarationError
from .facts import FactStore, Hook
from .jsonld import to_jsonld
from .ontology import AppOntology
from .registry import RegistryWriter
from .schema import input_schema
from .sparql import Limits
from .terms import BASE_PREFIXES, CHECK, SEMANTIC_KEY
from .tool import SemanticTool

F = TypeVar("F", bound=Callable[..., Any])

_PREFIX = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")


class SemanticTools:
    """The semantic tools of `server`, under `prefix` and `namespace`, naming classes of `ontologies` by their prefixes.

    The app's own models become OWL classes of `namespace` in the world of `ontologies`, readable through `ontology` and `class_of`.
    """

    def __init__(self, server: FastMCP, *, prefix: str, namespace: str, ontologies: Mapping[str, Ontology] | None = None) -> None:
        named = dict(ontologies or {})
        subject = f"tool set {prefix}"
        if not _PREFIX.fullmatch(prefix) or prefix in BASE_PREFIXES or prefix in named:
            raise DeclarationError(subject, None, "the prefix must be a name that neither the registry nor an ontology takes")
        if not namespace.endswith(("#", "/")):
            raise DeclarationError(subject, None, "the namespace must end in # or /")
        worlds = {id(o.world): o.world for o in named.values()}
        if len(worlds) > 1:
            raise DeclarationError(subject, None, "the ontologies must share a single Owlready2 world")
        world = next(iter(worlds.values())) if worlds else World()
        self._server = server
        self._namespace = namespace
        self._ontologies = tuple(named.values())
        self._prefixes = {**BASE_PREFIXES, **{p: o.base_iri for p, o in named.items()}, prefix: namespace}
        self._ontology = AppOntology(world, namespace)
        self._registry = RegistryWriter(namespace, self._prefixes, self._ontology)
        self._facts = FactStore()
        self._entries: list[dict[str, Any]] = []
        self._endpoints: list[SparqlEndpoint] = []
        self._add(checking.check, CHECK, None, read_only=True, destructive=False, check=True)

    @property
    def ontology(self) -> Ontology:
        """The ontology of the app's own types."""
        return self._ontology.onto

    @property
    def facts(self) -> FactStore:
        """The facts kept per session key."""
        return self._facts

    def class_of(self, model: type[BaseModel]) -> ThingClass:
        """The OWL class of `model`: the TBox class it is bound to, if any, else the class of the app's own type."""
        found: ThingClass = self._registry.class_of(model)
        return found

    def tool(
        self, *, name: str | None = None, description: str | None = None, read_only: bool = False, destructive: bool = False
    ) -> Callable[[F], F]:
        """Declares the decorated function as a tool and serves it; the function stays as it was, for FastAPI's decorators too.

        A read-only tool runs when agent code calls it; any other runs after the run's writes commit, destroying things when
        `destructive`. Its name and description default to the function's name and docstring.
        """

        def declared(function: F) -> F:
            tool_name = name or function.__name__
            if tool_name == CHECK:
                raise DeclarationError(f"tool {tool_name}", None, "the add-on generates the check tool, so no tool may take its name")
            self._add(function, tool_name, description, read_only=read_only, destructive=destructive, check=False)
            return function

        return declared

    def computes(self, fact: Fact) -> Callable[[Hook], Hook]:
        """Computes `fact` on demand with the decorated function, given the session key, where tool code did not record it."""

        def hooked(computes: Hook) -> Hook:
            self._facts.hook(self._namespace + fact.name, computes)
            return computes

        return hooked

    def listing(self) -> dict[str, Any]:
        """The tool set's `tools/list` result as a client reads it, without a server."""
        return {"tools": [dict(entry) for entry in self._entries]}

    def sparql(
        self,
        app: FastAPI | APIRouter,
        sources: Sequence[Entities[Any]],
        *,
        path: str = "/sparql",
        timeout: float = 10.0,
        row_limit: int = 10_000,
        dependencies: Sequence[params.Depends] = (),
    ) -> SparqlEndpoint:
        """Serves a read-only SPARQL 1.1 endpoint at `path` of `app`, behind `dependencies`, over the objects of `sources` in the
        default graph and each ontology of the tool set in a named graph of its base IRI.

        A query runs for at most `timeout` seconds and its answer holds at most `row_limit` rows, or statements of a graph. The
        endpoint keeps the dataset it builds, drops it after every call of a tool that is not read-only, and drops it when the app
        calls `invalidate()` on it, as after a write through its REST routes.
        """
        subject = f"SPARQL endpoint {path}"
        if timeout <= 0:
            raise DeclarationError(subject, "timeout", "a query needs some time to run: give a timeout above 0 seconds")
        if row_limit < 1:
            raise DeclarationError(subject, "row_limit", "an answer needs room for a row: give a row limit of at least 1")
        maps = [entity_map(source, self._namespace, self.class_of) for source in sources]
        endpoint = SparqlEndpoint(maps, [ontology_graph(o) for o in self._ontologies], Limits(timeout, row_limit))
        app.include_router(endpoint.router(path, dependencies))
        self._endpoints.append(endpoint)
        return endpoint

    def _changed(self) -> None:
        """Drops the dataset of every endpoint, after a tool that may have changed the app's data ran."""
        for endpoint in self._endpoints:
            endpoint.invalidate()

    def _add(self, function: Callable[..., Any], name: str, description: str | None, *, read_only: bool, destructive: bool, check: bool) -> None:
        if any(entry["name"] == name for entry in self._entries):
            raise DeclarationError(f"tool {name}", None, "the tool set has a tool of this name")
        declaration = declare(function, name, description, read_only, destructive, check, self._ontology.owns)
        graph = self._registry.tool(declaration)
        annotations: dict[str, bool] = {"readOnlyHint": True} if read_only else {"readOnlyHint": False, "destructiveHint": destructive}
        entry: dict[str, Any] = {
            "name": name,
            "description": declaration.description,
            "inputSchema": input_schema([i.spec for i in declaration.inputs], declaration.target is not None),
            "annotations": annotations,
            "_meta": {SEMANTIC_KEY: to_jsonld(graph, self._registry.ns[name], self._prefixes)},
        }
        self._server.add_tool(SemanticTool.of(entry, ToolCall(declaration, self._facts, self._namespace, self._changed)))
        self._entries.append(entry)
