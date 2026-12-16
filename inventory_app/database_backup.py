"""Verified SQLite snapshots before explicit CLI scenario replacement."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from uuid import uuid4


def backup_database(engine):
    """Return the backup path, or None for a new/in-memory database.

    SQLite's backup API also includes committed data in a WAL. Errors propagate
    so callers cannot proceed with a destructive reset after backup failure.
    """
    if engine.dialect.name != "sqlite":
        raise ValueError("Demo backups support SQLite only.")
    database = engine.url.database
    if not database or database == ":memory:":
        return None
    source_path = Path(database).resolve()
    if not source_path.exists():
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup_path = source_path.with_name(
        f"{source_path.stem}.backup-{stamp}-{uuid4().hex[:8]}.sqlite")
    # Reserve a new filename rather than overwriting any earlier snapshot.
    with backup_path.open("xb"):
        pass
    # Connection context managers commit/roll back but do not close SQLite
    # connections. Nested closing scopes also release the source if opening
    # the destination fails.
    with closing(sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(backup_path)) as target, target:
            source.backup(target)
            if target.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError("SQLite backup integrity verification failed.")
            if target.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError("SQLite backup contains foreign key violations.")
    return backup_path
