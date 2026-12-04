"""Alembic uses only an explicitly configured PostgreSQL URL."""
from alembic import context

from app.adapters.storage.postgres import Database

if context.is_offline_mode():
    raise RuntimeError("Offline SQL generation is not supported; use the reviewed baseline SQL.")

db = Database.from_env()
try:
    with db.engine.connect() as connection:
        context.configure(connection=connection, transactional_ddl=True)
        with context.begin_transaction():
            context.run_migrations()
finally:
    db.close()
