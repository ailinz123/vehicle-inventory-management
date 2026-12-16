from datetime import timedelta

import pytest
from sqlalchemy import create_engine, event, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from inventory_app.models import (AuditEvent, EquipmentOption, InternalUser, Reservation,
                                  SalesOrder, Vehicle, VehicleOption, WaitlistEntry)
from inventory_app.seed import DEMO_NOW, initialize_database


@pytest.fixture
def database(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'model-test.sqlite'}")

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    initialize_database(engine)
    yield engine
    engine.dispose()


def active_reservation(vin="DEMO0000000000001", user=3, code="NEW-CODE"):
    return Reservation(vehicle_vin=vin, internal_user_id=user, starts_at=DEMO_NOW,
                       expires_at=DEMO_NOW + timedelta(minutes=30), status="Active", order_code=code)


@pytest.mark.parametrize("vin,user,code", [
    ("DEMO0000000000002", 3, "NEW"),  # same active VIN
    ("DEMO0000000000001", 1, "NEW"),  # same active user
    ("DEMO0000000000001", 3, "DEMO-CONSUMED-0003"),  # historical code
    ("NONEXISTENT0000000", 3, "NEW"),  # missing vehicle
    ("DEMO0000000000001", 999, "NEW"),  # missing user
])
def test_reservation_uniqueness_and_foreign_keys(database, vin, user, code):
    with Session(database) as session, pytest.raises(IntegrityError):
        session.add(active_reservation(vin, user, code))
        session.commit()


def test_waiting_unique_but_history_retained(database):
    with Session(database) as session:
        session.add(WaitlistEntry(vehicle_vin="DEMO0000000000002", internal_user_id=3,
                                 queued_at=DEMO_NOW - timedelta(days=1), ended_at=DEMO_NOW - timedelta(days=1),
                                 status="Withdrawn", end_reason="Owner withdrawal"))
        session.commit()
        session.add(WaitlistEntry(vehicle_vin="DEMO0000000000002", internal_user_id=3,
                                 queued_at=DEMO_NOW, status="Waiting"))
        with pytest.raises(IntegrityError):
            session.commit()


@pytest.mark.parametrize("changes", [
    {"status": "Unknown"},
    {"expires_at": DEMO_NOW - timedelta(minutes=1)},
    {"ended_at": DEMO_NOW},
    {"status": "Expired", "ended_at": DEMO_NOW},
    {"status": "Released", "ended_at": DEMO_NOW + timedelta(minutes=30)},
    {"status": "Converted", "ended_at": None},
])
def test_reservation_state_and_time_constraints(database, changes):
    with Session(database) as session, pytest.raises(IntegrityError):
        record = active_reservation()
        for key, value in changes.items():
            setattr(record, key, value)
        session.add(record)
        session.commit()


@pytest.mark.parametrize("model,identifier,changes", [
    (Vehicle, "DEMO0000000000001", {"final_sale_price_minor": -1}),
    (Vehicle, "DEMO0000000000001", {"purpose": "In Transit"}),
    (EquipmentOption, 1, {"standard_price_minor": -1}),
    (InternalUser, 1, {"role": "Administrator"}),
    (WaitlistEntry, 1, {"status": "Skipped", "ended_at": DEMO_NOW, "end_reason": ""}),
    (WaitlistEntry, 1, {"ended_at": DEMO_NOW}),
    (SalesOrder, 1, {"currency": "USD"}),
    (SalesOrder, 1, {"status": "Cancelled"}),
    (SalesOrder, 1, {"price_snapshot_minor": -1}),
    (AuditEvent, 1, {"actor_type": "System"}),
    (AuditEvent, 1, {"outcome": "Failure", "reason": None}),
])
def test_invalid_record_updates(database, model, identifier, changes):
    with Session(database) as session, pytest.raises(IntegrityError):
        record = session.get(model, identifier)
        for key, value in changes.items():
            setattr(record, key, value)
        session.commit()


def test_vehicle_option_price_and_duplicate_constraint(database):
    with Session(database) as session:
        vehicle = session.get(Vehicle, "DEMO0000000000008")
        assert vehicle.option_total_minor == 400000
        assert vehicle.options[0].option.standard_price_minor == 600000
        assert vehicle.final_sale_price_minor == 28890000
        assert session.get(Vehicle, "DEMO0000000000007").option_total_minor == 0
    with Session(database) as session, pytest.raises(IntegrityError):
        session.add(VehicleOption(vehicle_vin="DEMO0000000000008", option_id=2, actual_price_minor=1))
        session.commit()


@pytest.mark.parametrize("field,value", [
    ("order_number", "ORD-DEMO-000001"),
    ("vehicle_vin", "DEMO0000000000003"),
    ("reservation_id", 2),
])
def test_order_uniqueness(database, field, value):
    with Session(database) as session:
        source = active_reservation()
        session.add(source)
        session.flush()
        values = dict(order_number="SECOND-ORDER", vehicle_vin="DEMO0000000000001",
                      reservation_id=source.id, customer_id=1, salesperson_id=3,
                      sales_organization_id=1, vehicle_location_id=5,
                      price_snapshot_minor=25390000, ordered_at=DEMO_NOW, status="Assigned")
        values[field] = value
        session.add(SalesOrder(**values))
        with pytest.raises(IntegrityError):
            session.commit()


def test_initialization_is_repeatable_and_reset_explicit(database):
    with Session(database) as session, session.begin():
        session.execute(update(InternalUser).where(InternalUser.id == 1).values(display_name="Retained change"))
    assert initialize_database(database) is False
    with Session(database) as session:
        assert session.get(InternalUser, 1).display_name == "Retained change"
        assert session.scalar(select(func.count()).select_from(Vehicle)) == 8
        reservation = session.get(Reservation, 1)
        assert reservation.starts_at <= DEMO_NOW < reservation.expires_at
    assert initialize_database(database, reset=True) is True
    with Session(database) as session:
        assert session.get(InternalUser, 1).display_name == "Alex Chen"
        assert session.scalar(select(func.count()).select_from(Vehicle)) == 8


def test_referenced_master_deletion_is_rejected(database):
    with Session(database) as session, pytest.raises(IntegrityError):
        session.delete(session.get(InternalUser, 1))
        session.commit()
