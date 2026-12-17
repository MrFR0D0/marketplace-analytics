"""Command that starts the application."""

import argparse
import sys
from pathlib import Path

import uvicorn
from sqlalchemy.engine import make_url

from marketplace_analytics.core.settings import Settings


def _reset(settings: Settings) -> None:
    """Delete the local database file; the application creates it again at the start."""
    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite" or not url.database:
        sys.exit("--reset работает только с локальной базой SQLite.")
    for suffix in ("", "-wal", "-shm"):
        Path(url.database + suffix).unlink(missing_ok=True)


def main() -> None:
    """Start the server; the schema and the demo data are created by the application itself."""
    parser = argparse.ArgumentParser(description="Управленческая аналитика маркетплейсов")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reset", action="store_true", help="вернуть исходные тестовые данные")
    arguments = parser.parse_args()
    if arguments.reset:
        _reset(Settings())
    uvicorn.run("marketplace_analytics.app:create_app", factory=True, host=arguments.host, port=arguments.port)
