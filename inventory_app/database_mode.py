"""Fail closed when a database is opened with the wrong backend clock mode."""
from sqlalchemy import inspect, text


class DatabaseModeError(RuntimeError):
    pass


def mode_name(demo_mode):
    return "Demo" if demo_mode else "Ordinary"


def require_database_mode(db, demo_mode):
    """Check inside the caller's snapshot/transaction, without any mutation."""
    connection = db.connection()
    if not inspect(connection).has_table("database_mode"):
        raise DatabaseModeError(
            "Database mode is not initialized. Run init-db in Demo Mode for an existing legacy database; "
            "Ordinary Mode requires a separate database.")
    stored = db.scalar(text("SELECT mode FROM database_mode WHERE id = 1"))
    if stored != mode_name(demo_mode):
        raise DatabaseModeError(
            f"Database mode mismatch: expected {mode_name(demo_mode)}, found {stored or 'uninitialized'}. "
            "Use a separate database for each mode; changing mode does not migrate or reset data.")


def validate_initialization_mode(connection, demo_mode):
    """Called under BEGIN IMMEDIATE before schema changes, backup, or seeding."""
    tables = set(inspect(connection).get_table_names())
    expected = mode_name(demo_mode)
    if "database_mode" in tables:
        stored = connection.execute(text("SELECT mode FROM database_mode WHERE id = 1")).scalar()
        if stored != expected:
            raise DatabaseModeError(
                f"Database mode mismatch: expected {expected}, found {stored or 'uninitialized'}. "
                "Select a different database; init-db and --reset cannot change its mode.")
    elif tables and not demo_mode:
        raise DatabaseModeError(
            "An unmarked existing database is legacy Demo data. Initialize it in Demo Mode without --reset. "
            "Ordinary Mode must use a separate empty database.")
