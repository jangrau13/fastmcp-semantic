"""A depot of batteries whose data tools and a REST route change, with SPARQL endpoints over it behind a token: `/sparql` with
a cap of 15 rows, below the statements of the tests' two batteries, and `/sparql/tight` with a time limit of 50 milliseconds."""

from datetime import date
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from owlready2 import DataProperty, FunctionalProperty, ObjectProperty, Thing, World
from pydantic import BaseModel, Field

from fastmcp_semantic import Entities, SemanticModel, SemanticTools, Target

ONTO = "https://depot.example/onto#"
DATA = "https://depot.example/data#"
TERMS = "https://depot.example/terms#"
TOKEN = "Bearer depot"

world = World()
onto = world.get_ontology(ONTO)
with onto:

    class Battery(Thing):
        pass

    class Site(Thing):
        pass

    class charge(DataProperty, FunctionalProperty):
        range = [int]

    class kept_at(ObjectProperty):
        range = [Site]


class BatteryRef(SemanticModel, of=Battery):
    """a battery by its IRI"""


class SiteRef(SemanticModel, of=Site):
    """a site by its IRI"""


class Reading(BaseModel):
    """a reading of a battery's cells"""

    volts: float
    taken_on: date = Field(alias="takenOn")


class Stock(BaseModel):
    """a battery as the depot keeps it"""

    battery: BatteryRef
    charge: int
    site: SiteRef
    grade: Literal["A", "B"]
    tags: list[str] = Field(default_factory=list)
    reading: Reading | None = None


class Retired(BaseModel):
    battery: BatteryRef


class Tally(BaseModel):
    count: int


SITES = [SiteRef(id=f"{DATA}north", label="north yard"), SiteRef(id=f"{DATA}south", label="south yard")]

stock: dict[str, Stock] = {}
"""The depot's batteries by IRI, which the tests fill."""


def battery(name: str, charge: int = 80, *, site: int = 0, tags: tuple[str, ...] = (), reading: Reading | None = None) -> Stock:
    """A battery of the depot's data namespace named `name`, labelled after it."""
    ref = BatteryRef(id=DATA + name, label=f"battery {name}")
    return Stock(battery=ref, charge=charge, site=SITES[site], grade="A", tags=list(tags), reading=reading)


def keep(*batteries: Stock) -> None:
    """Replaces the depot's batteries with `batteries`."""
    stock.clear()
    stock.update({b.battery.id: b for b in batteries})


def stocked() -> list[Stock]:
    return list(stock.values())


def sites() -> list[SiteRef]:
    return list(SITES)


def token(authorization: Annotated[str | None, Header()] = None) -> None:
    if authorization != TOKEN:
        raise HTTPException(status_code=401, detail="the depot asks for its token")


app = FastAPI()
semantic = SemanticTools(app.mcp(), prefix="depot", namespace=TERMS, ontologies={"onto": onto})

SOURCES = [Entities(Stock, stocked, subject="battery", properties={"charge": charge, "site": kept_at}), Entities(SiteRef, sites)]

endpoint = semantic.sparql(app, SOURCES, row_limit=15, dependencies=[Depends(token)])
tight = semantic.sparql(app, SOURCES, path="/sparql/tight", timeout=0.05, dependencies=[Depends(token)])


@semantic.tool(destructive=True)
def retire(target: Target[BatteryRef]) -> Retired:  # type: ignore[valid-type]
    """takes a battery out of the depot"""
    stock.pop(target.id, None)
    return Retired(battery=BatteryRef(id=target.id))


@semantic.tool(read_only=True)
def tally() -> Tally:
    """counts the depot's batteries"""
    return Tally(count=len(stock))


@app.post("/batteries", status_code=201)
def add_battery(added: Stock) -> Stock:
    stock[added.battery.id] = added
    endpoint.invalidate()
    return added
