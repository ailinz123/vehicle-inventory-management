"""Public sandbox HTTP isolation and protected cross-role business workflows."""
from dataclasses import replace
from datetime import timedelta
import re
import secrets

import pytest
from sqlalchemy import select

from inventory_app.models import Base, DemoState, Reservation, SalesOrder, WaitlistEntry
from inventory_app.sandbox import SANDBOX_COOKIE, create_sandbox_app
from inventory_app.sandbox_store import SandboxLimits
from inventory_app.seed import DEMO_NOW


HTTPS = "https://localhost"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("INVENTORY_SECRET_KEY", secrets.token_urlsafe(48))
    application = create_sandbox_app(
        data_directory=tmp_path / "public",
        limits=replace(SandboxLimits(), requests_per_minute=1000,
                       global_requests_per_minute=3000, creates_per_minute=20),
    )
    application.config["TESTING"] = True
    yield application
    application.extensions["sandbox_store"].close()
    application.extensions["db_engine"].dispose()


def get(client, path):
    return client.get(path, base_url=HTTPS)


def token(page):
    return re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)


def start(app):
    client = app.test_client()
    response = client.post("/sandbox/start", data={"csrf_token": token(get(client, "/"))}, base_url=HTTPS)
    assert response.status_code == 303
    identifier = app.extensions["sandbox_signer"].loads(client.get_cookie(SANDBOX_COOKIE).value)
    record = app.extensions["sandbox_store"].records[identifier]
    return client, record


def form(client):
    page = get(client, "/accounts")
    assert page.status_code == 200
    with client.session_transaction(base_url=HTTPS) as state:
        return {"csrf_token": token(page), "generation": state["generation"]}


def post(client, path, **data):
    return client.post(path, data={**form(client), **data}, base_url=HTTPS)


def login(client, account):
    identity = client.get_cookie(SANDBOX_COOKIE).value
    assert post(client, "/accounts", account=account).status_code == 302
    assert client.get_cookie(SANDBOX_COOKIE).value == identity


def snapshot(record):
    with record.resources.engine.connect() as connection:
        return {table.name: connection.execute(select(table).order_by(*table.primary_key.columns)).all()
                for table in Base.metadata.sorted_tables}


def test_two_browsers_complete_cross_role_flow_without_sharing_data(app):
    first, a = start(app)
    second, b = start(app)
    assert a.identifier != b.identifier and a.path != b.path
    baseline_b = snapshot(b)
    identity = first.get_cookie(SANDBOX_COOKIE).value

    # Seeded FIFO chain and persisted time advance only in the first sandbox.
    login(first, "internal:1")
    assert post(first, "/demo/advance", seconds="1800").status_code == 303
    assert a.resources.clock.now() == DEMO_NOW + timedelta(minutes=30)
    assert b.resources.clock.now() == DEMO_NOW
    with a.resources.sessions() as db:
        promoted = db.scalar(select(Reservation).where(
            Reservation.vehicle_vin == "GDEM0000000000001", Reservation.status == "Active"))
        assert promoted.internal_user_id == 3
        assert db.scalar(select(WaitlistEntry.status).where(
            WaitlistEntry.vehicle_vin == promoted.vehicle_vin,
            WaitlistEntry.internal_user_id == 3)) == "Promoted"
    assert snapshot(b) == baseline_b

    vin = "GDEM0000000000004"
    login(first, "internal:6")
    assert get(first, "/inventory").status_code == 200
    assert post(first, f"/inventory/{vin}/reserve").status_code == 303
    with a.resources.sessions() as db:
        code = db.scalar(select(Reservation.order_code).where(
            Reservation.vehicle_vin == vin, Reservation.status == "Active"))
    login(first, "customer:1")
    assert post(first, "/customer/preview", order_code=code).status_code == 200
    response = post(first, "/customer/orders", order_code=code)
    assert response.status_code == 303
    assert "Order confirmed" in get(first, response.location).text
    with a.resources.sessions() as db:
        order_number = db.scalar(select(SalesOrder.order_number).where(SalesOrder.vehicle_vin == vin))
    assert order_number in get(first, "/customer/orders").text

    # A valid reservation code and order URL from A grant nothing in B.
    login(second, "customer:1")
    assert post(second, "/customer/preview", order_code=code).status_code == 400
    assert get(second, response.location).status_code == 404
    assert order_number not in get(second, "/customer/orders").text
    login(first, "internal:6")
    assert order_number in get(first, "/sales/orders").text
    login(second, "internal:6")
    assert order_number not in get(second, "/sales/orders").text

    login(first, "internal:31")
    login(second, "internal:31")
    for path in ("/regional", "/regional/monitor", "/regional/history/orders", "/regional/export/orders.csv"):
        assert get(first, path).status_code == 200
        assert get(second, path).status_code == 200
    assert order_number in get(first, "/regional/export/orders.csv").text
    assert order_number not in get(second, "/regional/export/orders.csv").text
    assert snapshot(b) == baseline_b

    assert post(first, "/demo/reset", dataset="general", confirmation="RESET").status_code == 303
    assert first.get_cookie(SANDBOX_COOKIE).value == identity
    assert a.resources.clock.now() == DEMO_NOW
    with a.resources.sessions() as db:
        assert db.scalar(select(SalesOrder).where(SalesOrder.order_number == order_number)) is None
        assert db.get(DemoState, 1).dataset == "general"
    assert snapshot(b) == baseline_b
    assert a.active == b.active == 0


