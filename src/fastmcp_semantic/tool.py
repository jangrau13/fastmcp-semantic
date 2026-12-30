"""A semantic tool as FastMCP serves it: the input schema and `_meta` the add-on wrote, run by its call, a refused call an error result."""

import json
from typing import Any

from fastmcp.server.dependencies import get_context
from fastmcp.tools import Tool, ToolResult
from pydantic import PrivateAttr

from .call import ToolCall
from .errors import CallRefused
from .terms import SESSION_KEY


class SemanticTool(Tool):
    """A tool whose schema and semantic metadata come from its declaration, run by a `ToolCall`."""

    _call: ToolCall = PrivateAttr()

    @classmethod
    def of(cls, entry: dict[str, Any], call: ToolCall) -> "SemanticTool":
        """The tool listed as `entry`, run by `call`."""
        tool = cls(
            name=entry["name"],
            description=entry["description"],
            parameters=entry["inputSchema"],
            annotations=entry["annotations"],
            meta=entry["_meta"],
        )
        tool._call = call
        return tool

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        try:
            structured = await self._call.run(arguments, session_key())
        except CallRefused as refused:
            return ToolResult(content=str(refused), is_error=True)
        return ToolResult(content=json.dumps(structured), structured_content=structured)


def session_key() -> str | None:
    """The session key the current call carries in its `_meta`, if any."""
    meta = get_context().request_context.meta
    key = meta.get(SESSION_KEY) if isinstance(meta, dict) else None
    return key if isinstance(key, str) else None
