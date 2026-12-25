"""Small, idempotent schema migration for existing SQLite/PostgreSQL databases.

Run with: python -m app.database.migrations
"""

from sqlalchemy import Engine, inspect, text

from app.database.base import Base
from app.database import models  # noqa: F401 - register ORM tables
from app.database.session import engine


ADDITIONAL_COLUMNS = {
    "provider_name": "VARCHAR(50) NULL",
    "model_name": "VARCHAR(100) NULL",
    "prompt_version": "VARCHAR(30) NOT NULL DEFAULT '1.0'",
    "ruleset_version": "VARCHAR(30) NOT NULL DEFAULT '1.0'",
}


def migrate_database(target_engine: Engine) -> list[str]:
    """Create missing tables and add missing evaluation metadata columns."""
    Base.metadata.create_all(bind=target_engine)

    if "lead_evaluations" not in inspect(target_engine).get_table_names():
        raise RuntimeError("lead_evaluations table was not created.")

    existing_columns = {
        column["name"]
        for column in inspect(target_engine).get_columns("lead_evaluations")
    }
    added_columns = []

    with target_engine.begin() as connection:
        for column_name, definition in ADDITIONAL_COLUMNS.items():
            if column_name not in existing_columns:
                connection.execute(
                    text(
                        "ALTER TABLE lead_evaluations "
                        f"ADD COLUMN {column_name} {definition}"
                    )
                )
                added_columns.append(column_name)

    return added_columns


def main() -> None:
    added = migrate_database(engine)
    if added:
        print("Database migration completed. Added columns: " + ", ".join(added))
    else:
        print("Database schema is already up to date. No changes made.")


if __name__ == "__main__":
    main()
