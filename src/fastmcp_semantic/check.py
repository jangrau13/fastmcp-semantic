"""The check tool every tool set gets: a client asks it whether a declared fact holds for the session whose key the call carries."""

from pydantic import BaseModel

from .facts import Facts


class CheckOutput(BaseModel):
    holds: bool


def check(witness: str, facts: Facts) -> CheckOutput:
    """tells whether a fact of this server holds"""
    return CheckOutput(holds=facts.holds_iri(witness))
