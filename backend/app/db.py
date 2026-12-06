"""Datenbank-Engine, Sessions und Initialisierung."""

from collections.abc import Iterator
from pathlib import Path

from fastapi import Request
from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from . import models  # noqa: F401  (registriert alle Tabellen)
from .seed import seed_categories


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False})

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

    return engine


# Spalten, die nach der ersten produktiven Version dazukamen. create_all legt
# nur neue Tabellen an; bis Alembic kommt (ROADMAP), ergänzt init_db fehlende
# Spalten hier per ALTER TABLE ... ADD COLUMN.
ADDED_COLUMNS: dict[str, dict[str, str]] = {
    "recipe": {"price_level": "INTEGER NOT NULL DEFAULT 2"},
    "shopping_item": {"synced_quantity": "FLOAT"},
}


def _add_missing_columns(engine: Engine) -> None:
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, columns in ADDED_COLUMNS.items():
            existing = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                    if (table, name) == ("shopping_item", "synced_quantity"):
                        # bereits gesendete Einträge gelten als "so gesendet"
                        conn.execute(
                            text(
                                "UPDATE shopping_item SET synced_quantity = quantity "
                                "WHERE synced_at IS NOT NULL"
                            )
                        )


def init_db(engine: Engine) -> None:
    SQLModel.metadata.create_all(engine)
    _add_missing_columns(engine)
    with Session(engine) as session:
        seed_categories(session)
        session.commit()


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session
