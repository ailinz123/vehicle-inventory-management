"""Scenario selection never replaces data implicitly; resets require a backup."""
import sqlite3

from inventory_app import create_app
from inventory_app.database_backup import backup_database


def make_app(path):
    return create_app({"TESTING": True, "DEMO_MODE": True,
                       "DATABASE_URL": f"sqlite:///{path}"})


def snapshot(path):
    with sqlite3.connect(path) as db:
        return list(db.iterdump())


def test_cli_default_and_dataset_selection_preserve_existing_records(tmp_path):
    path = tmp_path / "demo.sqlite"
    app = make_app(path)
    try:
        runner = app.test_cli_runner()
        assert runner.invoke(args=["init-db"]).exit_code == 0
        before = snapshot(path)
        result = runner.invoke(args=["init-db", "--dataset", "general"])
        assert result.exit_code == 0, result.output
        assert "existing data preserved" in result.output
        assert snapshot(path) == before
        assert not list(tmp_path.glob("*.backup-*.sqlite"))
        restarted = make_app(path)
        assert snapshot(path) == before
        restarted.extensions["db_engine"].dispose()
        invalid = runner.invoke(args=["init-db", "--reset", "--dataset", "unknown"])
        assert invalid.exit_code != 0
        assert snapshot(path) == before
    finally:
        app.extensions["db_engine"].dispose()


def test_reset_backs_up_every_existing_table_and_keeps_previous_backups(tmp_path):
    path = tmp_path / "demo.sqlite"
    app = make_app(path)
    try:
        runner = app.test_cli_runner()
        assert runner.invoke(args=["init-db"]).exit_code == 0
        with sqlite3.connect(path) as db:
            db.execute("UPDATE vehicle SET final_sale_price_minor = 12345600 WHERE vin = 'DEMO0000000000001'")
        before = snapshot(path)
        result = runner.invoke(args=["init-db", "--reset", "--dataset", "general"])
        assert result.exit_code == 0, result.output
        backups = list(tmp_path.glob("*.backup-*.sqlite"))
        assert len(backups) == 1
        assert str(backups[0]) in result.output
        assert snapshot(backups[0]) == before
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT count(*) FROM vehicle").fetchone()[0] == 120
        general = snapshot(path)
        restarted = make_app(path)
        assert snapshot(path) == general
        restarted.extensions["db_engine"].dispose()
        result = runner.invoke(args=["init-db", "--reset", "--dataset", "controlled"])
        assert result.exit_code == 0, result.output
        new_backup = (set(tmp_path.glob("*.backup-*.sqlite")) - set(backups)).pop()
        assert snapshot(new_backup) == general
        assert snapshot(backups[0]) == before
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT count(*) FROM vehicle").fetchone()[0] == 8
    finally:
        app.extensions["db_engine"].dispose()


def test_backup_failure_and_ordinary_mode_cannot_reset(tmp_path, monkeypatch):
    path = tmp_path / "demo.sqlite"
    app = make_app(path)
    try:
        runner = app.test_cli_runner()
        assert runner.invoke(args=["init-db"]).exit_code == 0
        before = snapshot(path)

        def fail(_engine):
            raise OSError("backup destination unavailable")

        monkeypatch.setattr("inventory_app.backup_database", fail)
        result = runner.invoke(args=["init-db", "--reset", "--dataset", "general"])
        assert result.exit_code != 0
        assert "Backup failed; database was not reset" in result.output
        assert snapshot(path) == before
        app.config["DEMO_MODE"] = False
        result = runner.invoke(args=["init-db", "--reset", "--dataset", "general"])
        assert result.exit_code != 0
        assert "only in Demo Mode" in result.output
        assert snapshot(path) == before
    finally:
        app.extensions["db_engine"].dispose()


def test_backup_includes_committed_wal_records(tmp_path):
    path = tmp_path / "wal.sqlite"
    app = make_app(path)
    try:
        with sqlite3.connect(path) as db:
            assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
            db.execute("CREATE TABLE example (id INTEGER PRIMARY KEY, value TEXT)")
            db.execute("INSERT INTO example VALUES (1, 'committed in WAL')")
            db.commit()
            backup = backup_database(app.extensions["db_engine"])
            with sqlite3.connect(backup) as saved:
                assert saved.execute("SELECT * FROM example").fetchall() == [(1, "committed in WAL")]
    finally:
        app.extensions["db_engine"].dispose()
