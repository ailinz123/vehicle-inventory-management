"""Waitlist eligibility, FIFO settlement, real transaction races and rollback."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from sqlalchemy import delete, func, select

from inventory_app import create_app
from inventory_app.models import AuditEvent, InternalUser, Reservation, SalesOrder, Vehicle, WaitlistEntry
from inventory_app.reservations import join_waitlist, release, reserve, settle_expirations, withdraw_waitlist
from inventory_app.seed import DEMO_NOW, initialize_database


class Clock:
    def __init__(self):
        self.value = DEMO_NOW

    def now(self):
        return self.value


def vin(number):
    return f"DEMO{number:013d}"


@pytest.fixture
def app(tmp_path):
    application = create_app({"TESTING": True, "SECRET_KEY": "test", "DEMO_MODE": True,
                              "DATABASE_URL": "sqlite:///" + str(tmp_path / "waitlist.sqlite")})
    initialize_database(application.extensions["db_engine"])
    application.extensions["clock"] = Clock()
    with application.extensions["db_session_factory"]() as db, db.begin():
        for entity in (AuditEvent, SalesOrder, Reservation, WaitlistEntry):
            db.execute(delete(entity))
        organization = db.get(InternalUser, 1).organization_id
        for identifier in range(4, 10):
            db.add(InternalUser(id=identifier, account_key=f"test.{identifier}",
                                display_name=f"Test {identifier}", role="Regional BA",
                                organization_id=organization))
    yield application
    application.extensions["db_engine"].dispose()


def call(app, function, *args):
    return function(app.extensions["db_engine"], app.extensions["clock"], *args)


def hold(app, user=1, number=2, starts=DEMO_NOW):
    with app.extensions["db_session_factory"]() as db, db.begin():
        r = Reservation(vehicle_vin=vin(number), internal_user_id=user, starts_at=starts,
                        expires_at=starts + timedelta(minutes=30), status="Active",
                        order_code=f"HOLD-{user}-{number}-{starts.isoformat()}")
        db.add(r)
        db.flush()
        return r.id


def waiting(app, user, number=2, queued=DEMO_NOW):
    with app.extensions["db_session_factory"]() as db, db.begin():
        entry = WaitlistEntry(vehicle_vin=vin(number), internal_user_id=user,
                              queued_at=queued, status="Waiting")
        db.add(entry)
        db.flush()
        return entry.id


def test_join_duplicate_withdraw_ownership_and_retained_history(app):
    hold(app)
    assert call(app, join_waitlist, 2, vin(2)).ok
    assert "already waiting" in call(app, join_waitlist, 2, vin(2)).message
    with app.extensions["db_session_factory"]() as db:
        identifier = db.scalar(select(WaitlistEntry.id))
    assert call(app, withdraw_waitlist, 3, identifier).status == 403
    assert call(app, withdraw_waitlist, 2, identifier).ok
    assert not call(app, withdraw_waitlist, 2, identifier).ok
    assert call(app, join_waitlist, 2, vin(2)).ok
    with app.extensions["db_session_factory"]() as db:
        original = db.get(WaitlistEntry, identifier)
        assert original.status == "Withdrawn" and original.ended_at == DEMO_NOW
        assert original.end_reason
        assert db.scalar(select(func.count()).select_from(WaitlistEntry)) == 2


def test_admission_checks_state_scope_role_and_allows_another_active_vin(app):
    hold(app)
    assert "own reservation" in call(app, join_waitlist, 1, vin(2)).message
    assert "currently reserved" in call(app, join_waitlist, 2, vin(6)).message
    assert "blocked" in call(app, join_waitlist, 2, vin(4)).message
    assert call(app, join_waitlist, 2, vin(1)).status == 404
    assert call(app, join_waitlist, 999, vin(2)).status == 403
    hold(app, 2, 6)
    assert call(app, join_waitlist, 2, vin(2)).ok


def test_active_plus_two_waiting_fills_quota_and_promotion_rechecks_active(app):
    hold(app, 3, 6)
    first_holder = hold(app, 4, 2)
    hold(app, 5, 7)
    hold(app, 6, 8)
    assert call(app, join_waitlist, 3, vin(2)).ok
    assert call(app, join_waitlist, 3, vin(7)).ok
    assert "three-resource" in call(app, join_waitlist, 3, vin(8)).message
    assert call(app, release, 4, first_holder).ok
    with app.extensions["db_session_factory"]() as db:
        entry = db.scalar(select(WaitlistEntry).where(WaitlistEntry.vehicle_vin == vin(2)))
        assert entry.status == "Skipped"
        assert "active reservation" in entry.end_reason
        assert db.scalar(select(func.count()).select_from(Reservation).where(
            Reservation.internal_user_id == 3, Reservation.status == "Active")) == 1


@pytest.mark.parametrize("expired", [False, True])
def test_release_or_expiry_promotes_fifo_with_new_code_and_term(app, expired):
    initial = hold(app)
    # Equal timestamps are ordered by durable entry ID.
    first = waiting(app, 2)
    second = waiting(app, 3)
    app.extensions["clock"].value += timedelta(minutes=30 if expired else 5)
    if expired:
        call(app, settle_expirations)
    else:
        assert call(app, release, 1, initial).ok
    at = app.extensions["clock"].value
    with app.extensions["db_session_factory"]() as db:
        original = db.get(Reservation, initial)
        promoted = db.scalar(select(Reservation).where(Reservation.source_waitlist_entry_id == first))
        assert original.status == ("Expired" if expired else "Released")
        assert original.ended_at == at
        assert promoted.internal_user_id == 2 and promoted.starts_at == at
        assert promoted.expires_at == at + timedelta(minutes=30)
        assert promoted.order_code != original.order_code
        assert db.get(WaitlistEntry, first).status == "Promoted"
        assert db.get(WaitlistEntry, second).status == "Waiting"
        event = db.scalar(select(AuditEvent).where(AuditEvent.event_type == "Waitlist promoted"))
        assert event.actor_type == "System" and event.waitlist_entry_id == first


def test_three_waiting_resources_convert_without_fourth_slot(app):
    first_holder = hold(app)
    hold(app, 4, 6)
    hold(app, 5, 7)
    for number in (2, 6, 7):
        assert call(app, join_waitlist, 2, vin(number)).ok
    assert call(app, release, 1, first_holder).ok
    with app.extensions["db_session_factory"]() as db:
        assert db.scalar(select(func.count()).select_from(Reservation).where(
            Reservation.internal_user_id == 2, Reservation.status == "Active")) == 1
        assert db.scalar(select(func.count()).select_from(WaitlistEntry).where(
            WaitlistEntry.internal_user_id == 2, WaitlistEntry.status == "Waiting")) == 2


@pytest.mark.parametrize("ineligible", ["active", "scope", "cooldown", "quota"])
def test_revalidates_skips_head_and_continues(app, ineligible):
    initial = hold(app)
    first = waiting(app, 2)
    second = waiting(app, 3)
    with app.extensions["db_session_factory"]() as db, db.begin():
        if ineligible == "scope":
            # Simulated upstream location/scope change, never a business endpoint.
            vehicle = db.get(Vehicle, vin(2))
            vehicle.sharing_scope = "Local"
            vehicle.physical_location_id = db.get(Vehicle, vin(1)).physical_location_id
        elif ineligible == "cooldown":
            db.add(Reservation(vehicle_vin=vin(2), internal_user_id=2,
                               starts_at=DEMO_NOW - timedelta(hours=2),
                               expires_at=DEMO_NOW - timedelta(hours=1, minutes=30),
                               ended_at=DEMO_NOW - timedelta(hours=1, minutes=30),
                               status="Expired", order_code="PRIOR-COOLDOWN"))
    if ineligible == "active":
        assert call(app, reserve, 2, vin(6)).ok
    elif ineligible == "quota":
        for user, number in ((4, 3), (5, 6), (6, 7)):
            hold(app, user, number)
            waiting(app, 2, number)
    assert call(app, release, 1, initial).ok
    with app.extensions["db_session_factory"]() as db:
        rejected = db.get(WaitlistEntry, first)
        assert rejected.status == "Skipped" and rejected.ended_at == DEMO_NOW
        assert {"active": "active reservation", "scope": "scope", "cooldown": "cooldown",
                "quota": "three-resource"}[ineligible] in rejected.end_reason
        assert db.get(WaitlistEntry, second).status == "Promoted"


def test_all_ineligible_leaves_available_and_retains_reasons(app):
    initial = hold(app)
    entry = waiting(app, 2)
    hold(app, 2, 6)
    assert call(app, release, 1, initial).ok
    with app.extensions["db_session_factory"]() as db:
        assert db.get(WaitlistEntry, entry).status == "Skipped"
        assert db.scalar(select(Reservation.id).where(
            Reservation.vehicle_vin == vin(2), Reservation.status == "Active")) is None
    assert call(app, reserve, 3, vin(2)).ok


def test_95_minute_jump_processes_new_reservations_and_effective_audit_times(app):
    hold(app)
    for user in (2, 3, 4):
        waiting(app, user)
    target = DEMO_NOW + timedelta(minutes=95)
    app.extensions["clock"].value = target
    call(app, settle_expirations)
    with app.extensions["db_session_factory"]() as db:
        records = db.scalars(select(Reservation).order_by(Reservation.starts_at)).all()
        assert [r.starts_at for r in records] == [DEMO_NOW + timedelta(minutes=n) for n in (0, 30, 60, 90)]
        assert [r.status for r in records] == ["Expired"] * 3 + ["Active"]
        assert records[-1].expires_at == DEMO_NOW + timedelta(minutes=120)
        for r in records[:-1]:
            assert r.ended_at == r.expires_at
        for e in db.scalars(select(AuditEvent)):
            assert e.event_at in [DEMO_NOW + timedelta(minutes=n) for n in (30, 60, 90)]
            assert e.recorded_at == target
        assert len({r.order_code for r in records}) == 4


def test_simultaneous_expirations_end_entire_batch_before_deterministic_allocation(app):
    hold(app, 1, 2)
    hold(app, 2, 6)
    first = waiting(app, 2, 2)
    second = waiting(app, 3, 6)
    # User 3 is eligible for both; ascending VIN gives VIN 2 to user 2 first.
    waiting(app, 3, 2)
    app.extensions["clock"].value += timedelta(minutes=30)
    call(app, settle_expirations)
    with app.extensions["db_session_factory"]() as db:
        assert db.get(WaitlistEntry, first).status == "Promoted"
        assert db.get(WaitlistEntry, second).status == "Promoted"
        events = db.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
        assert [e.event_type for e in events] == ["Reservation expired", "Reservation expired",
                                                "Waitlist promoted", "Waitlist promoted"]
        assert [e.vehicle_vin for e in events[-2:]] == [vin(2), vin(6)]


@pytest.mark.parametrize("ended_status", ["Released", "Expired"])
def test_cooldown_join_boundary_and_expiry_admission_boundary(app, ended_status):
    end = DEMO_NOW - timedelta(hours=24)
    with app.extensions["db_session_factory"]() as db, db.begin():
        db.add(Reservation(vehicle_vin=vin(2), internal_user_id=2,
                           starts_at=end - timedelta(minutes=30),
                           expires_at=end + timedelta(minutes=10) if ended_status == "Released" else end,
                           ended_at=end, status=ended_status, order_code="COOLDOWN-BOUNDARY"))
    hold(app, starts=DEMO_NOW - timedelta(minutes=10))
    app.extensions["clock"].value -= timedelta(microseconds=1)
    assert "cooldown" in call(app, join_waitlist, 2, vin(2)).message
    app.extensions["clock"].value = DEMO_NOW
    assert call(app, join_waitlist, 2, vin(2)).ok
    app.extensions["clock"].value += timedelta(minutes=20)
    # Settlement promotes user 2 at the exact old-holder expiry, before admission.
    assert "own reservation" in call(app, join_waitlist, 2, vin(2)).message


@pytest.mark.parametrize("duplicate", [False, True])
def test_concurrent_joins_preserve_quota_and_uniqueness(app, duplicate):
    for user, number in ((1, 2), (4, 3), (5, 6), (6, 7)):
        hold(app, user, number)
    if not duplicate:
        for number in (2, 3):
            assert call(app, join_waitlist, 2, vin(number)).ok
    barrier = Barrier(2)
    def attempt(number):
        barrier.wait()
        return call(app, join_waitlist, 2, vin(number))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (6, 6 if duplicate else 7)))
    assert sum(result.ok for result in results) == 1
    with app.extensions["db_session_factory"]() as db:
        assert db.scalar(select(func.count()).select_from(WaitlistEntry).where(
            WaitlistEntry.internal_user_id == 2, WaitlistEntry.status == "Waiting")) == (1 if duplicate else 3)


def test_release_and_direct_reservation_race_cannot_bypass_waiter(app):
    initial = hold(app)
    entry = waiting(app, 2)
    barrier = Barrier(2)
    def attempt(action):
        barrier.wait()
        return call(app, release, 1, initial) if action == "release" else call(app, reserve, 3, vin(2))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ("release", "reserve")))
    assert results[0].ok and not results[1].ok
    with app.extensions["db_session_factory"]() as db:
        assert db.get(WaitlistEntry, entry).status == "Promoted"
        assert db.scalar(select(Reservation.internal_user_id).where(Reservation.status == "Active")) == 2


def test_concurrent_joins_with_active_reservation_cannot_exceed_three_resources(app):
    hold(app, 2, 8)
    for user, number in ((1, 2), (4, 6), (5, 7)):
        hold(app, user, number)
    assert call(app, join_waitlist, 2, vin(2)).ok
    barrier = Barrier(2)

    def attempt(number):
        barrier.wait()
        return call(app, join_waitlist, 2, vin(number))

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (6, 7)))
    assert sum(result.ok for result in results) == 1
    with app.extensions["db_session_factory"]() as db:
        active = db.scalar(select(func.count()).select_from(Reservation).where(
            Reservation.internal_user_id == 2, Reservation.status == "Active"))
        queued = db.scalar(select(func.count()).select_from(WaitlistEntry).where(
            WaitlistEntry.internal_user_id == 2, WaitlistEntry.status == "Waiting"))
        assert (active, queued) == (1, 2)


def test_release_and_join_race_has_one_serialized_outcome(app):
    initial = hold(app)
    barrier = Barrier(2)
    def attempt(action):
        barrier.wait()
        return call(app, release, 1, initial) if action == "release" else call(app, join_waitlist, 2, vin(2))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ("release", "join")))
    assert results[0].ok
    with app.extensions["db_session_factory"]() as db:
        entries = db.scalars(select(WaitlistEntry)).all()
        active = db.scalar(select(Reservation).where(Reservation.status == "Active"))
        if results[1].ok:
            assert len(entries) == 1 and entries[0].status == "Promoted"
            assert active.internal_user_id == 2
        else:
            assert not entries and active is None


def test_same_waiter_on_simultaneously_freed_vins_uses_vin_order(app):
    hold(app, 1, 2)
    hold(app, 4, 6)
    first = waiting(app, 2, 2)
    second = waiting(app, 2, 6)
    tail = waiting(app, 3, 6)
    app.extensions["clock"].value += timedelta(minutes=30)
    call(app, settle_expirations)
    with app.extensions["db_session_factory"]() as db:
        assert db.get(WaitlistEntry, first).status == "Promoted"
        assert db.get(WaitlistEntry, second).status == "Skipped"
        assert "active reservation" in db.get(WaitlistEntry, second).end_reason
        assert db.get(WaitlistEntry, tail).status == "Promoted"


@pytest.mark.parametrize("expire", [False, True])
def test_allocation_audit_failure_rolls_back_end_promotion_and_code(app, monkeypatch, expire):
    import inventory_app.reservations as service
    initial = hold(app)
    entry = waiting(app, 2)
    original = service.audit
    def fail(*args, **kwargs):
        if args[2] == "Waitlist promoted":
            raise RuntimeError("injected allocation failure")
        return original(*args, **kwargs)
    monkeypatch.setattr(service, "audit", fail)
    if expire:
        app.extensions["clock"].value += timedelta(minutes=30)
    with pytest.raises(RuntimeError, match="injected"):
        call(app, settle_expirations) if expire else call(app, release, 1, initial)
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, initial).status == "Active"
        assert db.get(WaitlistEntry, entry).status == "Waiting"
        assert db.scalar(select(func.count()).select_from(Reservation)) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent)) == 0


def test_retained_increment02_queue_is_reconciled_before_direct_request(app):
    entry = waiting(app, 2)
    denied = call(app, reserve, 3, vin(2))
    assert not denied.ok and "already has an active" in denied.message
    with app.extensions["db_session_factory"]() as db:
        assert db.get(WaitlistEntry, entry).status == "Promoted"
        assert db.scalar(select(Reservation.internal_user_id)) == 2


def test_no_independent_queue_timer(app):
    hold(app)
    for user in (2, 3, 4, 5, 6):
        assert call(app, join_waitlist, user, vin(2)).ok
    # Four allocations occur while the fifth waiter remains queued after two hours.
    app.extensions["clock"].value += timedelta(minutes=125)
    call(app, settle_expirations)
    with app.extensions["db_session_factory"]() as db:
        last = db.scalar(select(WaitlistEntry).where(WaitlistEntry.internal_user_id == 6))
        assert last.status == "Waiting" and last.ended_at is None
        assert last.queued_at == DEMO_NOW
