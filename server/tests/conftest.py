from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from server.main import create_app


@pytest.fixture
def database():
    name = "test_" + uuid4().hex
    with psycopg.connect("postgresql://postgres@db/postgres", autocommit=True) as conn:
        conn.execute(f"CREATE DATABASE {name}")
        try:
            yield "postgresql://postgres@db/" + name
        finally:
            conn.execute(f"DROP DATABASE {name}")


@pytest.fixture
def empty(database):
    with TestClient(
        create_app(database), headers={"origin": "http://testserver"}
    ) as client:
        yield client


@pytest.fixture
def client(empty, database):
    from server.demo import seed

    seed(database)
    seed(database)
    return empty