@pytest.mark.parametrize("path,data", [
    ("/accounts", {"account": "internal:6"}),
    ("/inventory/GDEM0000000000004/reserve", {}),
    ("/demo/advance", {"seconds": "60"}),
    ("/demo/reset", {"dataset": "general", "confirmation": "RESET"}),
    ("/sandbox/end", {}),
])
def test_missing_csrf_rejects_mutations_without_changing_database(app, path, data):
    client, record = start(app)
    login(client, "internal:6")
    baseline = snapshot(record)
    assert client.post(path, data=data, base_url=HTTPS).status_code == 400
    assert snapshot(record) == baseline
    assert record.identifier in app.extensions["sandbox_store"].records
    assert record.active == 0


def test_start_requires_csrf_and_does_not_allocate_on_failure(app):
    client = app.test_client()
    assert client.post("/sandbox/start", base_url=HTTPS).status_code == 400
    get(client, "/")
    assert client.post("/sandbox/start", data={"csrf_token": "forged"}, base_url=HTTPS).status_code == 400
    assert not app.extensions["sandbox_store"].records


@pytest.mark.parametrize("extra", [{"backup_requested": "yes"}, {"backup_requested": "no"}, {"dataset": "controlled"}])
def test_forged_online_reset_options_are_rejected_server_side(app, extra):
    client, record = start(app)
    login(client, "customer:1")
    baseline = snapshot(record)
    data = {"dataset": "general", "confirmation": "RESET", **extra}
    assert post(client, "/demo/reset", **data).status_code == 403
    assert snapshot(record) == baseline
    assert not list(record.path.parent.rglob("*.backup-*.sqlite"))
    assert not (record.path.parent / "backups").exists()


def test_reset_requires_confirmation_and_retains_current_scenario(app):
    client, record = start(app)
    login(client, "customer:1")
    baseline = snapshot(record)
    assert post(client, "/demo/reset", dataset="general", confirmation="reset").status_code == 400
    assert snapshot(record) == baseline


def test_stale_generation_and_old_session_cannot_replay_after_reset(app):
    client, record = start(app)
    login(client, "internal:6")
    old_form = form(client)
    old_session = client.get_cookie("inventory_public_session").value
    assert post(client, "/demo/reset", dataset="general", confirmation="RESET").status_code == 303
    baseline = snapshot(record)

    stale = app.test_client()
    stale.set_cookie(SANDBOX_COOKIE, client.get_cookie(SANDBOX_COOKIE).value)
    stale.set_cookie("inventory_public_session", old_session)
    response = stale.post("/inventory/GDEM0000000000004/reserve", data=old_form, base_url=HTTPS)
    assert response.status_code == 409
    assert snapshot(record) == baseline

    login(client, "internal:6")
    assert post(client, "/inventory/GDEM0000000000004/reserve", generation=old_form["generation"]).status_code == 409
    assert post(client, "/sandbox/end", generation=old_form["generation"]).status_code == 409
    assert snapshot(record) == baseline
    assert record.identifier in app.extensions["sandbox_store"].records


def test_end_requires_current_generation_and_only_destroys_own_sandbox(app):
    first, a = start(app)
    second, b = start(app)
    baseline_b = snapshot(b)
    data = form(first)
    assert first.post("/sandbox/end", data={"csrf_token": data["csrf_token"]}, base_url=HTTPS).status_code == 409
    assert a.path.exists()
    assert first.post("/sandbox/end", data=data, base_url=HTTPS).status_code == 303
    assert not a.path.exists()
    assert a.identifier not in app.extensions["sandbox_store"].records
    assert first.get_cookie(SANDBOX_COOKIE) is None
    with first.session_transaction(base_url=HTTPS) as state:
        assert not state
    assert first.post("/demo/advance", data={**data, "seconds": "60"}, base_url=HTTPS).status_code == 410
    assert snapshot(b) == baseline_b
    assert get(second, "/accounts").status_code == 200


def test_reset_failure_rolls_back_all_tables_and_releases_resources(app, monkeypatch):
    import inventory_app.demo as service
    client, record = start(app)
    login(client, "internal:6")
    assert post(client, "/demo/advance", seconds="60").status_code == 303
    baseline = snapshot(record)
    original = service.seed_dataset

    def fail(db, dataset):
        original(db, dataset)
        raise RuntimeError("injected reseed failure")

    monkeypatch.setattr(service, "seed_dataset", fail)
    assert post(client, "/demo/reset", dataset="general", confirmation="RESET").status_code == 500
    assert snapshot(record) == baseline
    assert record.active == 0
    # A subsequent transaction proves the failed reset did not retain a write lock.
    assert post(client, "/demo/advance", seconds="60").status_code == 303
    assert record.resources.clock.now() == DEMO_NOW + timedelta(minutes=2)


def test_reserve_join_withdraw_and_release_use_request_database(app):
    client, record = start(app)
    other, untouched = start(app)
    baseline = snapshot(untouched)
    vin = "GDEM0000000000004"
    login(client, "internal:6")
    assert post(client, f"/inventory/{vin}/reserve").status_code == 303
    with record.resources.sessions() as db:
        reservation = db.scalar(select(Reservation.id).where(
            Reservation.vehicle_vin == vin, Reservation.status == "Active"))
    login(client, "internal:4")
    assert post(client, f"/inventory/{vin}/waitlist").status_code == 303
    with record.resources.sessions() as db:
        entry = db.scalar(select(WaitlistEntry.id).where(
            WaitlistEntry.vehicle_vin == vin, WaitlistEntry.status == "Waiting"))
    assert post(client, f"/waitlist/{entry}/withdraw").status_code == 303
    login(client, "internal:6")
    assert post(client, f"/reservations/{reservation}/release").status_code == 303
    assert snapshot(untouched) == baseline
