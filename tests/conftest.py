from collections.abc import Iterator

import pytest
from starlette.testclient import TestClient

from examples import garage
from tests import depot


@pytest.fixture(scope="session")
def garage_client() -> Iterator[TestClient]:
    """The garage app, served in process with its lifespan running."""
    with TestClient(garage.app, base_url="http://localhost") as client:
        yield client


@pytest.fixture(scope="session")
def depot_client() -> Iterator[TestClient]:
    """The depot app, served in process with its lifespan running."""
    with TestClient(depot.app, base_url="http://localhost") as client:
        yield client
