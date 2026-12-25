from sqlalchemy import create_engine, inspect, text

from app.database.migrations import migrate_database


def test_migration_adds_missing_metadata_columns_and_is_idempotent():
    test_engine = create_engine("sqlite:///:memory:")
    try:
        with test_engine.begin() as connection:
            connection.execute(
                text(
                    """
                    CREATE TABLE lead_evaluations (
                        id INTEGER PRIMARY KEY,
                        original_input JSON,
                        ai_evaluation JSON,
                        final_score FLOAT,
                        label VARCHAR(50),
                        coverage FLOAT,
                        manual_review_required BOOLEAN NOT NULL DEFAULT 0,
                        evaluation_status VARCHAR(30) NOT NULL DEFAULT 'pending',
                        created_at DATETIME
                    )
                    """
                )
            )

        added = migrate_database(test_engine)

        assert set(added) == {
            "provider_name",
            "model_name",
            "prompt_version",
            "ruleset_version",
        }

        columns = {
            column["name"]
            for column in inspect(test_engine).get_columns("lead_evaluations")
        }
        assert {
            "provider_name",
            "model_name",
            "prompt_version",
            "ruleset_version",
        }.issubset(columns)

        assert migrate_database(test_engine) == []
    finally:
        test_engine.dispose()
