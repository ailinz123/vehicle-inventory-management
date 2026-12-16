"""Explicit, additive SQLite schema upgrades that preserve business records."""
from sqlalchemy import inspect


def upgrade_schema(connection):
    """Apply additive changes within the caller's existing writer transaction."""
    inspector = inspect(connection)
    if not inspector.has_table("vehicle"):
        return False
    if "sharing_scope" in {column["name"] for column in inspector.get_columns("vehicle")}:
        return False
    connection.exec_driver_sql(
        "ALTER TABLE vehicle ADD COLUMN sharing_scope VARCHAR(20) "
        "NOT NULL DEFAULT 'Regional' CHECK (sharing_scope IN ('Local', 'Regional'))"
    )
    return True


def upgrade_database(engine):
    """Add sharing scope to an existing vehicle table; return whether changed.

    Existing inventory retains its original Regional visibility. This function
    never seeds or resets data, and repeated execution leaves all values intact.
    """
    if engine.dialect.name != "sqlite":
        raise ValueError("This migration supports SQLite only.")
    with engine.connect() as connection:
        # Serialize schema inspection and alteration with concurrent writers.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            changed = upgrade_schema(connection)
            connection.commit()
            return changed
        except Exception:
            connection.rollback()
            raise
