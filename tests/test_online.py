"""Cloud-only startup and HTTP flows, using disposable databases outside the repo."""
import base64
import secrets
from pathlib import Path

import pytest
from sqlalchemy import func, select

from inventory_app import create_app
from inventory_app.models import DemoState, InternalUser, Reservation, SalesOrder, Vehicle, WaitlistEntry
from inventory_app.online import create_online_app


@pytest.fixture
def credentials(monkeypatch):
    password = secrets.token_urlsafe(24)
    monkeypatch.setenv("INVENTORY_DEMO_PASSWORD", password)
    monkeypatch.setenv("INVENTORY_SECRET_KEY", secrets.token_urlsafe(48))
    return {"Authorization": "Basic " + base64.b64encode(f"demo:{password}".encode()).decode()}


@pytest.fixture
def app(tmp_path, credentials):
    application = create_online_app(data_directory=tmp_path / "cloud")
    application.config["TESTING"] = True
    yield application
    application.extensions["db_engine"].dispose()


def form(client):
    client.get("/accounts", base_url="https://localhost")
    with client.session_transaction() as state:
        return {"csrf_token": state["csrf"], "generation": state["generation"]}


def post(client, path, **data):
    return client.post(path, data={**form(client), **data}, base_url="https://localhost")


def login(client, account):
    assert post(client, "/accounts", account=account).status_code == 302


def test_startup_preserves_changes_and_recreates_lost_storage(tmp_path, credentials, monkeypatch):
    # Local environment overrides must never select the online database or mode.
    local_path = tmp_path / "local.sqlite"
    monkeypatch.setenv("INVENTORY_DATABASE_URL", f"sqlite:///{local_path}")
    monkeypatch.setenv("INVENTORY_DEMO_MODE", "false")
    directory = tmp_path / "cloud"
    first = create_online_app(data_directory=directory)
    with first.extensions["db_session_factory"]() as db, db.begin():
        state = db.get(DemoState, 1)
        assert state.dataset == "general"
        generation = state.generation
        assert db.scalar(select(func.count()).select_from(Vehicle)) == 120
        db.get(InternalUser, 1).display_name = "Preserved modification"
    first.extensions["db_engine"].dispose()
    second = create_online_app(data_directory=directory)
    with second.extensions["db_session_factory"]() as db:
        assert db.get(DemoState, 1).generation == generation
        assert db.get(InternalUser, 1).display_name == "Preserved modification"
    second.extensions["db_engine"].dispose()
    (directory / "online.sqlite").unlink()
    third = create_online_app(data_directory=directory)
    with third.extensions["db_session_factory"]() as db:
        assert db.get(DemoState, 1).generation != generation
        assert db.scalar(select(func.count()).select_from(Vehicle)) == 120
    third.extensions["db_engine"].dispose()
    assert not local_path.exists()


@pytest.mark.parametrize("name", ["INVENTORY_DEMO_PASSWORD", "INVENTORY_SECRET_KEY"])
def test_missing_credentials_fail_before_database_creation(tmp_path, credentials, monkeypatch, name):
    monkeypatch.delenv(name)
    with pytest.raises(RuntimeError, match="environment variables"):
        create_online_app(data_directory=tmp_path / "cloud")
    assert not (tmp_path / "cloud").exists()


def test_corrupt_database_is_not_replaced(tmp_path, credentials):
    path = tmp_path / "online.sqlite"
    path.write_bytes(b"not a valid sqlite database")
    with pytest.raises(Exception):
        create_online_app(data_directory=tmp_path)
    assert path.read_bytes() == b"not a valid sqlite database"


def test_repository_path_rejected(credentials):
    with pytest.raises(RuntimeError, match="outside the repository"):
        create_online_app(data_directory=Path(__file__).resolve().parents[1] / "instance")


def test_gate_precedes_database_and_protects_all_routes(app, credentials, monkeypatch):
    client = app.test_client()
    def no_db():
        raise AssertionError("Authentication must precede database access")
    monkeypatch.setitem(app.extensions, "db_session_factory", no_db)
    # Also replace the actual request loader (the local factory captures its session factory).
    app.before_request_funcs[None][1] = no_db
    for path in ("/", "/accounts", "/inventory", "/customer", "/demo/reset", "/regional/export/orders.csv", "/static/app.css", "/unknown"):
        response = client.get(path)
        assert response.status_code == 401
        assert "Basic" in response.headers["WWW-Authenticate"]
        assert response.headers["Cache-Control"] == "no-store"
    assert client.post("/accounts").status_code == 401
    assert client.get("/accounts", headers={"Authorization": "Basic !!!"}).status_code == 401
    assert client.get("/healthz").text == "ok\n"
    assert client.post("/healthz").status_code == 401


