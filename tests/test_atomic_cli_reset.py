"""CLI uses the same transactional scenario replacement as the HTTP service."""
import sqlite3
from contextlib import closing

import pytest
from sqlalchemy import inspect

from inventory_app import create_app
from inventory_app.seed import initialize_database


def snapshot(engine):
    with engine.connect() as db:
        return {t: db.exec_driver_sql(f'SELECT * FROM "{t}"').all()
                for t in sorted(inspect(db).get_table_names())}


@pytest.mark.parametrize("dataset", ["controlled", "general"])
def test_cli_reseed_failure_preserves_all_data_clock_generation_mode_and_backup(tmp_path, monkeypatch, dataset):
    import inventory_app.seed as seed
    path = tmp_path / "reset.sqlite"
    app = create_app({"TESTING": True, "DEMO_MODE": True, "DATABASE_URL": f"sqlite:///{path}"})
    engine = app.extensions["db_engine"]
    try:
        initialize_database(engine, dataset=dataset)
        with engine.begin() as db:
            db.exec_driver_sql("UPDATE demo_state SET current_time = '2026-12-09 13:14:15.123456'")
            db.exec_driver_sql("UPDATE vehicle SET final_sale_price_minor=12345600 WHERE vin=(SELECT min(vin) FROM vehicle)")
        before = snapshot(engine)
        original = seed.seed_dataset
        def fail(session, selection):
            original(session, selection)
            session.flush()
            raise RuntimeError("injected failure after complete reseed")
        with monkeypatch.context() as patch:
            patch.setattr(seed, "seed_dataset", fail)
            result = app.test_cli_runner().invoke(args=["init-db", "--reset", "--dataset", "general"])
        assert result.exit_code != 0 and "rolled back" in result.output
        assert snapshot(engine) == before
        assert app.test_client().get("/accounts").status_code == 200
        backups = list(tmp_path.glob("*.backup-*.sqlite"))
        assert len(backups) == 1 and str(backups[0]) in result.output
        with closing(sqlite3.connect(backups[0])) as db:
            assert {t: db.execute(f'SELECT * FROM "{t}"').fetchall() for t in before} == before
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        # Retry through the actual CLI; mode stays bound, generation changes once.
        result = app.test_cli_runner().invoke(args=["init-db", "--reset", "--dataset", "general"])
        assert result.exit_code == 0, result.output
        after = snapshot(engine)
        assert len(after["vehicle"]) == 120
        assert after["database_mode"] == before["database_mode"]
        assert after["demo_state"][0][3] != before["demo_state"][0][3]
        with engine.connect() as db:
            assert db.exec_driver_sql("PRAGMA foreign_key_check").all() == []
    finally:
        engine.dispose()
