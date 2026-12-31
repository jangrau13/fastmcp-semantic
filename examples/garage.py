"""The garage tools of the reference registry in tests/garage_registry.json, served by FastAPI's `app.mcp()` with the semantic add-on,
and a read-only SPARQL endpoint over the batteries the garage keeps.

Run with `uv run fastapi dev examples/garage.py`; the tools are at /mcp and the endpoint at /sparql.
"""

from datetime import date
from typing import Annotated, Literal

from fastapi import FastAPI
from owlready2 import DataProperty, Thing, World
from pydantic import BaseModel, ConfigDict, Field

from fastmcp_semantic import (
    Condition,
    Declares,
    Entities,
    Fact,
    Facts,
    Holds,
    Kind,
    Object,
    Ref,
    SemanticModel,
    SemanticTools,
    Target,
    Where,
)

FUTURAM = "https://www.purl.org/futuram#"
FLEET = "https://fleet.example/data#"

world = World()
futuram = world.get_ontology(FUTURAM)
with futuram:

    class Product(Thing):
        pass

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

NOTED_COMPONENTS = (f"{FLEET}battery1", f"{FLEET}cell1")


class Report(BaseModel):
    """a condition report"""

    model_config = ConfigDict(populate_by_name=True)

    summary: Annotated[str, Field(description="the condition in a sentence")]
    flags: list[str] = Field(default_factory=list)
    grade: Literal["A", "B", "C"]
    cycles: int
    mass: float
    ok: bool
    checked_on: date = Field(alias="checkedOn")


class LookupResult(BaseModel):
    product: Annotated[Object[Product], Field(description="the vehicle found")]
    model: Annotated[Kind[Product], Field(description="the kind of vehicle")]


class Receipt(BaseModel):
    batch: Annotated[str, Field(description="the recycling batch the battery joined")]


class Weight(BaseModel):
    kg: float


class Tally(BaseModel):
    count: int


@semantic.tool(read_only=True)
def inspect(
    target: Target[Battery],  # type: ignore[valid-type]
    depth: Annotated[int | None, Field(description="how many levels of parts to look into")] = None,
) -> Report:
    """checks a battery and gives a condition report"""
    looked = depth if depth is not None else 1
    return Report(
        summary=f"{target.id} holds its charge",
        flags=["looked into"] * looked,
        grade="A",
        cycles=412,
        mass=48.5,
        ok=True,
        checked_on=date(2026, 12, 30),
    )


@semantic.tool(read_only=True)
def lookup(
    code: Annotated[str, Field(pattern=r"^V[0-9]+_[0-9]{4}$", description="the vehicle's code, as V0301030103_2025")],
) -> LookupResult:
    """finds a vehicle by its code"""
    kind, year = code.split("_")
    return LookupResult(product=Ref(id=f"{FLEET}{kind.lower()}_{year}"), model=Ref(id=f"{FUTURAM}{kind}"))


@semantic.tool(destructive=True)
def recycle(target: Where[Battery, Spare]) -> Receipt:  # type: ignore[valid-type]
    """sends a spare battery to recycling"""
    return Receipt(batch=f"batch-{target.id.rsplit('#', 1)[-1]}")


@semantic.tool()
def weigh(
    target: Target[Component],  # type: ignore[valid-type]
    grams: Annotated[float, Field(description="the scale's reading")],
    noted: Holds[Noted],  # type: ignore[valid-type]
) -> Weight:
    """checks the mass of a component"""
    return Weight(kg=grams / 1000)


@semantic.tool(read_only=True)
def tally(noted: Holds[Noted]) -> Tally:  # type: ignore[valid-type]
    """counts the components that carry a note"""
    return Tally(count=len(NOTED_COMPONENTS))


@semantic.tool()
def stamp(facts: Facts, reason: str | None = None) -> Declares[Stamped]:  # type: ignore[valid-type]
    """stamps the fleet's papers"""
    return facts.record(Stamped)


class BatteryRef(SemanticModel, of=Battery):
    """a battery by its IRI"""


class Stock(BaseModel):
    """a battery the garage keeps"""

    battery: BatteryRef
    note: str
    cycles: int


def stock() -> list[Stock]:
    """The batteries the garage keeps."""
    return [Stock(battery=BatteryRef(id=f"{FLEET}battery1", label="front battery"), note="spare", cycles=412)]


sparql = semantic.sparql(app, [Entities(Stock, stock, subject="battery", properties={"note": note})])
