import csv
from datetime import timedelta
from io import StringIO

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from inventory_app import create_app
from inventory_app.models import AuditEvent, DemoState, Reservation, Vehicle, WaitlistEntry
from inventory_app.regional_history import csv_text, query_history
from inventory_app.seed import initialize_database


@pytest.fixture
def reporting(tmp_path):
    app = create_app({"TESTING": True, "DEMO_MODE": True, "SECRET_KEY": "report-test",
                      "DATABASE_URL": f"sqlite:///{tmp_path / 'history.sqlite'}"})
    initialize_database(app.extensions["db_engine"])
    with Session(app.extensions["db_engine"]) as db:
        yield db, db.get(DemoState, 1).current_time
    app.extensions["db_engine"].dispose()


def test_history_all_kinds_safe_and_csv_round_trip(reporting):
    db, now = reporting
    codes = list(db.scalars(select(Reservation.order_code)))
    for kind in ("reservations", "waitlist", "orders", "audit", "inventory"):
        report = query_history(db, now, kind, {})
        assert report["rows"]
        serialized = csv_text(report)
        assert all(code not in serialized for code in codes)
        assert "account_key" not in serialized and "order_code" not in serialized
        parsed = list(csv.DictReader(StringIO(serialized)))
        assert len(parsed) == len(report["rows"])
        assert all(set(row) == set(report["headers"]) for row in parsed)


def test_filters_descendants_literal_vin_status_and_dates(reporting):
    db, now = reporting
    inventory = query_history(db, now, "inventory", {"organization_id": "2"})
    assert inventory["rows"]
    assert {r["organization_id"] for r in inventory["rows"]} <= {2, 4, 5}
    assert not query_history(db, now, "inventory", {"vin": "%"})["rows"]
    order = query_history(db, now, "orders", {})["rows"][0]
    day = order["ordered_at"][:10]
    rows = query_history(db, now, "orders", {"vin": order["vin"], "status": "Assigned", "from": day, "to": day})["rows"]
    assert len(rows) == 1 and rows[0]["id"] == order["id"]
    assert not query_history(db, now, "orders", {"from": (now + timedelta(days=1)).isoformat()})["rows"]


@pytest.mark.parametrize("args", [{"status": "bad"}, {"organization_id": "n/a"}, {"organization_id": "99999"}, {"from": "bad"}, {"from": "2026-12-10", "to": "2026-12-01"}, {"vin": "x"*18}])
def test_invalid_filter_fails_explicitly(reporting, args):
    db, now = reporting
    with pytest.raises(ValueError):
        query_history(db, now, "reservations", args)


def test_queue_position_is_full_queue_before_organization_filter(reporting):
    db, now = reporting
    first = db.scalar(select(WaitlistEntry).where(WaitlistEntry.status == "Waiting"))
    db.add(WaitlistEntry(vehicle_vin=first.vehicle_vin, internal_user_id=2,
                         queued_at=now, status="Waiting"))
    db.flush()
    rows = query_history(db, now, "waitlist", {"organization_id": "3", "status": "Waiting"})["rows"]
    assert len(rows) == 1 and rows[0]["position"] == 2


def test_audit_vin_resolves_related_entity_and_redacts_free_text(reporting):
    db, now = reporting
    reservation = db.get(Reservation, 1)
    db.add(AuditEvent(event_at=now, recorded_at=now, actor_type="System", reservation_id=reservation.id,
                      event_type="Test", outcome="Success", reason="secret=" + reservation.order_code,
                      object_reference=reservation.order_code))
    db.flush()
    rows = query_history(db, now, "audit", {"vin": reservation.vehicle_vin})["rows"]
    row = next(row for row in rows if row["event_type"] == "Test")
    assert row["reason"] == "secret=[redacted]" and row["object_reference"] == "[redacted]"
    assert row["organization"] == "Unassigned"
    assert not any(r["event_type"] == "Test" for r in query_history(db, now, "audit", {"organization_id": "1"})["rows"])


def test_csv_formula_and_multiline_escaping():
    values = ["=HYPERLINK(1)", " +SUM(1)", "-2+3", "@name", 'plain,"quoted"\nline']
    result = {"headers": ["value"], "rows": [{"value": value} for value in values]}
    parsed = list(csv.DictReader(StringIO(csv_text(result))))
    assert [row["value"] for row in parsed] == ["'" + value for value in values[:4]] + values[4:]


def test_utc_offset_filter_matches_naive_utc(reporting):
    db, now = reporting
    a = query_history(db, now, "reservations", {"from": "2026-12-08T11:00:00Z"})
    b = query_history(db, now, "reservations", {"from": "2026-12-08T19:00:00+08:00"})
    assert a["rows"] == b["rows"]


def test_datetime_normalization_overflow_is_validation_error(reporting):
    db, now = reporting
    with pytest.raises(ValueError, match="valid ISO"):
        query_history(db, now, "orders", {"from": "0001-01-01T00:00:00+01:00"})


def test_inventory_future_stock_date_remains_exportable(reporting):
    db, now = reporting
    vehicle = db.get(Vehicle, "DEMO0000000000001")
    vehicle.stock_entry_date = (now + timedelta(days=3)).date()
    db.flush()
    report = query_history(db, now, "inventory", {"vin": vehicle.vin})
    assert report["rows"][0]["stock_age_days"] == -3
    assert not query_history(db, now, "inventory", {"vin": vehicle.vin, "to": now.date().isoformat()})["rows"]
