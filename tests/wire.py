"""MCP requests over stateless HTTP of revision 2026-07-28: a single POST per request with the headers a minimal client sends, and
the envelope the revision asks every request's `_meta` to carry."""

import json
from typing import Any

import httpx
from starlette.testclient import TestClient

from fastmcp_semantic.terms import SESSION_KEY

REVISION = "2026-07-28"
REQUEST_ID = "1"

ENVELOPE: dict[str, Any] = {"io.modelcontextprotocol/protocolVersion": REVISION, "io.modelcontextprotocol/clientCapabilities": {}}
"""The keys revision 2026-07-28 asks for in every request's `_meta`, which a minimal client does not send."""


def post(client: TestClient, method: str, params: dict[str, Any], tool: str | None = None) -> httpx.Response:
    """`method` with `params`, posted with the headers a minimal client sends."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": REVISION,
        "Mcp-Method": method,
    }
    if tool is not None:
        headers["Mcp-Name"] = tool
    body = {"jsonrpc": "2.0", "id": REQUEST_ID, "method": method, "params": params}
    return client.post("/mcp", content=json.dumps(body), headers=headers)


def request(client: TestClient, method: str, params: dict[str, Any], tool: str | None = None) -> dict[str, Any]:
    """The JSON-RPC result of `method`, its `_meta` carrying the revision's envelope."""
    enveloped = {**params, "_meta": {**ENVELOPE, **params.get("_meta", {})}}
    response = post(client, method, enveloped, tool)
    assert response.status_code == 200, f"{response.status_code} {response.text}"
    message = answer(response.headers.get("content-type", ""), response.text)
    assert "error" not in message, message
    result: dict[str, Any] = message["result"]
    return result


def call(client: TestClient, tool: str, arguments: dict[str, Any], key: str | None) -> dict[str, Any]:
    """The result of calling `tool` with `arguments`, carrying the session key `key` in `_meta` when given."""
    params: dict[str, Any] = {"name": tool, "arguments": arguments}
    if key is not None:
        params["_meta"] = {SESSION_KEY: key}
    return request(client, "tools/call", params, tool)


def listed(client: TestClient) -> list[dict[str, Any]]:
    """The tools the server lists."""
    tools: list[dict[str, Any]] = request(client, "tools/list", {})["tools"]
    return tools


def error_text(result: dict[str, Any]) -> str:
    """The text of an error result, which must be an error."""
    assert result.get("isError") is True, result
    return "\n".join(block["text"] for block in result["content"] if block.get("type") == "text")


def answer(content_type: str, body: str) -> dict[str, Any]:
    """The JSON-RPC response with the request's id, from a JSON body or from the data of an event stream."""
    if not content_type.lower().startswith("text/event-stream"):
        parsed: dict[str, Any] = json.loads(body)
        return parsed
    for event in body.replace("\r\n", "\n").split("\n\n"):
        data = "\n".join(line.removeprefix("data:").removeprefix(" ") for line in event.split("\n") if line.startswith("data:"))
        if data:
            message: dict[str, Any] = json.loads(data)
            if message.get("id") == REQUEST_ID:
                return message
    raise AssertionError(f"no response with id {REQUEST_ID} in the event stream: {body}")
