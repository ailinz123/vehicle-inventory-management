"""Reservation writes, authorization and real SQLite transaction races."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
import re

import pytest
from sqlalchemy import func, select

from inventory_app import create_app
from inventory_app.models import AuditEvent, InternalUser, Reservation, Vehicle, WaitlistEntry
from inventory_app.reservations import release, reserve, settle_expirations
from inventory_app.seed import DEMO_NOW, initialize_database


class TestClock:
    __test__ = False
    def __init__(self, now=DEMO_NOW):
        self.value = now
    def now(self):
        return self.value


@pytest.fixture
def app(tmp_path):
    application = create_app({"TESTING": True, "SECRET_KEY": "test", "DEMO_MODE": True,
                              "DATABASE_URL": "sqlite:///" + str(tmp_path / "reservations.sqlite")})
    initialize_database(application.extensions["db_engine"])
    application.extensions["clock"] = TestClock()
    yield application
    application.extensions["db_engine"].dispose()


def perform(app, user=2, vin="DEMO0000000000006"):
    return reserve(app.extensions["db_engine"], app.extensions["clock"], user, vin)


def end(app, user, identifier):
    return release(app.extensions["db_engine"], app.extensions["clock"], user, identifier)


def token(client):
    html = client.get("/accounts").text
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def login(client, account="internal:2"):
    return client.post("/accounts", data={"account": account, "csrf_token": token(client)}, follow_redirects=True)


def test_success_code_duration_and_audit(app):
    result = perform(app)
    assert result.ok
    with app.extensions["db_session_factory"]() as db:
        r = db.get(Reservation, result.reservation_id)
        assert (r.status, r.starts_at, r.expires_at, r.ended_at) == (
            "Active", DEMO_NOW, DEMO_NOW + timedelta(minutes=30), None)
        assert len(r.order_code) >= 24
        assert db.scalar(select(func.count()).select_from(Reservation).where(Reservation.order_code == r.order_code)) == 1
        event = db.scalar(select(AuditEvent).where(AuditEvent.reservation_id == r.id))
        assert event.event_type == "Reservation created" and event.internal_actor_id == 2


def test_existing_active_and_duplicate_attempt(app):
    denied = perform(app, user=1)
    assert not denied.ok and "already have an active" in denied.message
    success = perform(app)
    assert success.ok
    duplicate = perform(app)
    assert not duplicate.ok and "already has an active" in duplicate.message
    assert not perform(app, vin="DEMO0000000000007").ok
    with app.extensions["db_session_factory"]() as db:
        assert db.scalar(select(func.count()).select_from(Reservation).where(Reservation.internal_user_id == 2, Reservation.status == "Active")) == 1
        assert db.scalar(select(func.count()).select_from(WaitlistEntry)) == 2


def test_release_retains_history_invalidates_code_and_cooldown_boundary(app):
    result = perform(app)
    clock = app.extensions["clock"]
    clock.value += timedelta(minutes=5)
    assert end(app, 2, result.reservation_id).ok
    ended = clock.value
    with app.extensions["db_session_factory"]() as db:
        r = db.get(Reservation, result.reservation_id)
        code = r.order_code
        assert r.status == "Released" and r.ended_at == ended
    denied = perform(app)
    assert not denied.ok and "cooldown" in denied.message
    clock.value = ended + timedelta(hours=24) - timedelta(microseconds=1)
    assert not perform(app).ok
    clock.value = ended + timedelta(hours=24)
    new = perform(app)
    assert new.ok
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, result.reservation_id).status == "Released"
        assert db.get(Reservation, new.reservation_id).order_code != code


def test_unauthorized_and_duplicate_release_preserve_end_time(app):
    result = perform(app)
    assert end(app, 3, result.reservation_id).status == 403
    assert end(app, 2, result.reservation_id).ok
    app.extensions["clock"].value += timedelta(minutes=1)
    assert end(app, 2, result.reservation_id).status == 409
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, result.reservation_id).ended_at == DEMO_NOW


def test_expiry_uses_scheduled_time_and_late_release_does_not_extend(app):
    result = perform(app)
    app.extensions["clock"].value = DEMO_NOW + timedelta(hours=1)
    late = end(app, 2, result.reservation_id)
    assert not late.ok and "expired" in late.message
    with app.extensions["db_session_factory"]() as db:
        r = db.get(Reservation, result.reservation_id)
        assert r.status == "Expired" and r.ended_at == DEMO_NOW + timedelta(minutes=30)
        event = db.scalar(select(AuditEvent).where(AuditEvent.reservation_id == r.id, AuditEvent.event_type == "Reservation expired"))
        assert event.event_at == r.expires_at and event.recorded_at == app.extensions["clock"].value
    assert "cooldown" in perform(app).message
    app.extensions["clock"].value = DEMO_NOW + timedelta(minutes=30, hours=24)
    assert perform(app).ok


def test_exact_expiry_and_repeated_settlement_are_idempotent(app):
    result = perform(app)
    app.extensions["clock"].value += timedelta(minutes=30)
    for _ in range(2):
        settle_expirations(app.extensions["db_engine"], app.extensions["clock"])
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, result.reservation_id).status == "Expired"
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.reservation_id == result.reservation_id, AuditEvent.event_type == "Reservation expired")) == 1


def seed_occupied_quota_queues(app, numbers):
    with app.extensions["db_session_factory"]() as db, db.begin():
        for i in numbers:
            if i != 2:
                db.add(InternalUser(id=10 + i, account_key=f"holder.{i}", display_name="Queue holder",
                                    role="Regional BA", organization_id=1))
                db.flush()
                db.add(Reservation(vehicle_vin=f"DEMO000000000000{i}", internal_user_id=10 + i,
                                   starts_at=DEMO_NOW, expires_at=DEMO_NOW + timedelta(minutes=30),
                                   status="Active", order_code=f"QUOTA-HOLDER-{i}"))
            db.add(WaitlistEntry(vehicle_vin=f"DEMO000000000000{i}", internal_user_id=2,
                                queued_at=DEMO_NOW, status="Waiting"))


def test_resource_quota_counts_existing_waiting_entries(app):
    seed_occupied_quota_queues(app, (2, 7, 8))
    denied = perform(app)
    assert not denied.ok and "three-resource" in denied.message


def test_two_waiting_entries_allow_exactly_third_resource(app):
    seed_occupied_quota_queues(app, (2, 7))
    assert perform(app).ok


@pytest.mark.parametrize("vin, message", [("DEMO0000000000004", "blocked"), ("DEMO0000000000003", "order")])
def test_non_saleable_rejected(app, vin, message):
    result = perform(app, vin=vin)
    assert not result.ok and message in result.message


def test_scope_enforced_on_list_details_and_write(app):
    client = app.test_client()
    page = login(client)
    assert "DEMO0000000000001" not in page.text  # Shanghai Local, Hangzhou user
    assert "DEMO0000000000005" in page.text
    assert "Sign out" not in page.text and "Switch account" in page.text
    assert client.get("/inventory/DEMO0000000000001").status_code == 404
    denied = client.post("/inventory/DEMO0000000000001/reserve", data={"csrf_token": token(client)})
    assert denied.status_code == 404
    assert perform(app, user=3, vin="DEMO0000000000001").ok  # BA
    assert not perform(app, user=3, vin="DEMO0000000000005").ok  # same Active limit


def test_my_page_post_and_csrf_customer_denial(app):
    client = app.test_client()
    login(client)
    assert client.post("/inventory/DEMO0000000000006/reserve").status_code == 400
    result = client.post("/inventory/DEMO0000000000006/reserve", data={"csrf_token": token(client)}, follow_redirects=True)
    assert result.status_code == 200 and "30:00" in result.text and "Release reservation" in result.text
    assert 'data-running="false"' in result.text
    with app.extensions["db_session_factory"]() as db:
        r = db.scalar(select(Reservation).where(Reservation.internal_user_id == 2, Reservation.status == "Active"))
        rid, code = r.id, r.order_code
    assert code in result.text
    login(client, "internal:3")
    assert code not in client.get("/my-reservation").text
    assert client.post(f"/reservations/{rid}/release", data={"csrf_token": token(client)}).status_code == 403
    login(client, "customer:1")
    assert client.get("/my-reservation").status_code == 403
    assert client.post("/inventory/DEMO0000000000006/reserve", data={"csrf_token": token(client)}).status_code == 403
    login(client)
    ended = client.post(f"/reservations/{rid}/release", data={"csrf_token": token(client)}, follow_redirects=True)
    assert "Released" in ended.text and "No active reservation" in ended.text and code not in ended.text


@pytest.mark.parametrize("same_user", [False, True])
def test_concurrent_requests_cannot_double_lock_vehicle_or_user(app, same_user):
    barrier = Barrier(2)
    args = [(2, "DEMO0000000000006"), (2 if same_user else 3, "DEMO0000000000007" if same_user else "DEMO0000000000006")]
    def attempt(pair):
        barrier.wait()
        return perform(app, user=pair[0], vin=pair[1])
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, args))
    assert sum(r.ok for r in results) == 1


def test_audit_failure_rolls_back_reservation(app, monkeypatch):
    import inventory_app.reservations as service
    original = service.audit
    def fail(*args, **kwargs):
        if args[2] == "Reservation created":
            raise RuntimeError("injected audit failure")
        return original(*args, **kwargs)
    monkeypatch.setattr(service, "audit", fail)
    with pytest.raises(RuntimeError, match="injected"):
        perform(app)
    with app.extensions["db_session_factory"]() as db:
        assert db.scalar(select(func.count()).select_from(Reservation).where(Reservation.vehicle_vin == "DEMO0000000000006")) == 0


@pytest.mark.parametrize("natural_expiry", [False, True])
def test_existing_queue_promoted_and_cannot_be_bypassed(app, natural_expiry):
    if natural_expiry:
        app.extensions["clock"].value += timedelta(minutes=20)
        settle_expirations(app.extensions["db_engine"], app.extensions["clock"])
    else:
        assert end(app, 1, 1).ok
    denied = perform(app, user=2, vin="DEMO0000000000002")
    assert not denied.ok and "already has an active reservation" in denied.message
    with app.extensions["db_session_factory"]() as db:
        assert db.get(WaitlistEntry, 1).status == "Promoted"
        assert db.get(Reservation, 1).status == ("Expired" if natural_expiry else "Released")
        assert db.scalar(select(func.count()).select_from(Reservation).where(Reservation.vehicle_vin == "DEMO0000000000002")) == 2
    client = app.test_client()
    login(client)
    detail = client.get("/inventory/DEMO0000000000002")
    assert "Waitlist processing is not enabled" not in detail.text
    assert "Reserve for 30 minutes</button>" not in detail.text
