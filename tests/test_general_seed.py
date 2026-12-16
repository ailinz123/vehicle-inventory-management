from collections import Counter
from datetime import timedelta

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from werkzeug.datastructures import MultiDict

from inventory_app.access import can_access_vehicle, visibility_clause
from inventory_app.general_seed import seed_general
from inventory_app.inventory import inventory_statement, query_inventory
from inventory_app.models import (AuditEvent, Base, Customer, InternalUser, Organization,
                                  Reservation, SalesOrder, Vehicle, VehicleModel,
                                  VehicleVariant, WaitlistEntry)
from inventory_app.reservations import reserve, release
from inventory_app.seed import DEMO_NOW


class DemoClock:
    def now(self):
        return DEMO_NOW


@pytest.fixture
def general_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'general.sqlite'}")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        seed_general(db)
    yield engine
    engine.dispose()


def vin(number):
    return f"GDEM{number:013d}"


def test_general_counts_distribution_and_exact_visibility(general_db):
    expected = (("sh", 1, 32, 20, 68), ("hz", 33, 60, 17, 65),
                ("nj", 61, 84, 14, 62), ("sz", 85, 104, 12, 60),
                ("nb", 105, 120, 9, 57))
    all_vins = {vin(n) for n in range(1, 121)}
    regional = {vin(n) for _, first, last, local_count, _ in expected
                for n in range(first + local_count, last + 1)}
    with Session(general_db) as db:
        assert Counter(db.scalars(select(Organization.type))) == {
            "Region": 1, "City": 5, "Store": 10, "Warehouse": 5}
        assert Counter(db.scalars(select(InternalUser.role))) == {"Sales Consultant": 30, "Regional BA": 2}
        assert len(db.scalars(select(Customer)).all()) == 50
        assert len(db.scalars(select(VehicleModel)).all()) == 3
        assert len(db.scalars(select(VehicleVariant)).all()) == 9
        assert Counter(db.scalars(select(Vehicle.sharing_scope))) == {"Local": 72, "Regional": 48}
        assert set(db.scalars(select(Vehicle.vin))) == all_vins
        seen_sets = []
        for code, first, last, local_count, visible_count in expected:
            local = {vin(n) for n in range(first, first + local_count)}
            for account_number in range(1, 7):
                user = db.scalar(select(InternalUser).where(
                    InternalUser.account_key == f"sales.{code}.{account_number:02d}"))
                rows, _, errors = query_inventory(db, MultiDict(), DEMO_NOW, user)
                visible = {row.Vehicle.vin for row in rows}
                assert not errors
                assert visible == regional | local
                assert len(visible) == visible_count
                assert db.get(Organization, user.organization.parent_id).code.lower() == code
                for vehicle in db.scalars(select(Vehicle)):
                    assert can_access_vehicle(db, user, vehicle) == (vehicle.vin in visible)
            seen_sets.append(frozenset(visible))
            city_id = db.scalar(select(Organization.id).where(Organization.code == code.upper()))
            city_locations = select(Organization.id).where(Organization.parent_id == city_id)
            actual_city = set(db.scalars(select(Vehicle.vin).where(Vehicle.physical_location_id.in_(city_locations))))
            assert actual_city == {vin(n) for n in range(first, last + 1)}
        assert len(set(seen_sets)) == 5
        for ba in db.scalars(select(InternalUser).where(InternalUser.role == "Regional BA")):
            assert set(db.scalars(select(Vehicle.vin).where(visibility_clause(db, ba)))) == all_vins


def test_general_integrity_prices_and_states(general_db):
    with general_db.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert connection.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
    with Session(general_db) as db:
        rows = db.execute(inventory_statement(DEMO_NOW)).all()
        assert Counter(row.availability for row in rows) == {
            "Available": 91, "Reserved": 10, "Order Assigned": 5, "Blocked": 14}
        assert {row.Vehicle.purpose for row in rows} == {"Ordinary Stock", "Display", "Test Drive"}
        assert len({row.Vehicle.exterior_color for row in rows}) == 5
        assert len({row.Vehicle.interior_color for row in rows}) == 3
        assert len({row.option_total for row in rows}) > 4
        assert len({row.Vehicle.final_sale_price_minor for row in rows}) > 20
        for row in rows:
            vehicle = row.Vehicle
            assert row.option_total == vehicle.option_total_minor
            assert vehicle.final_sale_price_minor == (
                vehicle.variant.base_price_minor + row.option_total
                - (1500000 if vehicle.purpose == "Display" else 0))
            assert vehicle.base_sale_eligible == (vehicle.purpose != "Test Drive")
            assert vehicle.stock_entry_date <= DEMO_NOW.date()


