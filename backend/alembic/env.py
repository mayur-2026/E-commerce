from logging.config import fileConfig
import re

from alembic import context
from sqlalchemy import engine_from_config, pool, text

from app.core.config import get_settings
from app.db.base import Base
import app.models  # noqa: F401  # ensure all models are registered on Base.metadata

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL.replace("%", "%%"))

target_metadata = Base.metadata


def _validated_schema(raw: str) -> str | None:
    cleaned = raw.strip()
    if not cleaned:
        return None
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", cleaned):
        raise ValueError(f"Invalid DB_SCHEMA identifier: {cleaned!r}")
    return cleaned


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url") or settings.DATABASE_URL
    is_sqlite = url.startswith("sqlite")
    schema_name = None if is_sqlite else _validated_schema(settings.DB_SCHEMA)

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=is_sqlite,
        version_table_schema=schema_name,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = config.get_main_option("sqlalchemy.url") or settings.DATABASE_URL
    is_sqlite = url.startswith("sqlite")
    schema_name = None if is_sqlite else _validated_schema(settings.DB_SCHEMA)

    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        if schema_name:
            connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema_name}"'))
            connection.commit()
            connection = connection.execution_options(
                schema_translate_map={None: schema_name}
            )

        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=is_sqlite,
            version_table_schema=schema_name,
        )

        with context.begin_transaction():
            if schema_name:
                connection.execute(text(f'SET LOCAL search_path TO "{schema_name}"'))
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
