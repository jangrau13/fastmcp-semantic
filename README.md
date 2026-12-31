# fastmcp-semantic

fastmcp-semantic adds semantic annotations to the MCP tools of a FastAPI app. Each tool publishes, in its `_meta`, the ontology class it acts on, its precondition as a SHACL shape and the shapes of its input and output, as JSON-LD, so an MCP client can tell which tool fits an object and whether a call is allowed before making it. The tools run on the FastMCP server that FastAPI's `app.mcp()` creates, and the ontology classes come from [Owlready2](https://owlready2.readthedocs.io/).

## Install

The library needs Python 3.12 or later. Add it as a git dependency pinned to its tag:

```toml
[project]
dependencies = ["fastmcp-semantic"]

[tool.uv.sources]
fastmcp-semantic = { git = "https://github.com/jangrau13/fastmcp-semantic", tag = "v0.2.0" }
```

`uv add git+https://github.com/jangrau13/fastmcp-semantic --tag v0.2.0` writes the same entries.

For a new app, the [fastapi-semantic-mcp-creator](https://github.com/jangrau13/fastapi-semantic-mcp-creator) template generates a FastAPI project on this library, with an example domain and its tests:

```
uvx copier copy gh:jangrau13/fastapi-semantic-mcp-creator my-app
```

## Example

Shortened from [examples/garage.py](examples/garage.py):

```python
from typing import Annotated

from fastapi import FastAPI
from owlready2 import DataProperty, Thing, World
from pydantic import BaseModel, Field

from fastmcp_semantic import Condition, Declares, Fact, Facts, Holds, SemanticTools, Target, Where

world = World()
futuram = world.get_ontology("https://www.purl.org/futuram#")
with futuram:

    class Component(Thing):
        pass

    class Battery(Component):
        pass

    class note(DataProperty):
        range = [str]


app = FastAPI()
semantic = SemanticTools(app.mcp(), prefix="garage", namespace="https://garage.example/terms#", ontologies={"futuram": futuram})

Spare = Condition("Spare", note.value("spare"), description="the battery is kept as a spare")
Noted = Condition("Noted", note.min(1), every=Component, description="every component carries a note")
Stamped = Fact("Stamped", description="the fleet's papers carry a stamp")


class Report(BaseModel):
    """a condition report"""

    summary: Annotated[str, Field(description="the condition in a sentence")]
    ok: bool


class Receipt(BaseModel):
    batch: str


class Tally(BaseModel):
    count: int


@semantic.tool(read_only=True)
def inspect(target: Target[Battery]) -> Report:  # type: ignore[valid-type]
    """checks a battery and gives a condition report"""
    return Report(summary=f"{target.id} holds its charge", ok=True)


@semantic.tool(destructive=True)
def recycle(target: Where[Battery, Spare]) -> Receipt:  # type: ignore[valid-type]
    """sends a spare battery to recycling"""
    return Receipt(batch=f"batch-{target.id.rsplit('#', 1)[-1]}")


@semantic.tool(read_only=True)
def tally(noted: Holds[Noted]) -> Tally:  # type: ignore[valid-type]
    """counts the components that carry a note"""
    return Tally(count=2)


@semantic.tool()
def stamp(facts: Facts) -> Declares[Stamped]:  # type: ignore[valid-type]
    """stamps the fleet's papers"""
    return facts.record(Stamped)
```

`SemanticTools` takes the FastMCP server, a prefix and namespace for the app's own terms, and the Owlready2 ontologies it names by prefix, which must share a single `World`. The parameter types of a tool function state the tool:

- `Target[Battery]` makes the tool callable on an object of `futuram:Battery`. The client sends it as `{"target": {"id": "<iri>"}}` and the function gets a `Ref` with `id` and `label`.
- `Where[Battery, Spare]` adds a precondition on the target. A `Condition` holds an Owlready2 class expression, or a SHACL shape in Turtle (`turtle=`) for what OWL cannot say.
- `Holds[Noted]` makes `Noted` a precondition on the session's data, checked on every instance of the `every=` class. The parameter is no input of the tool.
- `Facts` gives the tool the session's facts, and `Declares[Stamped]` as the return type makes recording `Stamped` the tool's output.
- Any other parameter is an input, read as a Pydantic field with its default and `Field` constraints, and the return type is a Pydantic model.

Inputs and model fields can be `Object[C]`, an object of the ontology class `C`, or `Kind[C]`, a class under `C`. A model declared as `class Ticket(SemanticModel, of=onto.Ticket)` stands for that ontology class and can be a target. `@semantic.computes(fact)` computes a fact from the session key where no tool recorded it, and `semantic.listing()` gives the `tools/list` result without a server.

`uv run fastapi dev examples/garage.py` serves the full example, with its tools at `/mcp` and its SPARQL endpoint at `/sparql`.

## Published metadata

Every listed tool carries its statements under the `_meta` key `io.github.jangrau13/semantic`, as a single JSON-LD object in the vocabulary `https://jangrau13.github.io/semantic-mcp/terms#` (prefix `sm`). `sm:target` names the class the tool acts on, `sm:precondition` is a SHACL node shape whose `sm:on` is `sm:Target` or `sm:Environment`, and `sm:input` and `sm:output` are SHACL node shapes of the tool's fields. The tool's `annotations` carry `readOnlyHint` and `destructiveHint`. The `recycle` tool above publishes:

```json
{
  "@context": {
    "sh": "http://www.w3.org/ns/shacl#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "futuram": "https://www.purl.org/futuram#",
    "garage": "https://garage.example/terms#",
    "sm": "https://jangrau13.github.io/semantic-mcp/terms#"
  },
  "@id": "garage:recycle",
  "sm:target": { "@id": "futuram:Battery" },
  "sm:precondition": {
    "@id": "garage:Spare",
    "@type": "sh:NodeShape",
    "sm:on": { "@id": "sm:Target" },
    "sh:description": "the battery is kept as a spare",
    "sh:property": { "sh:path": { "@id": "futuram:note" }, "sh:hasValue": "spare" }
  },
  "sm:input": { "@id": "garage:RecycleInput", "@type": "sh:NodeShape" },
  "sm:output": {
    "@id": "garage:Receipt",
    "@type": "sh:NodeShape",
    "sh:property": [
      { "sh:path": { "@id": "garage:batch" }, "sh:name": "batch", "sh:datatype": { "@id": "xsd:string" },
        "sh:minCount": 1, "sh:maxCount": 1 }
    ]
  }
}
```

[tests/garage_registry.json](tests/garage_registry.json) holds the full listing of the garage tools.

## Session key and the check tool

Facts are kept per session key, which a call carries in its `params._meta` under `io.github.jangrau13/session`. A tool that takes `Facts` refuses a call without it.

Every tool set has a generated tool named `check` (`sm:role sm:Check`). It takes `witness`, the IRI of a fact, and answers `{"holds": true}` or `{"holds": false}` for the session whose key the call carries.

## Requests

The server speaks MCP revision 2026-07-28 over stateless HTTP, a single POST per request. Every request's `params._meta` carries `io.modelcontextprotocol/protocolVersion` and `io.modelcontextprotocol/clientCapabilities`, and a request without them is refused with error `-32602`. The tests also send the headers `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method` and, on `tools/call`, `Mcp-Name`. A check call looks like this:

```json
{
  "jsonrpc": "2.0",
  "id": "1",
  "method": "tools/call",
  "params": {
    "name": "check",
    "arguments": { "witness": "https://garage.example/terms#Stamped" },
    "_meta": {
      "io.modelcontextprotocol/protocolVersion": "2026-07-28",
      "io.modelcontextprotocol/clientCapabilities": {},
      "io.github.jangrau13/session": "trace-1"
    }
  }
}
```

A tool's output comes back as `structuredContent`. A call whose arguments do not fit the tool's input gets an error result (`isError`) naming the tool and the field.

## SPARQL endpoint

`semantic.sparql(app, sources)` serves a read-only SPARQL 1.1 endpoint over the app's data at `/sparql`, so any client of SPARQL endpoints, an agent checking a precondition among them, reads the objects the tools act on. Each source is an `Entities` of a model and a function giving its values:

```python
from fastmcp_semantic import Entities, SemanticModel


class BatteryRef(SemanticModel, of=Battery):
    """a battery by its IRI"""


class Stock(BaseModel):
    """a battery the garage keeps"""

    battery: BatteryRef
    note: str
    cycles: int


def stock() -> list[Stock]:
    return [Stock(battery=BatteryRef(id="https://fleet.example/data#battery1", label="front battery"), note="spare", cycles=412)]


sparql = semantic.sparql(app, [Entities(Stock, stock, subject="battery", properties={"note": note})])
```

The default graph holds the statements of every value the sources give. A value's `subject` field names the object it is about, which is an instance of the field's TBox class with its label as `rdfs:label`. Every other field is stated with the property IRI the registry publishes for it, `garage:cycles` here, unless `properties` maps it to a TBox property, as `note` maps to `futuram:note`, the property the `Spare` precondition reads. A nested model is a blank node of its class in the tool namespace. A source of a bound model, such as `Entities(BatteryRef, refs)`, states each object's class and label. The source above gives:

```turtle
@prefix futuram: <https://www.purl.org/futuram#> .
@prefix garage: <https://garage.example/terms#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

<https://fleet.example/data#battery1> a futuram:Battery ;
    rdfs:label "front battery" ;
    futuram:note "spare" ;
    garage:cycles 412 .
```

Each ontology the tool set names is a named graph of its base IRI, `<https://www.purl.org/futuram#>` here. The tool registry is in no graph: clients read it from `tools/list`.

The endpoint answers the query operation of the SPARQL 1.1 Protocol: `GET /sparql?query=...`, a POST of the form field `query`, and a POST of an `application/sparql-query` body. SELECT and ASK answer as `application/sparql-results+json` (the default) or `application/sparql-results+xml`, CONSTRUCT and DESCRIBE as `text/turtle` (the default) or `application/n-triples`, chosen by the `Accept` header; a header taking none of them gets 406. rdflib evaluates the queries.

| Refused | Status |
|---|---|
| SPARQL Update, as an `update` field, an `application/sparql-update` body or a query that parses as an update, LOAD included | 400 |
| `SERVICE`, `FROM`, `FROM NAMED`, `default-graph-uri` and `named-graph-uri` | 400 |
| an answer of more than `row_limit` rows, or statements of a graph (default 10000) | 400 |
| a query running longer than `timeout` seconds (default 10) | 503 |

`dependencies=[Depends(...)]` puts the endpoint behind the app's own dependencies, such as its authentication, and `path=` mounts it elsewhere. The endpoint builds its dataset when a query first needs it and keeps it. A call of a tool that is not read-only drops it, and the app drops it with `sparql.invalidate()` after changing its data otherwise, as in a REST route.

The dataset lives in memory, so the data the sources give must fit there. A store too large for that needs a mapping of SPARQL to its own query language, which this library does not provide.

## Tests

```
uv sync
uv run pytest
```

The tests serve `examples/garage.py` in process, send MCP requests to it as revision 2026-07-28 does, and compare its listing with `tests/garage_registry.json`. `tests/depot.py` serves the SPARQL endpoint over data that tools and a REST route change.

## Links

- FastAPI MCP tutorial: https://fastapi.tiangolo.com/tutorial/mcp/
- FastMCP: https://gofastmcp.com
- Owlready2: https://owlready2.readthedocs.io/

## Licence

MIT, see [LICENSE](LICENSE).
