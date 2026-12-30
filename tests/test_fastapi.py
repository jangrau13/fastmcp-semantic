"""FastAPI's `app.mcp()` gives the FastMCP server the add-on serves its tools on, `_meta` and annotations passed through."""

from fastapi import FastAPI
from fastmcp import FastMCP
from starlette.testclient import TestClient

from fastmcp_semantic.terms import SEMANTIC_KEY
from tests.wire import listed, post


def test_app_mcp_creates_a_fastmcp_server() -> None:
    assert isinstance(FastAPI().mcp(), FastMCP)


def test_a_request_without_the_revisions_envelope_as_mcp_client_sends_it_today_is_refused(garage_client: TestClient) -> None:
    response = post(garage_client, "tools/list", {})
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == -32602
    assert "io.modelcontextprotocol/protocolVersion" in error["message"]


def test_the_served_listing_carries_the_semantic_meta_and_the_annotations(garage_client: TestClient) -> None:
    tools = {t["name"]: t for t in listed(garage_client)}
    assert tools["recycle"]["annotations"] == {"readOnlyHint": False, "destructiveHint": True}
    assert tools["recycle"]["_meta"][SEMANTIC_KEY]["@id"] == "garage:recycle"
