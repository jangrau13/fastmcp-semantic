"""The garage example served through FastAPI's `app.mcp()` lists the tools of the reference registry in garage_registry.json."""

import json
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from examples import garage
from fastmcp_semantic.terms import SEMANTIC_KEY
from tests.graphs import same, shown, statements
from tests.wire import listed

REGISTRY = Path(__file__).resolve().parent / "garage_registry.json"
PLAIN = ("name", "description", "inputSchema", "annotations")


def reference() -> dict[str, dict[str, Any]]:
    """The reference registry's tools by name."""
    return {tool["name"]: tool for tool in json.loads(REGISTRY.read_text())["tools"]}


NAMES = sorted(reference())


def served(client: TestClient) -> dict[str, dict[str, Any]]:
    return {tool["name"]: tool for tool in listed(client)}


def test_the_server_lists_every_tool_of_the_reference_and_no_other(garage_client: TestClient) -> None:
    assert sorted(served(garage_client)) == NAMES


@pytest.mark.parametrize("name", NAMES)
def test_a_tool_has_the_plain_mcp_fields_of_the_reference(garage_client: TestClient, name: str) -> None:
    tool = served(garage_client)[name]
    expected = reference()[name]
    assert {k: tool.get(k) for k in PLAIN} == {k: expected[k] for k in PLAIN}


@pytest.mark.parametrize("name", NAMES)
def test_a_tools_semantic_metadata_states_what_the_reference_states(garage_client: TestClient, name: str) -> None:
    got = statements(served(garage_client)[name]["_meta"][SEMANTIC_KEY])
    expected = statements(reference()[name]["_meta"][SEMANTIC_KEY])
    assert same(got, expected), f"served:\n{shown(got)}\nreference:\n{shown(expected)}"


def test_the_listing_without_a_server_is_what_the_server_lists(garage_client: TestClient) -> None:
    offline = {tool["name"]: tool for tool in garage.semantic.listing()["tools"]}
    online = served(garage_client)
    assert sorted(offline) == sorted(online)
    for name, tool in offline.items():
        assert {k: online[name].get(k) for k in PLAIN} == {k: tool[k] for k in PLAIN}
        assert online[name]["_meta"][SEMANTIC_KEY] == tool["_meta"][SEMANTIC_KEY]


def test_semantic_metadata_names_no_context_to_fetch(garage_client: TestClient) -> None:
    for tool in served(garage_client).values():
        assert isinstance(tool["_meta"][SEMANTIC_KEY]["@context"], dict)
