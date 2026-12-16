"""Mode identity survives restart/reset and cannot be bypassed by an explicit URL."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy import inspect

from inventory_app import create_app
from inventory_app.database_mode import DatabaseModeError
from inventory_app.demo import advance_clock, reset_scenario
from inventory_app.models import DatabaseMode, DemoState
from inventory_app.orders import submit_order
from inventory_app.reservations import reserve
from inventory_app.seed import initialize_database


def app_at(path, demo=True):
    return create_app({"TESTING": True, "SECRET_KEY": "mode-tests", "DEMO_MODE": demo,
                       "DATABASE_URL": f"sqlite:///{path}"})


def snapshot(engine, exclude=()):
    with engine.connect() as db:
        return {table: db.exec_driver_sql(f'SELECT * FROM "{table}"').all()
                for table in sorted(inspect(db).get_table_names()) if table not in exclude}


def test_default_database_paths_are_separate_without_creating_files(monkeypatch):
    monkeypatch.delenv("INVENTORY_DATABASE_URL", raising=False)
    demo = create_app({"TESTING": True, "DEMO_MODE": True})
    ordinary = create_app({"TESTING": True, "DEMO_MODE": False})
    try:
        assert demo.extensions["db_engine"].url.database.endswith("inventory.sqlite")
        assert ordinary.extensions["db_engine"].url.database.endswith("inventory-ordinary.sqlite")
        assert demo.config["DATABASE_URL"] != ordinary.config["DATABASE_URL"]
    finally:
        demo.extensions["db_engine"].dispose()
        ordinary.extensions["db_engine"].dispose()


@pytest.mark.parametrize("demo", [True, False])
def test_explicit_same_path_rejects_opposite_mode_reads_writes_and_initialization(tmp_path, demo):
    path = tmp_path / "bound.sqlite"
    owner, wrong = app_at(path, demo), app_at(path, not demo)
    engine = owner.extensions["db_engine"]
    try:
        initialize_database(engine, demo_mode=demo)
        before = snapshot(engine)
        client = wrong.test_client()
        for method, url in (("get", "/accounts"), ("get", "/inventory"),
                            ("post", "/customer/orders"), ("post", "/demo/reset")):
            response = getattr(client, method)(url)
            assert response.status_code == 503
            assert "Database mode mismatch" in response.text
        for args in (["init-db"], ["init-db", "--reset"]):
            result = wrong.test_cli_runner().invoke(args=args)
            assert result.exit_code != 0
        with pytest.raises(DatabaseModeError):
            wrong.extensions["clock"].now()
        with pytest.raises(DatabaseModeError):
            reserve(engine, wrong.extensions["clock"], 2, "DEMO0000000000006")
        with pytest.raises(DatabaseModeError):
            submit_order(engine, wrong.extensions["clock"], 1, "DEMO-RESERVED-0002")
        assert snapshot(engine) == before
        assert not list(tmp_path.glob("*.backup-*.sqlite"))
        restarted = app_at(path, demo)
        try:
            assert restarted.test_client().get("/accounts").status_code == 200
            assert snapshot(engine) == before
        finally:
            restarted.extensions["db_engine"].dispose()
    finally:
        engine.dispose()
        wrong.extensions["db_engine"].dispose()


def test_ordinary_database_rejects_demo_services_even_with_forged_demo_flag(tmp_path):
    app = app_at(tmp_path / "ordinary.sqlite", False)
    engine = app.extensions["db_engine"]
    try:
        initialize_database(engine, demo_mode=False)
        with app.extensions["db_session_factory"]() as db:
            generation = db.get(DemoState, 1).generation
        before = snapshot(engine)
        with pytest.raises(DatabaseModeError):
            advance_clock(engine, True, "customer", 1, generation)
        with pytest.raises(DatabaseModeError):
            reset_scenario(engine, True, "customer", 1, generation, "general", "RESET")
        client = app.test_client()
        for path in ("/demo", "/demo/reset"):
            assert client.get(path).status_code == 403
        for path in ("/demo/advance", "/demo/reset"):
            assert client.post(path).status_code == 403
        assert snapshot(engine) == before
    finally:
        engine.dispose()


def test_legacy_demo_migration_preserves_every_old_row_and_is_idempotent(tmp_path, monkeypatch):
    import inventory_app.seed as seed
    path = tmp_path / "legacy.sqlite"
    demo, ordinary = app_at(path), app_at(path, False)
    engine = demo.extensions["db_engine"]
    try:
        initialize_database(engine, dataset="general")
        with engine.begin() as db:
            db.exec_driver_sql("DROP TABLE database_mode")
            db.exec_driver_sql("UPDATE demo_state SET current_time = '2026-12-09 09:01:02.123456'")
        before = snapshot(engine)
        assert demo.test_client().get("/accounts").status_code == 503
        assert ordinary.test_cli_runner().invoke(args=["init-db"]).exit_code != 0
        assert snapshot(engine) == before
        def never_seed(*args):
            raise AssertionError("A compatibility upgrade must not reseed")
        monkeypatch.setattr(seed, "seed_dataset", never_seed)
        for _ in range(2):
            result = demo.test_cli_runner().invoke(args=["init-db"])
            assert result.exit_code == 0, result.output
            assert snapshot(engine, exclude=("database_mode",)) == before
        with demo.extensions["db_session_factory"]() as db:
            assert db.get(DatabaseMode, 1).mode == "Demo"
        assert demo.test_client().get("/accounts").status_code == 200
        assert not list(tmp_path.glob("*.backup-*.sqlite"))
    finally:
        engine.dispose()
        ordinary.extensions["db_engine"].dispose()


def test_migration_failure_rolls_back_added_schema(tmp_path, monkeypatch):
    import inventory_app.seed as seed
    app = app_at(tmp_path / "legacy.sqlite")
    engine = app.extensions["db_engine"]
    try:
        initialize_database(engine)
        with engine.begin() as db:
            db.exec_driver_sql("DROP TABLE database_mode")
        before = snapshot(engine)
        def fail(_connection):
            raise RuntimeError("injected migration failure")
        monkeypatch.setattr(seed, "upgrade_schema", fail)
        result = app.test_cli_runner().invoke(args=["init-db"])
        assert result.exit_code != 0
        assert snapshot(engine) == before
    finally:
        engine.dispose()


def test_opposite_mode_initializers_race_without_rebinding(tmp_path):
    path = tmp_path / "race.sqlite"
    apps = [app_at(path, mode) for mode in (True, False)]
    barrier = Barrier(2)
    def initialize(index):
        barrier.wait()
        try:
            initialize_database(apps[index].extensions["db_engine"], demo_mode=index == 0)
            return True
        except DatabaseModeError:
            return False
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(initialize, (0, 1)))
        assert sum(results) == 1
        with apps[0].extensions["db_session_factory"]() as db:
            assert db.get(DatabaseMode, 1).mode == ("Demo" if results[0] else "Ordinary")
        assert len(snapshot(apps[0].extensions["db_engine"])["vehicle"]) == 8
    finally:
        for app in apps:
            app.extensions["db_engine"].dispose()
