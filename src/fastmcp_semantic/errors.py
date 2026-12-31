"""Why a declaration or a call fails, each naming what it is about: a tool, a model or a condition, and the field when there is a field."""


class SemanticError(Exception):
    """A failure of the add-on."""


class DeclarationError(SemanticError):
    """A tool, a model or a condition that cannot be declared as a client reads it."""

    def __init__(self, subject: str, field: str | None, reason: str) -> None:
        self.subject = subject
        self.field = field
        self.reason = reason
        where = subject if field is None else f"{subject}, field {field}"
        super().__init__(f"{where}: {reason}")


class FieldTypeError(DeclarationError):
    """A field of a type that has no SHACL counterpart."""


class OwnClassError(DeclarationError):
    """A class of the app where the client needs a class of its fixed vocabulary: a target or a precondition's focus."""


class ExpressionError(DeclarationError):
    """An Owlready2 class expression that has no SHACL counterpart."""


class TurtleShapeError(DeclarationError):
    """A Turtle shape that does not parse or does not state the shape it is named by."""


class OntologyError(DeclarationError):
    """A model or field whose OWL class or property clashes with an entity of the tool set's ontology."""


class CallRefused(SemanticError):
    """A call whose arguments do not fit the tool's input."""

    def __init__(self, tool: str, field: str, reason: str) -> None:
        self.tool = tool
        self.field = field
        self.reason = reason
        super().__init__(f"tool {tool}, field {field}: {reason}")


class QueryRefused(SemanticError):
    """A SPARQL request the endpoint does not answer, with the HTTP status it answers with instead."""

    def __init__(self, status: int, reason: str) -> None:
        self.status = status
        self.reason = reason
        super().__init__(reason)


class OutputError(SemanticError):
    """A tool function that gave something other than its declared output."""

    def __init__(self, tool: str, reason: str) -> None:
        self.tool = tool
        self.reason = reason
        super().__init__(f"tool {tool}: {reason}")
