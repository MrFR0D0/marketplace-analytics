"""The application: puts the modules together."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import configure_mappers

from marketplace_analytics.core.database import Database
from marketplace_analytics.core.settings import Settings
from marketplace_analytics.demo import load_demo_data
from marketplace_analytics.web import routes

_STATIC = Path(__file__).parent / "web" / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the application.

    Args:
        settings: Settings to use instead of the ones from the environment; tests pass their own.

    Returns:
        An application that prepares its database when it starts.
    """
    settings = settings or Settings()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    configure_mappers()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(settings.database_url)
        database.migrate()
        if settings.load_demo_data:
            with database.write() as session:
                load_demo_data(session)
        app.state.database = database
        yield
        database.dispose()

    app = FastAPI(title="Аналитика маркетплейсов", lifespan=lifespan)
    app.state.settings = settings
    app.mount("/static", StaticFiles(directory=_STATIC), name="static")
    app.include_router(routes.router)
    app.include_router(routes.api)
    return app
