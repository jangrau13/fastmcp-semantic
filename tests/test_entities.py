"""Entity sources a SPARQL endpoint is refused over: a model that names no object, a field that maps to no fitting property, and
limits that leave a query no room."""

from typing import Any

import pytest
from fastapi import FastAPI
from pydantic import BaseModel, Field

from fastmcp_semantic import Entities
from fastmcp_semantic.errors import DeclarationError
from tests import depot
from tests.depot import BatteryRef, SiteRef


class Unnamed(BaseModel):
    battery: BatteryRef
    charge: int


class Listed(BaseModel):
    batteries: list[BatteryRef] = Field(default_factory=list)


class Counted(BaseModel):
    battery: BatteryRef
    charge: int
    site: SiteRef


def nothing() -> list[Any]:
    return []


def mounted(source: Entities[Any], timeout: float = 10.0, row_limit: int = 10_000) -> None:
    depot.semantic.sparql(FastAPI(), [source], timeout=timeout, row_limit=row_limit)


def test_a_model_that_names_no_subject_is_refused() -> None:
    with pytest.raises(DeclarationError, match="subject="):
        mounted(Entities(Unnamed, nothing))


def test_a_subject_holding_a_list_or_a_datatype_value_is_refused() -> None:
    with pytest.raises(DeclarationError, match="single object"):
        mounted(Entities(Listed, nothing, subject="batteries"))
    with pytest.raises(DeclarationError, match="single object"):
        mounted(Entities(Unnamed, nothing, subject="charge"))


def test_a_mapped_field_the_model_lacks_is_refused() -> None:
    with pytest.raises(DeclarationError, match="weight"):
        mounted(Entities(Unnamed, nothing, subject="battery", properties={"weight": depot.charge}))


def test_a_field_mapped_to_a_property_of_the_other_kind_is_refused() -> None:
    with pytest.raises(DeclarationError, match="data property"):
        mounted(Entities(Counted, nothing, subject="battery", properties={"charge": depot.kept_at}))
    with pytest.raises(DeclarationError, match="object property"):
        mounted(Entities(Counted, nothing, subject="battery", properties={"site": depot.charge}))


def test_the_subject_maps_to_no_property() -> None:
    with pytest.raises(DeclarationError, match="maps to no property"):
        mounted(Entities(Unnamed, nothing, subject="battery", properties={"battery": depot.kept_at}))


def test_a_bound_model_names_no_subject_and_maps_no_field() -> None:
    with pytest.raises(DeclarationError, match="bound model"):
        mounted(Entities(SiteRef, nothing, subject="id"))


def test_limits_that_leave_a_query_no_room_are_refused() -> None:
    with pytest.raises(DeclarationError, match="timeout"):
        mounted(Entities(SiteRef, nothing), timeout=0)
    with pytest.raises(DeclarationError, match="row_limit"):
        mounted(Entities(SiteRef, nothing), row_limit=0)
