from datetime import timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from inventory_app.analytics import build_overview, city_for
from inventory_app.models import Base, InternalUser, Organization, SalesOrder, Vehicle, VehicleOption, WaitlistEntry
from inventory_app.reservations import process_due
from inventory_app.seed import DEMO_NOW, initialize_database


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    initialize_database(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_controlled_metrics_use_business_entities(db):
    result = build_overview(db, DEMO_NOW, {})
    m = result["metrics"]
    assert m["state_counts"] == {"Available": 5, "Reserved": 1, "Order Assigned": 1, "Blocked": 1}
    assert m["reservation_rate"] == 1 / 6
    assert (m["active_reservations"], m["waiting_entries"]) == (1, 1)
    assert (m["order_count"], m["order_amount_minor"]) == (1, 33790000)
    assert m["conversion_rate"] == 0.5
    assert m["promotion_rate"] == 0
    assert m["average_wait_seconds"] is None
    assert (m["same_city_orders"], m["cross_city_orders"], m["regional_level_orders"]) == (1, 0, 0)
    assert m["cross_city_ratio"] == 0
    assert "order_code" not in repr(result)


def test_empty_database_zero_denominators():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        m = build_overview(session, DEMO_NOW, {})["metrics"]
        for name in ("reservation_rate", "conversion_rate", "promotion_rate", "average_wait_seconds", "cross_city_ratio"):
            assert m[name] is None
        assert m["order_count"] == m["inventory_total"] == 0
    engine.dispose()


def test_snapshot_cities_and_prices_not_current_user_or_vehicle(db):
    order = db.get(SalesOrder, 1)
    db.get(InternalUser, 2).organization_id = 4
    db.get(Vehicle, order.vehicle_vin).physical_location_id = 5
    db.get(Vehicle, order.vehicle_vin).final_sale_price_minor = 1
    db.flush()
    assert build_overview(db, DEMO_NOW, {})["metrics"]["same_city_orders"] == 1
    order.sales_organization_id = 4
    db.flush()
    m = build_overview(db, DEMO_NOW, {})["metrics"]
    assert m["cross_city_orders"] == 1 and m["cross_city_ratio"] == 1
    assert m["order_amount_minor"] == 33790000
    order.salesperson_id = 3
    order.sales_organization_id = 1
    db.flush()
    m = build_overview(db, DEMO_NOW, {})["metrics"]
    assert m["regional_level_orders"] == 1 and m["cross_city_ratio"] is None


def test_structure_filters_combine_without_changing_kpis(db):
    result = build_overview(db, DEMO_NOW, {"city_id": "2", "model_id": "1", "variant_id": "1",
                                        "options_min": "14000", "options_max": "14000",
                                        "age_min": "36", "age_max": "36"})
    assert result["structure"]["total"] == 1
    assert result["structure"]["cities"] == [{"label": "Shanghai", "count": 1}]
    assert result["metrics"]["inventory_total"] == 8
    assert result["metrics"]["order_count"] == 1
    assert build_overview(db, DEMO_NOW, {"options_min": "14000.01"})["structure"]["total"] == 0


@pytest.mark.parametrize("args", [{"city_id": "999"}, {"model_id": "x"}, {"variant_id": "-1"},
    {"options_min": "NaN"}, {"options_max": "Infinity"}, {"options_min": "-1"},
    {"options_min": "0.001"}, {"options_max": "10000000000"},
    {"options_min": "5", "options_max": "4"}, {"age_min": "-1"},
    {"age_max": "1.1"}, {"age_min": "5", "age_max": "4"}])
def test_invalid_filters_fail_closed(db, args):
    with pytest.raises(ValueError):
        build_overview(db, DEMO_NOW, args)


def test_promotions_and_wait_duration_follow_business_clock(db):
    target = DEMO_NOW + timedelta(minutes=20)
    process_due(db, target)
    m = build_overview(db, target, {})["metrics"]
    assert m["waiting_entries"] == 0
    assert m["active_reservations"] == 1
    assert m["promotion_rate"] == 0.5
    assert m["average_wait_seconds"] == 25 * 60
    assert m["conversion_rate"] == pytest.approx(1 / 3)
    later = DEMO_NOW + timedelta(days=1)
    process_due(db, later)
    m = build_overview(db, later, {})["metrics"]
    assert m["active_reservations"] == 0
    assert m["conversion_rate"] == 0.25
    assert m["average_wait_seconds"] == 25 * 60


def test_calendar_age_bins_include_future_and_advance(db):
    vehicles = list(db.scalars(select(Vehicle).order_by(Vehicle.vin)))
    for vehicle, age in zip(vehicles, (-1, 30, 31, 90, 91, 180, 365, 366)):
        vehicle.stock_entry_date = DEMO_NOW.date() - timedelta(days=age)
    db.flush()
    rows = build_overview(db, DEMO_NOW, {"availability": "all"})["structure"]["stock_ages"]
    assert [row["count"] for row in rows] == [1, 2, 2, 1, 1, 1]
    next_day = build_overview(db, DEMO_NOW + timedelta(days=1), {"availability": "all"})["structure"]["stock_ages"]
    assert [row["count"] for row in next_day] == [1, 2, 2, 1, 2, 0]


def test_future_transactions_excluded(db):
    db.get(SalesOrder, 1).ordered_at = DEMO_NOW + timedelta(seconds=1)
    db.get(WaitlistEntry, 1).queued_at = DEMO_NOW + timedelta(seconds=1)
    db.flush()
    m = build_overview(db, DEMO_NOW, {})["metrics"]
    assert m["order_count"] == m["waiting_entries"] == 0


def test_option_amount_buckets_use_actual_prices_and_inclusive_edges(db):
    fitted = db.get(VehicleOption, ("DEMO0000000000002", 3))
    fitted.actual_price_minor = 1000000
    db.get(VehicleOption, ("DEMO0000000000003", 1)).actual_price_minor = 3000000
    db.get(VehicleOption, ("DEMO0000000000005", 1)).actual_price_minor = 3000001
    db.flush()
    rows = build_overview(db, DEMO_NOW, {"availability": "all"})["structure"]["option_amounts"]
    assert [row["count"] for row in rows] == [2, 2, 3, 1]


def test_average_wait_counts_only_successful_entries(db):
    db.add_all([
        WaitlistEntry(vehicle_vin="DEMO0000000000001", internal_user_id=1,
                      queued_at=DEMO_NOW - timedelta(minutes=30), ended_at=DEMO_NOW,
                      status="Promoted", end_reason="Allocated"),
        WaitlistEntry(vehicle_vin="DEMO0000000000001", internal_user_id=2,
                      queued_at=DEMO_NOW - timedelta(minutes=10), ended_at=DEMO_NOW,
                      status="Promoted", end_reason="Allocated"),
        WaitlistEntry(vehicle_vin="DEMO0000000000001", internal_user_id=3,
                      queued_at=DEMO_NOW - timedelta(minutes=120), ended_at=DEMO_NOW,
                      status="Skipped", end_reason="Active reservation"),
    ])
    db.flush()
    m = build_overview(db, DEMO_NOW, {})["metrics"]
    assert m["average_wait_seconds"] == 20 * 60
    assert m["promotion_rate"] == 2 / 4


def test_city_resolution_missing_and_cycle_safe(db):
    organizations = {o.id: o for o in db.scalars(select(Organization))}
    assert city_for(organizations, 5) == 2
    assert city_for(organizations, 1) is None
    assert city_for(organizations, 999) is None
    organizations[1].parent_id = 4
    organizations[4].parent_id = 1
    assert city_for(organizations, 4) is None
