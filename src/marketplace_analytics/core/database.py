"""Connection to the database and the two kinds of sessions: for reading and for writing."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

_MIGRATIONS = Path(__file__).parent.parent / "migrations"
_WRITE_OPTION = "begin_immediate"


def _configure_sqlite(engine: Engine) -> None:
    """Make SQLite check foreign keys and give correct transactions.

    The driver starts transactions lazily by default, which breaks savepoints. Here the driver's own logic is
    switched off and `BEGIN` is sent explicitly. A writing transaction starts with `BEGIN IMMEDIATE`: it takes the
    write lock at once, so two simultaneous sales cannot both see the same last item in stock.
    """

    @event.listens_for(engine, "connect")
    def on_connect(dbapi_connection: Any, _record: Any) -> None:
        dbapi_connection.isolation_level = None
        dbapi_connection.execute("PRAGMA foreign_keys = ON")
        dbapi_connection.execute("PRAGMA journal_mode = WAL")

    @event.listens_for(engine, "begin")
    def on_begin(connection: Connection) -> None:
        immediate = connection.get_execution_options().get(_WRITE_OPTION, False)
        connection.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")


class Database:
    """The connection pool. One instance lives as long as the application.

    Attributes:
        engine: The pool of connections.
    """

    def __init__(self, url: str) -> None:
        """Prepare the pool.

        Args:
            url: Address of the database in the SQLAlchemy format.
        """
        parsed = make_url(url)
        if parsed.get_backend_name() == "sqlite" and parsed.database:
            Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(parsed)
        if self.engine.dialect.name == "sqlite":
            _configure_sqlite(self.engine)
        self._write_engine = self.engine.execution_options(**{_WRITE_OPTION: True})

    @contextmanager
    def read(self) -> Iterator[Session]:
        """Open a session for reading."""
        with Session(self.engine) as session:
            yield session

    @contextmanager
    def write(self) -> Iterator[Session]:
        """Open a session for changes: commits at the end of the block, rolls everything back on an error."""
        with Session(self._write_engine, expire_on_commit=False) as session, session.begin():
            yield session

    def migrate(self) -> None:
        """Bring the schema to the latest version."""
        config = Config()
        config.set_main_option("script_location", str(_MIGRATIONS))
        with self._write_engine.begin() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")

    def dispose(self) -> None:
        """Close all connections."""
        self.engine.dispose()
