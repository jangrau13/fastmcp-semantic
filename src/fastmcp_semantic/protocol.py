"""The SPARQL 1.1 Protocol's query operation as the endpoint reads it: the query of a GET's `query` parameter, of a POST's
form-encoded `query` field or of a POST's `application/sparql-query` body, and the answer's media type negotiated by Accept."""

from dataclasses import dataclass
from urllib.parse import parse_qs

from starlette.requests import Request

from .errors import QueryRefused
from .sparql import GRAPH_FORMS, UPDATE_REFUSED

FORM = "application/x-www-form-urlencoded"
SPARQL_QUERY = "application/sparql-query"
SPARQL_UPDATE = "application/sparql-update"

DATASET_FIELDS = frozenset({"default-graph-uri", "named-graph-uri"})
"""The protocol's parameters naming a dataset of the request's own, which the endpoint refuses."""

RESULTS: tuple[tuple[str, str], ...] = (
    ("application/sparql-results+json", "json"),
    ("application/sparql-results+xml", "xml"),
    ("application/json", "json"),
    ("application/xml", "xml"),
)
"""The media types of a SELECT or ASK answer with rdflib's serialization of each, the default first."""

GRAPHS: tuple[tuple[str, str], ...] = (("text/turtle", "turtle"), ("application/n-triples", "nt"))
"""The media types of a CONSTRUCT or DESCRIBE answer with rdflib's serialization of each, the default first."""


@dataclass(frozen=True)
class MediaRange:
    """A media range of an Accept header with its quality."""

    kind: str
    subtype: str
    quality: float

    def matches(self, kind: str, subtype: str) -> bool:
        return self.kind in ("*", kind) and self.subtype in ("*", subtype)

    @property
    def specificity(self) -> int:
        return (self.kind != "*") + (self.subtype != "*")


async def query_text(request: Request) -> str:
    """The query `request` carries, refused when it carries none or several, an update, or a dataset of its own."""
    fields = {key: request.query_params.getlist(key) for key in request.query_params.keys()}
    if request.method == "POST":
        for key, values in (await _posted(request)).items():
            fields[key] = fields.get(key, []) + values
    if "update" in fields:
        raise QueryRefused(400, UPDATE_REFUSED)
    named = sorted(DATASET_FIELDS & set(fields))
    if named:
        reason = f"{', '.join(named)} is refused: the default graph holds the data, and each ontology is a named graph"
        raise QueryRefused(400, reason)
    queries = fields.get("query", [])
    if len(queries) != 1:
        raise QueryRefused(400, "a request carries a single query")
    return queries[0]


def negotiated(query_form: str, accept: str | None) -> tuple[str, str]:
    """The media type of the answer to a query of `query_form` and its rdflib serialization, the best the Accept header `accept`
    takes, the default when it names none; refused when it takes none of them."""
    offers = GRAPHS if query_form in GRAPH_FORMS else RESULTS
    if accept is None or not accept.strip():
        return offers[0]
    ranges = [found for found in (_range(part) for part in accept.split(",")) if found is not None]
    best: tuple[str, str] | None = None
    quality = 0.0
    for offer in offers:
        offered = _quality(offer[0], ranges)
        if offered > quality:
            best, quality = offer, offered
    if best is None:
        raise QueryRefused(406, f"the answer is offered as {', '.join(media for media, _ in offers)}")
    return best


async def _posted(request: Request) -> dict[str, list[str]]:
    """The fields of a POST's body: its form fields, or its body as the query."""
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media == SPARQL_UPDATE:
        raise QueryRefused(400, UPDATE_REFUSED)
    if media not in (FORM, SPARQL_QUERY):
        raise QueryRefused(415, f"a query is posted as {FORM} or as {SPARQL_QUERY}")
    try:
        text = (await request.body()).decode("utf-8")
    except UnicodeDecodeError as error:
        raise QueryRefused(400, "the body is no UTF-8 text") from error
    return parse_qs(text, keep_blank_values=True) if media == FORM else {"query": [text]}


def _range(part: str) -> MediaRange | None:
    """The media range of a part of an Accept header, or None when the part is no media range."""
    media, *parameters = (piece.strip() for piece in part.split(";"))
    kind, slash, subtype = media.lower().partition("/")
    if not slash or not kind or not subtype:
        return None
    quality = 1.0
    for parameter in parameters:
        name, _, value = parameter.partition("=")
        if name.strip().lower() == "q":
            try:
                quality = float(value)
            except ValueError:
                return None
    return MediaRange(kind, subtype, quality)


def _quality(media: str, ranges: list[MediaRange]) -> float:
    """The quality the most specific range matching `media` gives it, 0 when no range matches."""
    kind, _, subtype = media.partition("/")
    matching = [(found.specificity, found.quality) for found in ranges if found.matches(kind, subtype)]
    return max(matching)[1] if matching else 0.0
