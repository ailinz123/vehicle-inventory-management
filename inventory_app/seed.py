"""Explicit, repeatable initialization of fictional local demonstration data."""
from datetime import date, datetime, timedelta
from uuid import uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .migrations import upgrade_schema
from .database_mode import mode_name, validate_initialization_mode

from .models import (AuditEvent, Base, Customer, DatabaseMode, DemoState, EquipmentOption, InternalUser,
                     Organization, Reservation, SalesOrder, Vehicle, VehicleModel,
                     VehicleOption, VehicleVariant, WaitlistEntry)


DEMO_NOW = datetime(2026, 12, 8, 12, 0)


def ensure_demo_state(session, dataset):
    if session.get(DemoState, 1) is None:
        session.add(DemoState(id=1, current_time=DEMO_NOW, dataset=dataset, generation=uuid4().hex))
        session.flush()


def seed_dataset(session, dataset):
    if dataset == "general":
        from .general_seed import seed_general
        seed_general(session)
    elif dataset == "controlled":
        seed_controlled(session)
    else:
        raise ValueError("Unknown dataset. Choose controlled or general.")


def replace_scenario(session, dataset, *, seeder=None):
    """Shared HTTP/CLI reset body; caller owns validation, backup, and transaction."""
    for table in reversed(Base.metadata.sorted_tables):
        if table.name not in ("demo_state", "database_mode"):
            session.execute(delete(table))
    session.expunge_all()
    (seeder or seed_dataset)(session, dataset)
    ensure_demo_state(session, dataset)
    state = session.get(DemoState, 1)
    state.current_time = DEMO_NOW
    state.dataset = dataset
    state.generation = uuid4().hex
    session.add(AuditEvent(event_at=DEMO_NOW, recorded_at=DEMO_NOW, actor_type="System",
                           object_reference="demo_state:1", event_type="Demo scenario reset", outcome="Success"))


def initialize_database(engine, reset=False, dataset="controlled", *, demo_mode=True, before_reset=None):
    """Explicit atomic initialization/upgrade/reset; startup never calls this."""
    if dataset not in ("controlled", "general"):
        raise ValueError("Unknown dataset. Choose controlled or general.")
    if reset and not demo_mode:
        raise ValueError("Scenario reset is available only in Demo Mode.")
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            validate_initialization_mode(connection, demo_mode)
            # Backup sees the committed pre-reset snapshot, while the writer lock
            # prevents another transaction from changing it before replacement.
            if reset and before_reset is not None:
                before_reset()
            Base.metadata.create_all(connection)
            upgrade_schema(connection)
            with Session(bind=connection) as session:
                if session.get(DatabaseMode, 1) is None:
                    session.add(DatabaseMode(id=1, mode=mode_name(demo_mode)))
                    session.flush()
                created = True
                if reset:
                    replace_scenario(session, dataset)
                elif session.scalar(select(func.count()).select_from(Organization)):
                    existing = "general" if session.scalar(select(Vehicle.vin).where(
                        Vehicle.vin.like("GDEM%")).limit(1)) else "controlled"
                    ensure_demo_state(session, existing)
                    created = False
                else:
                    seed_dataset(session, dataset)
                    ensure_demo_state(session, dataset)
                session.flush()
                connection.commit()
            return created
        except Exception:
            connection.rollback()
            raise


