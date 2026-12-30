"""The README's Python example runs as written and lists its tools with their semantic metadata."""

import re
from pathlib import Path
from typing import Any

from fastmcp_semantic import SemanticTools
from fastmcp_semantic.terms import SEMANTIC_KEY

README = Path(__file__).resolve().parent.parent / "README.md"
BLOCK = re.compile(r"^```python\n(.*?)^```$", re.DOTALL | re.MULTILINE)
DECLARED = {"check", "inspect", "recycle", "tally", "stamp"}


def example() -> dict[str, Any]:
    """The namespace left by running every Python block of the README in order."""
    blocks = BLOCK.findall(README.read_text())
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
