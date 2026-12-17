"""Alembic environment: the connection comes from the application, or from the settings for the `alembic` command."""

from alembic import context

import marketplace_analytics.integrations.models
import marketplace_analytics.inventory.models  # noqa: F401  # registers the tables in the metadata
from marketplace_analytics.core.database import Database
from marketplace_analytics.core.orm import Base
from marketplace_analytics.core.settings import Settings

connection = context.config.attributes.get("connection")
database = None
if connection is None:
    database = Database(Settings().database_url)
    connection = database.engine.connect()

context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
with context.begin_transaction():
    context.run_migrations()

if database is not None:
    connection.commit()
    connection.close()
    database.dispose()
