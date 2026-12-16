"""Resource budgets, identity failures and lifecycle of the public entry point."""
import secrets
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError

from inventory_app.models import DemoState, InternalUser, Vehicle
from inventory_app.sandbox import SANDBOX_COOKIE, create_sandbox_app
from inventory_app.sandbox_store import SandboxLimits, SandboxStore


BASE = "https://localhost"


def get(client, path="/"):
    return client.get(path, base_url=BASE)


def data(client):
    with client.session_transaction() as state:
        return {"csrf_token": state.get("csrf", ""), "generation": state.get("generation", "")}


def post(client, path, **values):
    return client.post(path, data={**data(client), **values}, base_url=BASE)


def start(app, client=None):
    client = client or app.test_client()
    assert get(client).status_code == 200
    response = post(client, "/sandbox/start")
    assert response.status_code == 303, response.text
    assert get(client, "/accounts").status_code == 200
    with client.session_transaction() as state:
        record = app.extensions["sandbox_store"].records[state["sandbox_id"]]
    return client, record


@pytest.fixture
def clock():
    return [1000.0]


@pytest.fixture
def apps(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("INVENTORY_SECRET_KEY", secrets.token_urlsafe(48))
    created = []

    def make(**overrides):
        app = create_sandbox_app(data_directory=tmp_path / f"public-{len(created)}",
                                 limits=replace(SandboxLimits(), **overrides), now=lambda: clock[0])
        app.config["TESTING"] = True
        created.append(app)
        return app

    yield make
    for app in created:
        app.extensions["sandbox_store"].close()
        app.extensions["db_engine"].dispose()


def test_public_readonly_entry_points_create_no_database(apps):
    app = apps()
    client, store = app.test_client(), app.extensions["sandbox_store"]
    for path, status in (("/", 200), ("/sandbox", 200), ("/healthz", 200),
                         ("/static/app.css", 200), ("/unknown", 404), ("/accounts", 410)):
        result = get(client, path)
        assert result.status_code == status
        assert "WWW-Authenticate" not in result.headers
    assert not store.records and not list(store.root.rglob("*.sqlite"))
    page = get(client)
    assert "Start Interactive Demo" in page.text and "Demo time:" not in page.text
    assert post(client, "/sandbox/start", csrf_token="wrong").status_code == 400
    assert not store.records


def test_cookie_is_session_only_and_business_cookie_is_separate(apps):
    app = apps()
    client = app.test_client()
    get(client)
    response = post(client, "/sandbox/start")
    cookies = response.headers.getlist("Set-Cookie")
    cookie = next(value for value in cookies if value.startswith(SANDBOX_COOKIE + "="))
    assert all(value in cookie for value in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/"))
    assert "Expires=" not in cookie and "Max-Age=" not in cookie
    assert any(value.startswith("inventory_public_session=") for value in cookies)
    assert app.config["DATABASE_URL"] == "sqlite:///:memory:"


def test_duplicate_start_form_does_not_allocate_second_sandbox(apps):
    app = apps()
    first, retry = app.test_client(), app.test_client()
    get(first)
    initial = data(first)
    retry.set_cookie("inventory_public_session", first.get_cookie("inventory_public_session").value)
    assert first.post("/sandbox/start", data=initial, base_url=BASE).status_code == 303
    assert retry.post("/sandbox/start", data=initial, base_url=BASE).status_code == 409
    assert len(app.extensions["sandbox_store"].records) == 1
    assert retry.get_cookie(SANDBOX_COOKIE) is None


@pytest.mark.parametrize("token", ["tampered", "../instance/inventory.sqlite", "x" * 300])
def test_invalid_cookie_never_selects_a_path_or_creates_database(apps, token):
    app = apps()
    client, record = start(app)
    client.set_cookie(SANDBOX_COOKIE, token)
    assert post(client, "/demo/reset", dataset="general", confirmation="RESET").status_code == 410
    assert record.path.exists() and len(app.extensions["sandbox_store"].records) == 1
    assert client.get_cookie(SANDBOX_COOKIE) is None


@pytest.mark.parametrize("payload", ["../../outside", {"path": "../outside"}, ["id"]])
def test_even_signed_malformed_ids_are_rejected(apps, payload):
    app = apps()
    client = app.test_client()
    client.set_cookie(SANDBOX_COOKIE, app.extensions["sandbox_signer"].dumps(payload))
    assert get(client, "/accounts").status_code == 410
    assert not app.extensions["sandbox_store"].records


def test_old_business_session_cannot_authorize_different_sandbox(apps):
    app = apps()
    first, one = start(app)
    second, two = start(app)
    first.set_cookie(SANDBOX_COOKIE, second.get_cookie(SANDBOX_COOKIE).value)
    assert post(first, "/accounts", account="internal:6").status_code == 409
    with first.session_transaction() as state:
        assert state["sandbox_id"] == two.identifier
        assert "account_id" not in state
    assert get(first, "/accounts").status_code == 200
    assert one.path.exists()


@pytest.mark.parametrize("mode", ["idle", "absolute"])
def test_expiry_uses_real_time_and_never_replays_post(apps, clock, mode):
    app = apps()
    client, record = start(app)
    initial_form = data(client)
    if mode == "idle":
        clock[0] += 900
    else:
        for _ in range(5):
            clock[0] += 600
            assert get(client, "/accounts").status_code == 200
        clock[0] += 600
    response = client.post("/accounts", data={**initial_form, "account": "internal:6"}, base_url=BASE)
    assert response.status_code == 410
    assert not record.path.exists() and not app.extensions["sandbox_store"].records
    assert client.get_cookie(SANDBOX_COOKIE) is None
    assert get(client).status_code == 200
    assert not app.extensions["sandbox_store"].records


def test_static_and_health_do_not_refresh_idle_time(apps, clock):
    app = apps()
    client, record = start(app)
    clock[0] += 899
    assert get(client, "/static/app.css").status_code == 200
    assert get(client, "/healthz").status_code == 200
    assert record.last_seen == 1000
    clock[0] += 1
    get(client, "/healthz")
    assert not record.path.exists()


def test_active_request_lease_prevents_cleanup(apps, clock):
    app = apps()
    _, record = start(app)
    store = app.extensions["sandbox_store"]
    assert store.acquire(record.identifier) is record
    clock[0] += 901
    store.cleanup()
    assert record.path.exists()
    store.release(record)
    assert not record.path.exists() and not store.records


def test_capacity_rejects_newcomer_without_evicting_live_visitors(apps, clock):
    app = apps()
    records = []
    for i in range(5):
        if i == 3:
            clock[0] += 61
        _, record = start(app)
        records.append(record)
    client = app.test_client()
    get(client)
    assert post(client, "/sandbox/start").status_code == 503
    assert len(app.extensions["sandbox_store"].records) == 5
    assert all(record.path.exists() for record in records)
    clock[0] += 901
    assert post(client, "/sandbox/start").status_code == 303
    assert len(app.extensions["sandbox_store"].records) == 1


def test_create_limit_is_global_and_recovers(apps, clock):
    app = apps()
    for _ in range(3):
        start(app)
    other = app.test_client()
    get(other)
    response = post(other, "/sandbox/start")
    assert response.status_code == 429 and response.headers["Retry-After"] == "60"
    clock[0] += 61
    assert post(other, "/sandbox/start").status_code == 303


def test_request_limit_and_end_remains_available(apps, clock):
    app = apps(requests_per_minute=3)
    client, record = start(app)
    assert get(client, "/accounts").status_code == 200
    assert get(client, "/accounts").status_code == 200
    response = get(client, "/accounts")
    assert response.status_code == 429
    assert f'name="generation" value="{data(client)["generation"]}"' in response.text
    assert post(client, "/sandbox/end").status_code == 303
    assert not record.path.exists() and not app.extensions["sandbox_store"].records
    assert client.get_cookie(SANDBOX_COOKIE) is None
    with client.session_transaction() as state:
        assert not state


def test_global_request_limit_does_not_block_end_or_health(apps):
    app = apps(global_requests_per_minute=4)
    client, record = start(app)  # 3 dynamic requests
    get(client, "/accounts")
    assert get(client).status_code == 429
    assert get(client, "/healthz").status_code == 200
    assert post(client, "/sandbox/end").status_code == 303
    assert not record.path.exists()


def test_reset_and_clock_rate_windows_survive_role_switches(apps, clock):
    app = apps()
    client, record = start(app)
    post(client, "/accounts", account="internal:6")
    get(client, "/demo")
    assert post(client, "/demo/advance", target="2099-01-01 00:00:00").status_code == 400
    for _ in range(5):
        assert post(client, "/demo/advance", seconds="60").status_code == 303
    assert post(client, "/demo/advance", seconds="60").status_code == 429
    assert post(client, "/demo/reset", dataset="general", confirmation="RESET").status_code == 303
    get(client, "/accounts")
    post(client, "/accounts", account="customer:1")
    get(client, "/demo")
    assert post(client, "/demo/reset", dataset="general", confirmation="RESET").status_code == 429
    clock[0] += 61
    assert post(client, "/demo/reset", dataset="general", confirmation="RESET").status_code == 303


def test_global_reset_budget_spans_sandboxes(apps):
    app = apps(global_resets_per_minute=1)
    first, _ = start(app)
    second, _ = start(app)
    for client in (first, second):
        post(client, "/accounts", account="internal:6")
        get(client, "/demo/reset")
    assert post(first, "/demo/reset", dataset="general", confirmation="RESET").status_code == 303
    assert post(second, "/demo/reset", dataset="general", confirmation="RESET").status_code == 429


def test_full_database_http_error_is_507_and_keeps_identity(apps, monkeypatch):
    app = apps()
    client, record = start(app)
    def fail():
        raise OperationalError("test", {}, Exception("database or disk is full"))
    app.view_functions["web.accounts"] = fail
    assert get(client, "/accounts").status_code == 507
    assert record.active == 0 and record.path.exists()
    assert post(client, "/sandbox/end").status_code == 303


def test_space_limit_before_creation(apps):
    app = apps(directory_bytes=1024)
    client = app.test_client()
    get(client)
    assert post(client, "/sandbox/start").status_code == 507
    assert not list(app.extensions["sandbox_store"].root.rglob("*.sqlite"))


def test_space_limit_blocks_get_writes_but_not_end(apps, monkeypatch):
    app = apps()
    client, record = start(app)
    store = app.extensions["sandbox_store"]
    monkeypatch.setattr(store, "limits", replace(store.limits, directory_bytes=1024))
    assert get(client, "/inventory").status_code == 507
    assert post(client, "/sandbox/end").status_code == 303
    assert not record.path.exists()


def test_sqlite_hard_page_cap_and_connections_close(apps):
    app = apps(database_bytes=512 * 1024)
    _, record = start(app)
    with record.resources.engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE budget_probe (payload BLOB)")
    with pytest.raises(OperationalError, match="full"):
        with record.resources.engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO budget_probe VALUES (zeroblob(1048576))")
    assert record.path.stat().st_size <= 512 * 1024
    with record.resources.engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM budget_probe").scalar() == 0
        assert conn.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
    counts = {"open": 0}
    event.listen(record.resources.engine, "connect", lambda *_: counts.__setitem__("open", counts["open"] + 1))
    event.listen(record.resources.engine, "close", lambda *_: counts.__setitem__("open", counts["open"] - 1))
    with record.resources.sessions() as db:
        assert db.get(DemoState, 1)
    assert counts["open"] == 0


def test_initialization_failure_leaves_no_partial_database(apps, monkeypatch):
    app = apps()
    import inventory_app.seed as seed
    original = seed.seed_dataset
    def fail(db, dataset):
        original(db, dataset)
        raise RuntimeError("injected seed failure")
    monkeypatch.setattr(seed, "seed_dataset", fail)
    client = app.test_client()
    get(client)
    assert post(client, "/sandbox/start").status_code == 503
    store = app.extensions["sandbox_store"]
    assert not store.records and not list(store.root.glob("sb-*"))
    monkeypatch.setattr(seed, "seed_dataset", original)
    assert post(client, "/sandbox/start").status_code == 303


def test_reset_failure_rolls_back_and_releases_connections(apps, monkeypatch):
    app = apps()
    client, record = start(app)
    assert post(client, "/accounts", account="internal:6").status_code == 302
    get(client, "/demo/reset")
    with record.resources.sessions() as db:
        generation = db.get(DemoState, 1).generation
    import inventory_app.demo as demo
    original = demo.seed_dataset
    def fail(db, dataset):
        original(db, dataset)
        raise RuntimeError("injected reset failure")
    monkeypatch.setattr(demo, "seed_dataset", fail)
    assert post(client, "/demo/reset", dataset="general", confirmation="RESET").status_code == 500
    with record.resources.sessions() as db:
        assert db.get(DemoState, 1).generation == generation
        assert len(db.scalars(select(Vehicle)).all()) == 120
    assert record.active == 0
    assert post(client, "/sandbox/end").status_code == 303
    assert not record.path.exists()


def test_missing_storage_does_not_reinitialize_on_old_post(apps):
    app = apps()
    client, record = start(app)
    record.path.unlink()
    assert post(client, "/accounts", account="internal:6").status_code == 410
    assert not record.path.exists()
    get(client, "/healthz")
    assert not app.extensions["sandbox_store"].records


def test_startup_lock_prevents_deletion_and_orphans_are_cleaned(apps):
    app = apps()
    client, record = start(app)
    store = app.extensions["sandbox_store"]
    with pytest.raises(RuntimeError, match="one sync worker"):
        SandboxStore(store.root, store.limits)
    assert record.path.exists()
    store.close()
    replacement = SandboxStore(store.root, store.limits)
    try:
        assert not record.path.exists() and not replacement.records
    finally:
        replacement.close()


def test_cleanup_does_not_remove_unowned_paths(apps):
    app = apps()
    store = app.extensions["sandbox_store"]
    unrelated = store.root / "keep-me.txt"
    unrelated.write_text("not a sandbox")
    with pytest.raises(ValueError, match="Unsafe"):
        store._remove_directory(store.root.parent)
    with pytest.raises(ValueError, match="Unsafe"):
        store._remove_directory(store.root / ".." / "other")
    store.close()
    replacement = SandboxStore(store.root, store.limits)
    try:
        assert unrelated.read_text() == "not a sandbox"
    finally:
        replacement.close()


def test_local_environment_is_ignored_and_secret_is_required(tmp_path, monkeypatch):
    local = tmp_path / "local.sqlite"
    monkeypatch.setenv("INVENTORY_DATABASE_URL", f"sqlite:///{local}")
    monkeypatch.setenv("INVENTORY_DEMO_MODE", "false")
    monkeypatch.delenv("INVENTORY_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="INVENTORY_SECRET_KEY"):
        create_sandbox_app(data_directory=tmp_path / "public")
    assert not (tmp_path / "public").exists()
    monkeypatch.setenv("INVENTORY_SECRET_KEY", secrets.token_urlsafe(48))
    app = create_sandbox_app(data_directory=tmp_path / "public")
    try:
        start(app)
        assert app.config["DEMO_MODE"] is True and not local.exists()
    finally:
        app.extensions["sandbox_store"].close()
        app.extensions["db_engine"].dispose()
