"""Statements as a single nested JSON-LD object under an inline context, as a client reads a tool's semantic metadata: the root node with
every node it leads to embedded where first reached, lists as `@list`, and literals in the form that reads back as the same literal."""

import json
import re
from collections.abc import Mapping
from typing import Any

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.collection import Collection
from rdflib.namespace import RDF, XSD
from rdflib.term import Node

_LOCAL = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]*")


def to_jsonld(graph: Graph, root: URIRef, prefixes: Mapping[str, str]) -> dict[str, Any]:
    """The statements of `graph` reachable from `root`, as JSON-LD with `prefixes` as its context."""
    writer = _Writer(graph, prefixes, root)
    return {"@context": dict(prefixes), **writer.node(root)}


class _Writer:
    def __init__(self, graph: Graph, prefixes: Mapping[str, str], root: URIRef) -> None:
        self.graph = graph
        self.namespaces = sorted(prefixes.items(), key=lambda p: -len(p[1]))
        self.emitted: set[Node] = {root}
        shared = [o for o in graph.objects() if isinstance(o, BNode)]
        self.labels = {o: f"_:b{i}" for i, o in enumerate(sorted({o for o in shared if shared.count(o) > 1}))}

    def compact(self, iri: Node) -> str:
        for prefix, namespace in self.namespaces:
            local = str(iri)[len(namespace) :]
            if str(iri).startswith(namespace) and _LOCAL.fullmatch(local):
                return f"{prefix}:{local}"
        return str(iri)

    def node(self, subject: Node) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if isinstance(subject, URIRef):
            out["@id"] = self.compact(subject)
        elif subject in self.labels:
            out["@id"] = self.labels[subject]
        types = sorted(self.compact(t) for t in self.graph.objects(subject, RDF.type))
        if types:
            out["@type"] = types[0] if len(types) == 1 else types
        for predicate in sorted({p for p in self.graph.predicates(subject) if p != RDF.type}):
            values = sorted((self.value(o) for o in self.graph.objects(subject, predicate)), key=lambda v: json.dumps(v, sort_keys=True))
            out[self.compact(predicate)] = values[0] if len(values) == 1 else values
        return out

    def value(self, o: Node) -> Any:
        if isinstance(o, Literal):
            return self.literal(o)
        if o == RDF.nil:
            return {"@list": []}
        if isinstance(o, BNode) and (o, RDF.first, None) in self.graph:
            return {"@list": [self.value(item) for item in Collection(self.graph, o)]}
        if o in self.emitted or (o, None, None) not in self.graph:
            return {"@id": self.labels.get(o, f"_:{o}")} if isinstance(o, BNode) else {"@id": self.compact(o)}
        self.emitted.add(o)
        return self.node(o)

    def literal(self, literal: Literal) -> Any:
        if literal.language:
            return {"@value": str(literal), "@language": literal.language}
        datatype = literal.datatype
        if datatype is None:
            return str(literal)
        python = literal.toPython()
        if datatype == XSD.integer and isinstance(python, int):
            return python
        if datatype == XSD.boolean and isinstance(python, bool):
            return python
        return {"@value": str(literal), "@type": self.compact(datatype)}
