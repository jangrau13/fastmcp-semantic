"""The README's Python example runs as written, lists its tools with their semantic metadata, and serves the statements its
Turtle block shows at its SPARQL endpoint."""

import re
from functools import cache
from pathlib import Path
from typing import Any

from rdflib import Graph
from rdflib.compare import isomorphic
from starlette.testclient import TestClient

from fastmcp_semantic import SemanticTools
from fastmcp_semantic.terms import SEMANTIC_KEY

README = Path(__file__).resolve().parent.parent / "README.md"
PYTHON = re.compile(r"^```python\n(.*?)^```$", re.DOTALL | re.MULTILINE)
TURTLE = re.compile(r"^```turtle\n(.*?)^```$", re.DOTALL | re.MULTILINE)
DECLARED = {"check", "inspect", "recycle", "tally", "stamp"}


@cache
def example() -> dict[str, Any]:
    """The namespace left by running every Python block of the README in order."""
    blocks = PYTHON.findall(README.read_text())
    assert blocks, "the README has no Python block"
    namespace: dict[str, Any] = {"__name__": "readme_example"}
    exec(compile("\n".join(blocks), str(README), "exec"), namespace)
    return namespace


def test_the_readme_example_lists_every_tool_it_declares_with_its_semantic_meta() -> None:
    semantic = example()["semantic"]
    assert isinstance(semantic, SemanticTools)
    tools = {tool["name"]: tool for tool in semantic.listing()["tools"]}
    assert set(tools) == DECLARED
    for name, tool in tools.items():
        assert tool["_meta"][SEMANTIC_KEY]["@id"] == f"garage:{name}"


def test_the_readme_endpoint_serves_the_statements_its_turtle_block_shows() -> None:
    (shown,) = TURTLE.findall(README.read_text())
    client = TestClient(example()["app"])
    response = client.get("/sparql", params={"query": "CONSTRUCT WHERE { ?s ?p ?o }"}, headers={"Accept": "text/turtle"})
    assert response.status_code == 200, response.text
    assert isomorphic(Graph().parse(data=response.text, format="turtle"), Graph().parse(data=shown, format="turtle"))
