"""Order conversion, snapshot integrity, time boundaries and real SQLite races."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from inventory_app import create_app, orders
from inventory_app.demo import advance_clock
from inventory_app.models import (AuditEvent, Base, Customer, DemoState, InternalUser,
                                  Reservation, SalesOrder, Vehicle, WaitlistEntry)
from inventory_app.orders import submit_order, validate_order_code
from inventory_app.reservations import join_waitlist, release, reserve
from inventory_app.seed import DEMO_NOW, initialize_database


CODE = "DEMO-RESERVED-0002"
VIN = "DEMO0000000000002"


@pytest.fixture
def app(tmp_path):
    application = create_app({"TESTING": True, "SECRET_KEY": "test", "DEMO_MODE": True,
                              "DATABASE_URL": "sqlite:///" + str(tmp_path / "orders.sqlite")})
    initialize_database(application.extensions["db_engine"])
    with application.extensions["db_session_factory"]() as db, db.begin():
        db.add(Customer(id=2, account_key="customer.second", display_name="Second Customer"))
    yield application
    application.extensions["db_engine"].dispose()


def submit(app, customer=1, code=CODE, **kwargs):
    return submit_order(app.extensions["db_engine"], app.extensions["clock"], customer, code, **kwargs)


def call(app, operation, *args):
    return operation(app.extensions["db_engine"], app.extensions["clock"], *args)


def snapshot(app):
    with app.extensions["db_engine"].connect() as connection:
        return {table.name: connection.execute(select(table).order_by(*table.primary_key.columns)).all()
                for table in Base.metadata.sorted_tables}


def set_time(app, when):
    with app.extensions["db_session_factory"]() as db, db.begin():
        db.get(DemoState, 1).current_time = when


def test_preview_does_not_consume_extend_or_bind_customer(app):
    before = snapshot(app)
    with app.extensions["db_session_factory"]() as db:
        for customer in (1, 2):
            reservation, error = validate_order_code(db, customer, "  " + CODE + "  ", DEMO_NOW)
            assert error is None and reservation.id == 1
            assert reservation.expires_at == DEMO_NOW + timedelta(minutes=20)
    assert snapshot(app) == before
    assert submit(app, customer=2).ok


def test_success_snapshots_current_price_owner_organization_location_and_audits(app):
    # Simulate upstream/current master values changing before the final transaction.
    with app.extensions["db_session_factory"]() as db, db.begin():
        db.get(InternalUser, 1).organization_id = 6
        vehicle = db.get(Vehicle, VIN)
        vehicle.final_sale_price_minor = 30123456
        vehicle.physical_location_id = 7
    result = submit(app)
    assert result.ok and result.order_id and result.order_number.startswith("ORD-")
    with app.extensions["db_session_factory"]() as db:
        order = db.get(SalesOrder, result.order_id)
        assert (order.customer_id, order.salesperson_id, order.sales_organization_id,
                order.vehicle_location_id, order.price_snapshot_minor, order.currency) == (1, 1, 6, 7, 30123456, "CNY")
        assert order.order_number == result.order_number and order.ordered_at == DEMO_NOW
        assert order.status == "Assigned" and order.reservation_id == 1
        reservation = db.get(Reservation, 1)
        assert reservation.status == "Converted" and reservation.ended_at == DEMO_NOW
        assert reservation.order_code == CODE  # Preserved history; status invalidates the code.
        assert db.get(Vehicle, VIN).physical_location_id == 7
        events = db.scalars(select(AuditEvent).where(AuditEvent.sales_order_id == order.id)).all()
        assert {e.event_type for e in events} == {"Order created", "Reservation converted", "Waitlist closed"}
        assert all(e.customer_actor_id == 1 and e.event_at == DEMO_NOW and e.outcome == "Success" for e in events)
        assert next(e for e in events if e.event_type == "Waitlist closed").reason == "VEHICLE_ORDERED"
    with app.extensions["db_session_factory"]() as db, db.begin():
        db.get(Vehicle, VIN).final_sale_price_minor += 10000
        db.get(Vehicle, VIN).physical_location_id = 5
        db.get(InternalUser, 1).organization_id = 4
    with app.extensions["db_session_factory"]() as db:
        order = db.get(SalesOrder, result.order_id)
        assert (order.price_snapshot_minor, order.sales_organization_id, order.vehicle_location_id) == (30123456, 6, 7)


def test_close_only_remaining_waiters_and_preserve_all_terminal_history(app):
    assert call(app, join_waitlist, 2, VIN).ok
    with app.extensions["db_session_factory"]() as db, db.begin():
        for status in ("Withdrawn", "Skipped", "Promoted", "Closed"):
            db.add(WaitlistEntry(vehicle_vin=VIN, internal_user_id=2,
                                queued_at=DEMO_NOW - timedelta(days=2),
                                ended_at=DEMO_NOW - timedelta(days=2) + timedelta(minutes=1),
                                status=status, end_reason="Historical " + status))
    before = snapshot(app)
    assert submit(app).ok
    with app.extensions["db_session_factory"]() as db:
        assert db.scalar(select(func.count()).select_from(WaitlistEntry).where(
            WaitlistEntry.vehicle_vin == VIN, WaitlistEntry.status == "Waiting")) == 0
        entries = db.scalars(select(WaitlistEntry).where(WaitlistEntry.vehicle_vin == VIN)).all()
        closed = [entry for entry in entries if entry.end_reason == "VEHICLE_ORDERED"]
        assert len(closed) == 2 and all(entry.ended_at == DEMO_NOW for entry in closed)
        assert sum(entry.end_reason.startswith("Historical") for entry in entries) == 4
        assert db.get(Reservation, 2).status == "Converted"
        assert db.get(Reservation, 3).status == "Expired"
        assert db.get(WaitlistEntry, 2).end_reason == "Vehicle ordered"
        assert db.scalar(select(func.count()).select_from(Reservation)) == len(before["reservation"])


@pytest.mark.parametrize("code,fragment", [
    ("", "Enter a valid"), ("x" * 81, "80 characters"), (None, "Enter a valid"),
    ("UNKNOWN-SECRET-CODE", "invalid"), ("DEMO-EXPIRED-0007", "expired"),
    ("DEMO-CONSUMED-0003", "already been used"),
])
def test_invalid_and_terminal_codes_do_not_create_orders_or_leak_code_in_audit(app, code, fragment):
    result = submit(app, code=code)
    assert not result.ok and fragment in result.message
    with app.extensions["db_session_factory"]() as db:
        assert db.scalar(select(func.count()).select_from(SalesOrder)) == 1
        event = db.scalar(select(AuditEvent).order_by(AuditEvent.id.desc()))
        assert event.event_type == "Order submission rejected" and event.outcome == "Rejected"
        assert not code or code not in (event.reason or "") + (event.object_reference or "")


def test_released_code_and_preview_then_release_are_rejected(app):
    with app.extensions["db_session_factory"]() as db:
        assert validate_order_code(db, 1, CODE, DEMO_NOW)[1] is None
    assert call(app, release, 1, 1).ok
    result = submit(app)
    assert not result.ok and "released" in result.message
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, 1).status == "Released"
        assert db.get(WaitlistEntry, 1).status == "Promoted"


@pytest.mark.parametrize("offset,allowed", [(timedelta(microseconds=-1), True), (timedelta(0), False)])
def test_new_reservation_exact_thirty_minute_boundary(app, offset, allowed):
    result = call(app, reserve, 2, "DEMO0000000000006")
    assert result.ok
    with app.extensions["db_session_factory"]() as db:
        reservation = db.get(Reservation, result.reservation_id)
        code = reservation.order_code
        assert reservation.expires_at == DEMO_NOW + timedelta(minutes=30)
        assert validate_order_code(db, 1, code, DEMO_NOW)[1] is None
    set_time(app, DEMO_NOW + timedelta(minutes=30) + offset)
    order = submit(app, code=code)
    assert order.ok is allowed
    with app.extensions["db_session_factory"]() as db:
        reservation = db.get(Reservation, result.reservation_id)
        assert reservation.status == ("Converted" if allowed else "Expired")
        assert reservation.ended_at == DEMO_NOW + timedelta(minutes=30) + (offset if allowed else timedelta(0))


def test_late_submission_preserves_complete_expiry_allocation_history(app):
    set_time(app, DEMO_NOW + timedelta(hours=1))
    assert "expired" in submit(app).message
    with app.extensions["db_session_factory"]() as db:
        original = db.get(Reservation, 1)
        promoted = db.scalar(select(Reservation).where(Reservation.source_waitlist_entry_id == 1))
        assert original.ended_at == DEMO_NOW + timedelta(minutes=20)
        assert promoted.status == "Expired" and promoted.ended_at == DEMO_NOW + timedelta(minutes=50)
        assert db.scalar(select(func.count()).select_from(SalesOrder)) == 1


@pytest.mark.parametrize("cause", ["customer", "generation", "blocked", "not_started"])
def test_revalidation_denies_invalid_customer_stale_generation_and_changed_vehicle(app, cause):
    with app.extensions["db_session_factory"]() as db, db.begin():
        assert validate_order_code(db, 1, CODE, DEMO_NOW)[1] is None
        if cause == "blocked":
            db.get(Vehicle, VIN).base_sale_eligible = False
        elif cause == "not_started":
            db.get(Reservation, 1).starts_at = DEMO_NOW + timedelta(minutes=1)
    before = snapshot(app)
    result = submit(app, customer=999 if cause == "customer" else 1,
                    expected_generation="stale" if cause == "generation" else None)
    assert not result.ok
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, 1).status == "Active"
        assert db.scalar(select(func.count()).select_from(SalesOrder)) == 1
    if cause in ("customer", "generation"):
        assert snapshot(app) == before


def test_duplicate_submit_keeps_one_order_and_original_result(app):
    first = submit(app)
    second = submit(app)
    assert first.ok and not second.ok and "already been used" in second.message
    with app.extensions["db_session_factory"]() as db:
        found = db.scalars(select(SalesOrder).where(SalesOrder.vehicle_vin == VIN)).all()
        assert len(found) == 1 and found[0].order_number == first.order_number


def test_existing_order_blocks_an_inconsistent_legacy_active_reservation(app):
    with app.extensions["db_session_factory"]() as db, db.begin():
        db.add(Reservation(vehicle_vin="DEMO0000000000003", internal_user_id=2,
                           starts_at=DEMO_NOW, expires_at=DEMO_NOW + timedelta(minutes=30),
                           status="Active", order_code="LEGACY-ACTIVE-SOLD"))
    result = submit(app, code="LEGACY-ACTIVE-SOLD")
    assert not result.ok and "already been assigned" in result.message
    with app.extensions["db_session_factory"]() as db:
        assert db.scalar(select(func.count()).select_from(SalesOrder)) == 1
        assert db.get(Reservation, 2).status == "Converted"


def test_unique_order_number_collision_rolls_back_without_consuming_code(app, monkeypatch):
    before = snapshot(app)
    monkeypatch.setattr(orders, "uuid4", lambda: SimpleNamespace(hex="DEMO-000001"))
    result = submit(app)
    assert not result.ok and result.status == 409
    assert snapshot(app) == before


def race(*operations):
    barrier = Barrier(len(operations))
    def run(operation):
        barrier.wait()
        return operation()
    with ThreadPoolExecutor(max_workers=len(operations)) as pool:
        return list(pool.map(run, operations))


@pytest.mark.parametrize("customers", [(1, 1), (1, 2)])
def test_concurrent_same_or_different_customers_cannot_double_sell(app, customers):
    results = race(*(lambda customer=customer: submit(app, customer) for customer in customers))
    assert sum(result.ok for result in results) == 1
    with app.extensions["db_session_factory"]() as db:
        assert db.scalar(select(func.count()).select_from(SalesOrder).where(SalesOrder.vehicle_vin == VIN)) == 1
        assert db.get(Reservation, 1).status == "Converted"
        assert db.get(WaitlistEntry, 1).status == "Closed"


def test_order_racing_release_commits_only_the_valid_winner(app):
    order_result, release_result = race(lambda: submit(app), lambda: call(app, release, 1, 1))
    assert order_result.ok != release_result.ok
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, 1).status == ("Converted" if order_result.ok else "Released")
        assert db.get(WaitlistEntry, 1).status == ("Closed" if order_result.ok else "Promoted")
        sold = db.scalar(select(SalesOrder).where(SalesOrder.vehicle_vin == VIN))
        active = db.scalar(select(Reservation).where(Reservation.vehicle_vin == VIN, Reservation.status == "Active"))
        assert (sold is not None) == order_result.ok
        assert (active is None) == order_result.ok


def test_order_racing_demo_expiry_uses_serialized_clock_and_never_reallocates_sold_vin(app):
    with app.extensions["db_session_factory"]() as db:
        generation = db.get(DemoState, 1).generation
    order_result, clock_result = race(
        lambda: submit(app),
        lambda: advance_clock(app.extensions["db_engine"], True, "customer", 2, generation,
                              delta=timedelta(minutes=20)))
    assert clock_result.ok
    with app.extensions["db_session_factory"]() as db:
        assert db.get(DemoState, 1).current_time == DEMO_NOW + timedelta(minutes=20)
        assert db.get(Reservation, 1).status == ("Converted" if order_result.ok else "Expired")
        assert db.get(WaitlistEntry, 1).status == ("Closed" if order_result.ok else "Promoted")
        active = db.scalar(select(Reservation.id).where(Reservation.vehicle_vin == VIN, Reservation.status == "Active"))
        assert (active is None) == order_result.ok


def test_order_audit_failure_rolls_back_insert_conversion_queue_and_retry_succeeds(app, monkeypatch):
    before = snapshot(app)
    original = orders._audit_order
    def fail_on_queue(*args, **kwargs):
        original(*args, **kwargs)
        if args[3] == "Waitlist closed":
            raise RuntimeError("Injected audit storage failure")
    monkeypatch.setattr(orders, "_audit_order", fail_on_queue)
    with pytest.raises(RuntimeError, match="Injected"):
        submit(app)
    assert snapshot(app) == before
    with app.extensions["db_session_factory"]() as db:
        assert validate_order_code(db, 1, CODE, DEMO_NOW)[1] is None
    monkeypatch.setattr(orders, "_audit_order", original)
    assert submit(app).ok