def test_auth_rate_limit_and_recovery(app, credentials, monkeypatch):
    now = [100.0]
    monkeypatch.setattr("inventory_app.online.time.monotonic", lambda: now[0])
    client = app.test_client()
    for _ in range(20):
        assert client.get("/accounts").status_code == 401
    response = client.get("/accounts")
    assert response.status_code == 429 and response.headers["Retry-After"] == "60"
    # During the shared cooldown no further passwords are evaluated.
    assert client.get("/accounts", headers=credentials).status_code == 429
    now[0] += 61
    assert client.get("/accounts", headers=credentials).status_code == 200
    assert client.get("/accounts").status_code == 401


def test_online_account_switch_order_flow_and_disabled_reset(app, credentials):
    client = app.test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = credentials["Authorization"]
    login(client, "internal:6")
    vin = "GDEM0000000000004"
    assert client.get("/inventory", base_url="https://localhost").status_code == 200
    assert post(client, f"/inventory/{vin}/reserve").status_code == 303
    with app.extensions["db_session_factory"]() as db:
        code = db.scalar(select(Reservation.order_code).where(Reservation.vehicle_vin == vin, Reservation.status == "Active"))
    login(client, "customer:1")
    assert post(client, "/customer/preview", order_code=code).status_code == 200
    response = post(client, "/customer/orders", order_code=code)
    assert response.status_code == 303
    assert "Order confirmed" in client.get(response.location, base_url="https://localhost").text
    login(client, "internal:6")
    assert vin in client.get("/sales/orders", base_url="https://localhost").text
    login(client, "internal:31")
    for path in ("/regional", "/regional/monitor", "/regional/history/orders", "/regional/export/orders.csv"):
        assert client.get(path, base_url="https://localhost").status_code == 200
    page = client.get("/demo", base_url="https://localhost")
    assert "ONLINE PORTFOLIO DEMO" in page.text and "Shared simulated data" in page.text
    assert "Review scenario reset" not in page.text
    assert client.get("/demo/reset").status_code == 403
    assert post(client, "/demo/reset", dataset="general", confirmation="RESET", backup_requested="yes").status_code == 403
    with app.extensions["db_session_factory"]() as db:
        assert db.scalar(select(SalesOrder).where(SalesOrder.vehicle_vin == vin)) is not None
    assert not list(Path(app.extensions["db_engine"].url.database).parent.rglob("*.backup-*.sqlite"))
    assert not (Path(app.extensions["db_engine"].url.database).parent / "backups").exists()


def test_online_fifo_clock_limits_and_csrf(app, credentials):
    client = app.test_client()
    client.environ_base["HTTP_AUTHORIZATION"] = credentials["Authorization"]
    login(client, "internal:1")
    assert client.post("/demo/advance", data={"seconds": "60"}, base_url="https://localhost").status_code == 400
    assert post(client, "/demo/advance", target="2099-01-01 00:00:00").status_code == 400
    assert post(client, "/demo/advance", seconds="1800").status_code == 303
    with app.extensions["db_session_factory"]() as db:
        active = db.scalar(select(Reservation).where(Reservation.vehicle_vin == "GDEM0000000000001", Reservation.status == "Active"))
        assert active.internal_user_id == 3
        assert db.scalar(select(WaitlistEntry.status).where(WaitlistEntry.vehicle_vin == active.vehicle_vin, WaitlistEntry.internal_user_id == 3)) == "Promoted"
    for _ in range(3):
        assert post(client, "/demo/advance", seconds="60").status_code == 303
    assert post(client, "/demo/advance", seconds="60").status_code == 429


def test_bounded_write_limit(app, credentials):
    client = app.test_client()
    for _ in range(60):
        assert client.post("/unknown", headers=credentials).status_code == 404
    assert client.post("/unknown", headers=credentials).status_code == 429


def test_local_factory_does_not_initialize_or_enable_online(tmp_path):
    path = tmp_path / "local.sqlite"
    app = create_app({"DATABASE_URL": f"sqlite:///{path}"})
    assert not path.exists()
    assert not app.config.get("ONLINE_DEMO")
    assert not app.config["SESSION_COOKIE_SECURE"]
    app.extensions["db_engine"].dispose()
