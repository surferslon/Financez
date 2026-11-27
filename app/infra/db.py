"""The database connection. The schema is the one which was created by Django."""

from contextlib import contextmanager
from decimal import Decimal
from importlib import import_module

from sqlalchemy import Numeric, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session
from sqlalchemy.types import TypeDecorator

MODEL_MODULES = (
    "domains.users.models",
    "domains.currencies.models",
    "domains.accounts.models",
    "domains.entries.models",
)

_engine = None


class Base(DeclarativeBase):
    pass


class Money(TypeDecorator):
    """A decimal with three places. SQLite stores it as a number."""

    impl = Numeric(15, 3, asdecimal=False)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else float(value)

    def process_result_value(self, value, dialect):
        return None if value is None else Decimal(str(value)).quantize(Decimal("0.001"))


def _enable_foreign_keys(connection, _record):
    connection.execute("PRAGMA foreign_keys = ON")


def configure(path):
    """Use the SQLite database at `path`. Missing tables are created."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = create_engine(f"sqlite:///{path}")
    event.listen(_engine, "connect", _enable_foreign_keys)
    for module in MODEL_MODULES:
        import_module(module)
    Base.metadata.create_all(_engine)


@contextmanager
def session():
    """A transaction: committed at the end, rolled back on errors."""
    if _engine is None:
        raise RuntimeError("The database is not configured")
    with Session(_engine) as db_session, db_session.begin():
        yield db_session