def seed_controlled(session):
    """Original controlled fixture, reused unchanged for atomic scenario resets."""
    session.add_all([
        Organization(id=1, code="EAST", name="East Region", type="Region"),
    ])
    session.flush()
    session.add_all([
        Organization(id=2, code="SH", name="Shanghai", type="City", parent_id=1),
        Organization(id=3, code="HZ", name="Hangzhou", type="City", parent_id=1),
    ])
    session.flush()
    session.add_all([
        Organization(id=4, code="SH-STORE", name="Shanghai Central Store", type="Store", parent_id=2),
        Organization(id=5, code="SH-WH", name="Shanghai Warehouse", type="Warehouse", parent_id=2),
        Organization(id=6, code="HZ-STORE", name="Hangzhou Lakeside Store", type="Store", parent_id=3),
        Organization(id=7, code="HZ-WH", name="Hangzhou Warehouse", type="Warehouse", parent_id=3),
    ])
    session.flush()
    session.add_all([
        InternalUser(id=1, account_key="sales.sh", display_name="Alex Chen", role="Sales Consultant", organization_id=4),
        InternalUser(id=2, account_key="sales.hz", display_name="Morgan Lin", role="Sales Consultant", organization_id=6),
        InternalUser(id=3, account_key="ba.east", display_name="Jordan Wu", role="Regional BA", organization_id=1),
        Customer(id=1, account_key="customer.demo", display_name="Taylor Wang"),
        VehicleModel(id=1, model_code="AURORA", model_name="Aurora Sedan", model_year=2026),
        VehicleModel(id=2, model_code="SUMMIT", model_name="Summit SUV", model_year=2026),
        VehicleModel(id=3, model_code="AURORA", model_name="Aurora Sedan", model_year=2025),
        EquipmentOption(id=1, option_code="PANORAMA", name="Panoramic roof", standard_price_minor=800000),
        EquipmentOption(id=2, option_code="AUDIO", name="Premium audio", standard_price_minor=600000),
        EquipmentOption(id=3, option_code="WHEELS", name="20-inch alloy wheels", standard_price_minor=500000),
    ])
    session.flush()
    session.add_all([
        VehicleVariant(id=1, model_id=1, variant_code="RANGE", variant_name="Long Range", drive_type="RWD", battery_capacity_wh=75000, base_price_minor=23990000),
        VehicleVariant(id=2, model_id=1, variant_code="PERF", variant_name="Performance", drive_type="AWD", battery_capacity_wh=90000, base_price_minor=29990000),
        VehicleVariant(id=3, model_id=2, variant_code="TOUR", variant_name="Touring", drive_type="AWD", battery_capacity_wh=100000, base_price_minor=32990000),
        VehicleVariant(id=4, model_id=3, variant_code="RANGE", variant_name="Long Range", drive_type="RWD", battery_capacity_wh=70000, base_price_minor=21990000),
    ])
    session.flush()
    rows = [
        # variant, location, purpose, eligibility, exterior, interior, final CNY minor, options
        (1, 5, "Ordinary Stock", True, "Pearl White", "Black", 25390000, [(1, 800000), (2, 600000)]),
        (2, 6, "Ordinary Stock", True, "Ocean Blue", "Ivory", 30490000, [(3, 500000)]),
        (3, 7, "Ordinary Stock", True, "Graphite", "Black", 33790000, [(1, 800000)]),
        (1, 4, "Test Drive", False, "Pearl White", "Black", 23990000, []),
        (1, 6, "Display", True, "Crimson", "Ivory", 23290000, [(1, 800000)]),
        (3, 5, "Ordinary Stock", True, "Forest Green", "Tan", 34390000, [(1, 800000), (2, 600000)]),
        (4, 7, "Ordinary Stock", True, "Graphite", "Black", 21990000, []),
        (2, 4, "Display", True, "Ocean Blue", "Black", 28890000, [(2, 400000)]),
    ]
    for number, row in enumerate(rows, 1):
        variant, location, purpose, eligible, exterior, interior, price, options = row
        vehicle = Vehicle(vin=f"DEMO000000000{number:04d}", variant_id=variant,
                          physical_location_id=location, purpose=purpose,
                          sharing_scope="Local" if number in (1, 5) else "Regional",
                          base_sale_eligible=eligible, exterior_color=exterior,
                          interior_color=interior, final_sale_price_minor=price,
                          stock_entry_date=date(2026, 11, number + 1))
        vehicle.options = [VehicleOption(option_id=option_id, actual_price_minor=amount)
                           for option_id, amount in options]
        session.add(vehicle)
    session.flush()
    session.add_all([
        Reservation(id=1, vehicle_vin="DEMO0000000000002", internal_user_id=1,
                    starts_at=DEMO_NOW - timedelta(minutes=10), expires_at=DEMO_NOW + timedelta(minutes=20),
                    status="Active", order_code="DEMO-RESERVED-0002"),
        Reservation(id=2, vehicle_vin="DEMO0000000000003", internal_user_id=2,
                    starts_at=DEMO_NOW - timedelta(hours=2), expires_at=DEMO_NOW - timedelta(minutes=90),
                    ended_at=DEMO_NOW - timedelta(minutes=110), status="Converted", order_code="DEMO-CONSUMED-0003"),
        Reservation(id=3, vehicle_vin="DEMO0000000000007", internal_user_id=1,
                    starts_at=DEMO_NOW - timedelta(days=2), expires_at=DEMO_NOW - timedelta(days=2) + timedelta(minutes=30),
                    ended_at=DEMO_NOW - timedelta(days=2) + timedelta(minutes=30), status="Expired", order_code="DEMO-EXPIRED-0007"),
        WaitlistEntry(id=1, vehicle_vin="DEMO0000000000002", internal_user_id=3,
                      queued_at=DEMO_NOW - timedelta(minutes=5), status="Waiting"),
        WaitlistEntry(id=2, vehicle_vin="DEMO0000000000003", internal_user_id=3,
                      queued_at=DEMO_NOW - timedelta(minutes=115), ended_at=DEMO_NOW - timedelta(minutes=110),
                      status="Closed", end_reason="Vehicle ordered"),
    ])
    session.flush()
    session.add(SalesOrder(id=1, order_number="ORD-DEMO-000001", vehicle_vin="DEMO0000000000003",
                           reservation_id=2, customer_id=1, salesperson_id=2,
                           sales_organization_id=6, vehicle_location_id=7,
                           price_snapshot_minor=33790000, currency="CNY",
                           ordered_at=DEMO_NOW - timedelta(minutes=110), status="Assigned"))
    session.flush()
    session.add(AuditEvent(event_at=DEMO_NOW - timedelta(minutes=110), recorded_at=DEMO_NOW - timedelta(minutes=110),
                           actor_type="Customer", customer_actor_id=1, vehicle_vin="DEMO0000000000003",
                           reservation_id=2, sales_order_id=1, event_type="Order assigned", outcome="Success"))