def test_general_transaction_history_and_queue_admission(general_db):
    with Session(general_db) as db:
        reservations = db.scalars(select(Reservation)).all()
        queues = db.scalars(select(WaitlistEntry)).all()
        assert len(reservations) == 30
        assert Counter(q.status for q in queues) == {"Waiting": 13, "Withdrawn": 5, "Closed": 5}
        for reservation in reservations:
            assert reservation.expires_at - reservation.starts_at == timedelta(minutes=30)
            assert can_access_vehicle(db, reservation.user, reservation.vehicle)
            if reservation.status == "Active":
                assert reservation.starts_at <= DEMO_NOW < reservation.expires_at
            elif reservation.status == "Expired":
                assert reservation.ended_at == reservation.expires_at <= DEMO_NOW
            else:
                assert reservation.starts_at <= reservation.ended_at < reservation.expires_at
        for queue in queues:
            vehicle = db.get(Vehicle, queue.vehicle_vin)
            user = db.get(InternalUser, queue.internal_user_id)
            assert can_access_vehicle(db, user, vehicle)
            assert vehicle.base_sale_eligible
            holder = [r for r in reservations if r.vehicle_vin == queue.vehicle_vin
                      and r.starts_at <= queue.queued_at < (r.ended_at or r.expires_at)]
            assert len(holder) == 1
            assert holder[0].internal_user_id != queue.internal_user_id
            # At admission the user's resource allocation is within policy.
            occupied = sum(r.internal_user_id == user.id and r.starts_at <= queue.queued_at
                           < (r.ended_at or r.expires_at) for r in reservations)
            occupied += sum(q.internal_user_id == user.id and q.queued_at <= queue.queued_at
                            and (q.ended_at is None or q.ended_at > queue.queued_at) for q in queues)
            assert occupied <= 3
        for user in db.scalars(select(InternalUser)):
            locks = [r for r in reservations if r.internal_user_id == user.id and r.status == "Active"]
            waiting = [q for q in queues if q.internal_user_id == user.id and q.status == "Waiting"]
            assert len(locks) <= 1
            assert len(locks) + len(waiting) <= 3
        for order in db.scalars(select(SalesOrder)):
            source = db.get(Reservation, order.reservation_id)
            assert source.status == "Converted"
            assert order.vehicle_vin == source.vehicle_vin
            assert order.salesperson_id == source.internal_user_id
            assert order.sales_organization_id == source.user.organization_id
            assert order.vehicle_location_id == source.vehicle.physical_location_id
            assert order.price_snapshot_minor == source.vehicle.final_sale_price_minor
            assert order.ordered_at == source.ended_at
            assert not any(q.vehicle_vin == order.vehicle_vin and q.status == "Waiting" for q in queues)
        assert {"Reservation created", "Reservation released", "Reservation expired", "Waitlist joined",
                "Waitlist withdrawn", "Waitlist closed", "Order assigned"} <= set(db.scalars(select(AuditEvent.event_type)))


def test_general_scenarios_use_existing_reservation_engine(general_db):
    with Session(general_db) as db:
        users = {u.account_key: u.id for u in db.scalars(select(InternalUser))}
        active = db.scalar(select(Reservation.id).where(
            Reservation.vehicle_vin == vin(1), Reservation.status == "Active"))
    clock = DemoClock()
    assert "cooldown" in reserve(general_db, clock, users["sales.sh.04"], vin(2)).message
    assert "cooldown" in reserve(general_db, clock, users["sales.sh.05"], vin(3)).message
    assert reserve(general_db, clock, users["sales.sh.06"], vin(4)).ok
    assert reserve(general_db, clock, users["sales.hz.06"], vin(6)).status == 404
    assert "three-resource" in reserve(general_db, clock, users["ba.east.01"], vin(6)).message
    assert release(general_db, clock, users["sales.sh.01"], active).ok
    assert "already has an active reservation" in reserve(general_db, clock, users["ba.east.02"], vin(1)).message
    with Session(general_db) as db:
        assert db.get(Reservation, active).status == "Released"
        assert len(db.scalars(select(WaitlistEntry).where(
            WaitlistEntry.vehicle_vin == vin(1), WaitlistEntry.status == "Waiting")).all()) == 1
        assert db.scalar(select(Reservation.internal_user_id).where(
            Reservation.vehicle_vin == vin(1), Reservation.status == "Active")) == users["sales.sh.03"]


def test_general_seed_is_deterministic_and_controlled_fixture_unchanged(general_db, tmp_path):
    from inventory_app.seed import initialize_database

    second = create_engine(f"sqlite:///{tmp_path / 'second.sqlite'}")
    controlled = create_engine(f"sqlite:///{tmp_path / 'controlled.sqlite'}")
    try:
        assert initialize_database(second, dataset="general")
        assert initialize_database(second, dataset="general") is False
        with general_db.connect() as one, second.connect() as two:
            for table in Base.metadata.sorted_tables:
                if table.name in ("demo_state", "database_mode"):
                    continue  # Clock/generation and mode identity are initialized separately from seed data.
                statement = select(table).order_by(*table.primary_key.columns)
                assert one.execute(statement).all() == two.execute(statement).all()
        assert initialize_database(controlled)
        with Session(controlled) as db:
            assert set(db.scalars(select(Vehicle.vin))) == {f"DEMO000000000{n:04d}" for n in range(1, 9)}
            assert set(db.scalars(select(InternalUser.account_key))) == {"sales.sh", "sales.hz", "ba.east"}
            assert len(db.scalars(select(Reservation)).all()) == 3
    finally:
        second.dispose()
        controlled.dispose()
