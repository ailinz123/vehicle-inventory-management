"""Shared persisted time, web permissions, confirmed reset and atomic rollback."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
import re

import pytest
from sqlalchemy import select

from inventory_app import create_app
from inventory_app.demo import advance_clock, reset_scenario
from inventory_app.models import AuditEvent, Base, DemoState, Reservation, Vehicle, WaitlistEntry
from inventory_app.reservations import release, reserve
from inventory_app.seed import DEMO_NOW, initialize_database


@pytest.fixture
def app(tmp_path):
    application = create_app({"TESTING": True, "SECRET_KEY": "clock-tests", "DEMO_MODE": True,
                              "DATABASE_URL": f"sqlite:///{tmp_path / 'demo.sqlite'}"})
    initialize_database(application.extensions["db_engine"])
    yield application
    application.extensions["db_engine"].dispose()


def generation(app):
    with app.extensions["db_session_factory"]() as db:
        return db.get(DemoState, 1).generation


def advance(app, **kwargs):
    return advance_clock(app.extensions["db_engine"], True, "customer", 1, generation(app), **kwargs)


def snapshot(app):
    with app.extensions["db_engine"].connect() as db:
        return {t.name: db.execute(select(t).order_by(*t.primary_key.columns)).all()
                for t in Base.metadata.sorted_tables}


def login(client, account="internal:2"):
    html = client.get("/accounts").text
    token = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    return client.post("/accounts", data={"csrf_token": token, "account": account}, follow_redirects=True)


def form(client, app):
    client.get("/accounts")
    with client.session_transaction() as state:
        return {"csrf_token": state["csrf"], "generation": generation(app)}


def test_persisted_clock_across_accounts_instances_and_restart(app):
    assert advance(app, delta=timedelta(minutes=5)).ok
    baseline = snapshot(app)
    second = create_app(dict(app.config))
    try:
        assert second.extensions["clock"].now() == DEMO_NOW + timedelta(minutes=5)
        client = second.test_client()
        for account in ("internal:1", "internal:3", "customer:1"):
            login(client, account)
            assert "12:05:00" in client.get("/demo").text
        assert snapshot(app) == baseline
        assert initialize_database(app.extensions["db_engine"]) is False
        assert snapshot(app) == baseline
    finally:
        second.extensions["db_engine"].dispose()


def test_exact_expiry_promotion_and_cooldown_boundaries(app):
    before = DEMO_NOW + timedelta(minutes=20) - timedelta(microseconds=1)
    assert advance(app, target=before).ok
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, 1).status == "Active"
    boundary = before + timedelta(microseconds=1)
    assert advance(app, target=boundary).ok
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, 1).ended_at == boundary
        assert db.get(WaitlistEntry, 1).status == "Promoted"
        promoted = db.scalar(select(Reservation).where(Reservation.source_waitlist_entry_id == 1))
        assert promoted.starts_at == boundary
        assert promoted.expires_at == boundary + timedelta(minutes=30)
    cooldown_end = boundary + timedelta(hours=24)
    assert advance(app, target=cooldown_end - timedelta(microseconds=1)).ok
    assert "cooldown" in reserve(app.extensions["db_engine"], app.extensions["clock"], 1, "DEMO0000000000002").message
    assert advance(app, target=cooldown_end).ok
    assert reserve(app.extensions["db_engine"], app.extensions["clock"], 1, "DEMO0000000000002").ok


@pytest.mark.parametrize("dataset", ["controlled", "general"])
def test_additive_clock_upgrade_preserves_existing_business_tables(app, dataset):
    engine = app.extensions["db_engine"]
    initialize_database(engine, reset=True, dataset=dataset)
    before = {name: rows for name, rows in snapshot(app).items() if name != "demo_state"}
    DemoState.__table__.drop(engine)
    assert not initialize_database(engine, dataset="controlled" if dataset == "general" else "general")
    after = {name: rows for name, rows in snapshot(app).items() if name != "demo_state"}
    assert before == after
    with app.extensions["db_session_factory"]() as db:
        state = db.get(DemoState, 1)
        assert state.dataset == dataset and state.current_time == DEMO_NOW


def test_far_future_clock_keeps_cooldown_rejection_safe(app):
    assert advance(app, target=datetime(9999, 12, 31, 20)).ok
    engine, clock = app.extensions["db_engine"], app.extensions["clock"]
    result = reserve(engine, clock, 2, "DEMO0000000000006")
    assert result.ok
    assert release(engine, clock, 2, result.reservation_id).ok
    result = reserve(engine, clock, 2, "DEMO0000000000006")
    assert result.status == 409 and "cooldown" in result.message


def test_advance_failure_rolls_back_time_expiry_promotion_and_audit(app, monkeypatch):
    import inventory_app.reservations as service
    original = service.audit
    before = snapshot(app)

    def fail(*args, **kwargs):
        if args[2] == "Waitlist promoted":
            raise RuntimeError("injected promotion failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "audit", fail)
    with pytest.raises(RuntimeError, match="injected"):
        advance(app, delta=timedelta(hours=1))
    assert snapshot(app) == before


@pytest.mark.parametrize("account", ["internal:1", "internal:3", "customer:1"])
def test_all_simulated_roles_can_advance_but_ordinary_mode_cannot(app, account):
    client = app.test_client()
    login(client, account)
    assert client.get("/demo").status_code == 200
    assert client.post("/demo/advance", data={"seconds": "60"}).status_code == 400
    data = {**form(client, app), "seconds": "60"}
    assert client.post("/demo/advance", data=data).status_code == 303
    assert app.extensions["clock"].now() == DEMO_NOW + timedelta(minutes=1)
    app.config["DEMO_MODE"] = False
    before = snapshot(app)
    for url in ("/demo", "/demo/reset"):
        assert client.get(url).status_code == 403
    assert client.post("/demo/advance", data=data).status_code == 403
    assert client.post("/demo/reset", data={**data, "dataset": "general", "confirmation": "RESET"}).status_code == 403
    assert snapshot(app) == before


def test_exact_target_form_and_invalid_inputs_do_not_mutate(app):
    client = app.test_client()
    login(client, "customer:1")
    data = form(client, app)
    for value in ("garbage", "2026-12-08T11:59:59.999999", "9999-12-31T23:59:59"):
        before = snapshot(app)
        assert client.post("/demo/advance", data={**data, "target": value}).status_code == 400
        assert snapshot(app) == before
    response = client.post("/demo/advance", data={**data, "target": "2026-12-08T12:19:59.999999"})
    assert response.status_code == 303
    assert app.extensions["clock"].now() == DEMO_NOW + timedelta(minutes=20) - timedelta(microseconds=1)


def test_reset_requires_confirmation_replaces_time_and_data_and_expires_old_sessions(app, tmp_path):
    client, stale = app.test_client(), app.test_client()
    login(client, "customer:1")
    login(stale)
    old_generation = generation(app)
    assert advance(app, delta=timedelta(hours=2)).ok
    before = snapshot(app)
    assert client.get("/demo/reset").status_code == 200
    assert snapshot(app) == before
    data = {**form(client, app), "dataset": "general", "backup_requested": "yes"}
    assert client.post("/demo/reset", data=data).status_code == 400
    assert snapshot(app) == before
    assert client.post("/demo/reset", data={**data, "confirmation": "RESET"}).status_code == 303
    assert generation(app) != old_generation
    assert app.extensions["clock"].now() == DEMO_NOW
    with app.extensions["db_session_factory"]() as db:
        assert db.get(DemoState, 1).dataset == "general"
        assert len(db.scalars(select(Vehicle)).all()) == 120
    assert len(list(tmp_path.glob("demo.backup-*.sqlite"))) == 1
    assert stale.get("/my-waitlist").status_code == 302
    assert not reserve(app.extensions["db_engine"], app.extensions["clock"], 2,
                       "GDEM0000000000006", expected_generation=old_generation).ok
    assert not reset_scenario(app.extensions["db_engine"], True, "customer", 1,
                              old_generation, "controlled", "RESET").ok


def test_reset_failure_rolls_back_every_table_and_clock(app, monkeypatch):
    import inventory_app.demo as service
    assert advance(app, delta=timedelta(minutes=1)).ok
    before = snapshot(app)
    original = service.seed_dataset

    def fail(db, dataset):
        original(db, dataset)
        raise RuntimeError("injected reseed failure")

    monkeypatch.setattr(service, "seed_dataset", fail)
    with pytest.raises(RuntimeError, match="injected"):
        reset_scenario(app.extensions["db_engine"], True, "customer", 1,
                       generation(app), "general", "RESET")
    assert snapshot(app) == before


def test_reset_backup_failure_preserves_every_record(app, monkeypatch):
    def fail(_engine):
        raise OSError("backup unavailable")
    monkeypatch.setattr("inventory_app.demo.backup_database", fail)
    before = snapshot(app)
    result = reset_scenario(app.extensions["db_engine"], True, "customer", 1,
                            generation(app), "general", "RESET", backup_requested=True)
    assert result.status == 503
    assert snapshot(app) == before


def test_ordinary_business_request_replays_expiry_chain(app, monkeypatch, tmp_path):
    from datetime import datetime, timezone
    import inventory_app.clock as module
    target = DEMO_NOW + timedelta(hours=1)
    class FixedUTC(datetime):
        @classmethod
        def now(cls, tz=None):
            return target.replace(tzinfo=timezone.utc)
    monkeypatch.setattr(module, "datetime", FixedUTC)
    ordinary = create_app({**dict(app.config), "DEMO_MODE": False,
                           "DATABASE_URL": f"sqlite:///{tmp_path / 'ordinary.sqlite'}"})
    initialize_database(ordinary.extensions["db_engine"], demo_mode=False)
    try:
        client = ordinary.test_client()
        page = login(client)
        assert "Demo Clock</a>" not in page.text
        with ordinary.extensions["db_session_factory"]() as db:
            original = db.get(Reservation, 1)
            promoted = db.scalar(select(Reservation).where(Reservation.source_waitlist_entry_id == 1))
            assert original.ended_at == DEMO_NOW + timedelta(minutes=20)
            assert promoted.starts_at == original.ended_at
            assert promoted.status == "Expired"
            assert promoted.ended_at == DEMO_NOW + timedelta(minutes=50)
            assert db.get(DemoState, 1).current_time == DEMO_NOW
    finally:
        ordinary.extensions["db_engine"].dispose()


def test_concurrent_clock_increments_are_serialized_without_lost_time(app):
    barrier = Barrier(2)
    def attempt(_):
        barrier.wait()
        return advance(app, delta=timedelta(minutes=15))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (1, 2)))
    assert all(r.ok for r in results)
    assert app.extensions["clock"].now() == DEMO_NOW + timedelta(minutes=30)
    with app.extensions["db_session_factory"]() as db:
        assert len(db.scalars(select(Reservation).where(Reservation.source_waitlist_entry_id == 1)).all()) == 1


def test_waitlist_web_positions_history_ownership_and_customer_denial(app):
    client = app.test_client()
    login(client)
    data = form(client, app)
    assert client.post("/inventory/DEMO0000000000002/waitlist").status_code == 400
    result = client.post("/inventory/DEMO0000000000002/waitlist", data=data, follow_redirects=True)
    assert result.status_code == 200 and "Currently waiting" in result.text
    assert "<td>2</td>" in result.text  # BA's older seed entry is first.
    with app.extensions["db_session_factory"]() as db:
        entry = db.scalar(select(WaitlistEntry.id).where(WaitlistEntry.internal_user_id == 2))
    assert client.post("/waitlist/1/withdraw", data=data).status_code == 403
    result = client.post(f"/waitlist/{entry}/withdraw", data=data, follow_redirects=True)
    assert "Withdrawn" in result.text
    login(client, "customer:1")
    data = form(client, app)
    assert client.get("/my-waitlist").status_code == 403
    assert client.post("/inventory/DEMO0000000000002/waitlist", data=data).status_code == 403
    assert client.post(f"/waitlist/{entry}/withdraw", data=data).status_code == 403
