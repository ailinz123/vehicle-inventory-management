"""Backup handles are released deterministically, including failure paths."""
from contextlib import closing
import sqlite3

import pytest
from sqlalchemy import create_engine

from inventory_app.database_backup import backup_database


@pytest.mark.parametrize("failure", [None, "backup", "integrity", "foreign_key", "target_connect"])
def test_backup_closes_every_opened_connection(tmp_path, monkeypatch, failure):
    source_path = tmp_path / "source.sqlite"
    with closing(sqlite3.connect(source_path)) as source, source:
        source.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT)")
        source.execute("INSERT INTO sample VALUES (1, 'preserved')")

    real_connect = sqlite3.connect
    opened = []

    class TrackedConnection(sqlite3.Connection):
        close_calls = 0

        def close(self):
            self.close_calls += 1
            super().close()

        def backup(self, target, *args, **kwargs):
            if failure == "backup":
                raise sqlite3.OperationalError("injected backup failure")
            return super().backup(target, *args, **kwargs)

        def execute(self, sql, *args, **kwargs):
            if failure == "integrity" and sql == "PRAGMA integrity_check":
                return super().execute("SELECT 'injected integrity failure'")
            if failure == "foreign_key" and sql == "PRAGMA foreign_key_check":
                return super().execute("SELECT 'sample', 1, 'missing_parent', 0")
            return super().execute(sql, *args, **kwargs)

    def tracked_connect(*args, **kwargs):
        if failure == "target_connect" and opened:
            raise sqlite3.OperationalError("injected target connection failure")
        connection = real_connect(*args, **kwargs, factory=TrackedConnection)
        opened.append(connection)
        return connection

    monkeypatch.setattr("inventory_app.database_backup.sqlite3.connect", tracked_connect)
    engine = create_engine(f"sqlite:///{source_path}")
    try:
        if failure:
            with pytest.raises((sqlite3.OperationalError, RuntimeError)):
                backup_database(engine)
        else:
            backup_path = backup_database(engine)
            with closing(real_connect(backup_path)) as saved:
                assert saved.execute("SELECT * FROM sample").fetchall() == [(1, "preserved")]
        assert len(opened) == (1 if failure == "target_connect" else 2)
        for connection in opened:
            assert connection.close_calls == 1
            with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
                connection.execute("SELECT 1")

        # Renaming immediately is an additional Windows handle-release check.
        backups = list(tmp_path.glob("source.backup-*.sqlite"))
        assert len(backups) == 1
        for path in (source_path, backups[0]):
            renamed = path.with_suffix(".moved")
            path.rename(renamed)
            renamed.rename(path)
        with closing(real_connect(source_path)) as original:
            assert original.execute("SELECT * FROM sample").fetchall() == [(1, "preserved")]
    finally:
        engine.dispose()
