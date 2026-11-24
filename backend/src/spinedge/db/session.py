"""Engine and session construction."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from spinedge.config import get_settings
from spinedge.db.base import Base


def get_engine(url: str | None = None, *, echo: bool = False) -> Engine:
    """Create an engine. SQLite connections get foreign-key enforcement turned on.

    Args:
        url: SQLAlchemy URL. Defaults to the configured database.
        echo: Log SQL statements.
    """
    url = url or get_settings().resolved_database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, echo=echo, connect_args=connect_args)
    if engine.dialect.name == "sqlite":
        _ensure_sqlite_dir(url)

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn: Any, _record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


def _ensure_sqlite_dir(url: str) -> None:
    """Create the parent folder of a file-based SQLite database if needed."""
    prefix = "sqlite:///"
    if url.startswith(prefix):
        path = url[len(prefix) :]
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a session factory bound to ``engine``."""
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_db(engine: Engine, *, reset: bool = False) -> None:
    """Create all tables (optionally dropping existing ones first)."""
    if reset:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
