"""A read-only SPARQL 1.1 endpoint over an app's data: the statements of its entity sources in the default graph and each
ontology the tool set names in a named graph of the ontology's base IRI. The dataset is built when a query first needs it and
kept until the endpoint is invalidated."""

import io
import threading
from collections.abc import Sequence

import anyio.to_thread
from fastapi import APIRouter, Request, Response, params
from fastapi.responses import PlainTextResponse
from owlready2 import Ontology
from rdflib import Dataset, Graph, URIRef

from .entities import EntityMap
from .errors import QueryRefused
from .protocol import negotiated, query_text
from .sparql import Limits, TimedMemory, answer, form, parsed


class SparqlEndpoint:
    """The endpoint over the objects of `sources` and the statements of `ontologies`, each query answered within `limits`."""

    def __init__(self, sources: Sequence[EntityMap], ontologies: Sequence[tuple[URIRef, Graph]], limits: Limits) -> None:
        self.limits = limits
        self._sources = tuple(sources)
        self._ontologies = tuple(ontologies)
        self._lock = threading.Lock()
        self._built: Dataset | None = None
        self._generation = 0

    def invalidate(self) -> None:
        """Drops the dataset, so the next query reads the sources again: call it after the app's data changed outside a tool."""
        with self._lock:
            self._built = None
            self._generation += 1

    def dataset(self) -> Dataset:
        """The dataset queries read: the kept dataset, else a new dataset of the sources, kept unless invalidated meanwhile."""
        with self._lock:
            if self._built is not None:
                return self._built
            generation = self._generation
        built = self._build()
        with self._lock:
            if generation == self._generation:
                self._built = built
        return built

    def router(self, path: str, dependencies: Sequence[params.Depends]) -> APIRouter:
        """The routes of the endpoint at `path`, GET and POST, behind `dependencies`."""
        router = APIRouter(dependencies=list(dependencies))
        router.add_api_route(path, self._serve, methods=["GET", "POST"], summary="SPARQL 1.1 query endpoint, read-only")
        return router

    async def _serve(self, request: Request) -> Response:
        try:
            text = await query_text(request)
            served: Response = await anyio.to_thread.run_sync(self._respond, text, request.headers.get("accept"))
        except QueryRefused as refused:
            return PlainTextResponse(refused.reason, status_code=refused.status)
        return served

    def _respond(self, text: str, accept: str | None) -> Response:
        query = parsed(text)
        media, serialization = negotiated(form(query), accept)
        result = answer(self.dataset(), query, self.limits)
        return Response(result.serialize(format=serialization), media_type=media)

    def _build(self) -> Dataset:
        dataset = Dataset(store=TimedMemory(), default_union=False)
        for iri, statements in self._ontologies:
            named = dataset.graph(iri)
            named += statements
        for source in self._sources:
            source.add_to(dataset.default_graph)
        return dataset


def ontology_graph(ontology: Ontology) -> tuple[URIRef, Graph]:
    """The statements of `ontology` and the name of its graph, its base IRI."""
    written = io.BytesIO()
    ontology.save(file=written, format="ntriples")
    return URIRef(ontology.base_iri), Graph().parse(data=written.getvalue().decode("utf-8"), format="nt")
