"""The vocabulary of the semantic registry and the `_meta` keys MCP carries it under."""

from rdflib import Namespace
from rdflib.namespace import RDFS, SH, XSD

SM = Namespace("https://jangrau13.github.io/semantic-mcp/terms#")

SEMANTIC_KEY = "io.github.jangrau13/semantic"
"""The key of a tool's `_meta` holding its semantic metadata as JSON-LD."""

SESSION_KEY = "io.github.jangrau13/session"
"""The key of a call's `_meta` holding the session's key, which facts are kept under."""

CHECK = "check"
"""The name of the check tool the add-on generates for every tool set."""

BASE_PREFIXES: dict[str, str] = {"sh": str(SH), "xsd": str(XSD), "rdfs": str(RDFS), "sm": str(SM)}
"""The prefixes every tool's JSON-LD context holds."""
