"""Shared fixtures: every test gets its own database, built by the real migrations."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from marketplace_analytics.app import create_app
from marketplace_analytics.core.database import Database
from marketplace_analytics.core.settings import Settings
from marketplace_analytics.demo import load_demo_data


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    """Give a database with the data of the assignment."""
    database = Database(f"sqlite:///{tmp_path / 'test.db'}")
    database.migrate()
    with database.write() as session:
        load_demo_data(session)
    yield database
    database.dispose()


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    """Give a client of the whole application with the data of the assignment."""
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'web.db'}", load_demo_data=True)
    with TestClient(create_app(settings), follow_redirects=False) as client:
        yield client
