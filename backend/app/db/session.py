from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings


def _configure_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_db_engine(
    database_url: str | None = None,
    db_schema: str | None = None,
) -> Engine:
    settings = get_settings()
    url = database_url or settings.DATABASE_URL
    is_sqlite = url.startswith("sqlite")
    schema_name = (db_schema if db_schema is not None else settings.DB_SCHEMA).strip()

    connect_args = {"check_same_thread": False} if is_sqlite else {"connect_timeout": 10}
    execution_options = (
        {"schema_translate_map": {None: schema_name}}
        if (not is_sqlite and schema_name)
        else {}
    )

    engine = create_engine(
        url,
        connect_args=connect_args,
        execution_options=execution_options,
        pool_pre_ping=not is_sqlite,
    )
    if is_sqlite:
        event.listen(engine, "connect", _configure_sqlite_pragmas)
    return engine


engine = create_db_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
