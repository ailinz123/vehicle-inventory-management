"""Inventory foundation integration tests against a real temporary SQLite database."""

from datetime import timedelta
import re

import pytest
from sqlalchemy import func, inspect, select
from werkzeug.datastructures import MultiDict

from inventory_app import create_app
from inventory_app.inventory import inventory_statement, query_inventory
from inventory_app.models import Reservation, Vehicle
from inventory_app.seed import DEMO_NOW, initialize_database


@pytest.fixture
def app(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": "test-only", "DEMO_MODE": True,
                      "DATABASE_URL": "sqlite:///" + str(tmp_path / "inventory.sqlite")})
    initialize_database(app.extensions["db_engine"])
    yield app
    app.extensions["db_engine"].dispose()


def login(client, account="internal:1"):
    page = client.get("/accounts")
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
    return client.post("/accounts", data={"csrf_token": token, "account": account}, follow_redirects=True)


def search(app, params, now=DEMO_NOW):
    with app.extensions["db_session_factory"]() as db:
        rows, _, errors = query_inventory(db, MultiDict(params), now)
        return [(row[0].vin, row.availability, row.option_total) for row in rows], errors


def vins(rows):
    return [row[0] for row in rows]


def test_four_states_and_actual_option_amount(app):
    rows, errors = search(app, {})
    assert not errors
    assert len(rows) == 8
    states = {vin: state for vin, state, _ in rows}
    assert set(states.values()) == {"Available", "Reserved", "Order Assigned", "Blocked"}
    assert states["DEMO0000000000002"] == "Reserved"
    assert states["DEMO0000000000003"] == "Order Assigned"
    assert states["DEMO0000000000004"] == "Blocked"
    assert rows[-1][2] == 400000  # actual CNY 4,000, not the standard CNY 6,000


def test_combined_filters_and_inclusive_price_boundaries(app):
    rows, errors = search(app, {"model": "1", "drive_type": "RWD", "location": "6",
                               "purpose": "Display", "availability": "Available",
                               "price_min": "232900", "price_max": "232900", "options_max": "8000"})
    assert not errors
    assert vins(rows) == ["DEMO0000000000005"]
    assert search(app, {"vin": "0005", "price_min": "232900.01"})[0] == []
    assert search(app, {"vin": "0005", "price_max": "232899.99"})[0] == []
    assert search(app, {"vin": "0005", "options_max": "7999.99"})[0] == []


def test_all_selected_options_are_required_and_zero_total_matches(app):
    rows, _ = search(app, [("option", "1"), ("option", "2")])
    assert vins(rows) == ["DEMO0000000000001", "DEMO0000000000006"]
    assert vins(search(app, {"options_max": "0"})[0]) == ["DEMO0000000000004", "DEMO0000000000007"]
    assert "DEMO0000000000008" in vins(search(app, {"options_max": "4000"})[0])


@pytest.mark.parametrize("params, expected", [
    ({"model_year": "2025"}, ["DEMO0000000000007"]),
    ({"variant": "2", "exterior_color": "Ocean Blue", "interior_color": "Black"}, ["DEMO0000000000008"]),
    ({"battery": "100000", "availability": "Available"}, ["DEMO0000000000006"]),
    ({"vin": "demo0000000000001"}, ["DEMO0000000000001"]),
    ({"vin": "%"}, []),
])
def test_configuration_filters_and_literal_vin_search(app, params, expected):
    rows, errors = search(app, params)
    assert not errors
    assert vins(rows) == expected


@pytest.mark.parametrize("params, field", [
    ({"price_min": "-1"}, "price_min"), ({"price_max": "NaN"}, "price_max"),
    ({"options_max": "1.001"}, "options_max"), ({"price_max": "Infinity"}, "price_max"),
    ({"price_min": "2", "price_max": "1"}, "price_max"),
    ({"model": "999"}, "model"), ({"option": "999"}, "option"),
    ({"price_max": "999999999999999999"}, "price_max"),
])
def test_invalid_filters_are_not_silently_ignored(app, params, field):
    rows, errors = search(app, params)
    assert rows == []
    assert field in errors


def test_effective_reservation_half_open_interval_without_mutation(app):
    at_start = DEMO_NOW - timedelta(minutes=10)
    before_start = at_start - timedelta(microseconds=1)
    expiry = DEMO_NOW + timedelta(minutes=20)
    def state(now):
        return search(app, {"vin": "0002"}, now)[0][0][1]
    assert state(before_start) == "Available"
    assert state(at_start) == "Reserved"
    assert state(expiry - timedelta(microseconds=1)) == "Reserved"
    assert state(expiry) == "Available"
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, 1).status == "Active"  # read-only increment, no expiry service


def test_order_and_blocked_precedence(app):
    with app.extensions["db_session_factory"]() as db, db.begin():
        db.get(Vehicle, "DEMO0000000000003").base_sale_eligible = False
        db.get(Vehicle, "DEMO0000000000002").base_sale_eligible = False
    assert search(app, {"vin": "0003"})[0][0][1] == "Order Assigned"
    assert search(app, {"vin": "0002"})[0][0][1] == "Blocked"


@pytest.mark.parametrize("account", ["internal:1", "internal:2", "internal:3"])
def test_internal_accounts_can_browse_entire_region(app, account):
    client = app.test_client()
    response = login(client, account)
    assert response.status_code == 200
    assert "Shanghai" in response.text and "Hangzhou" in response.text
    assert ("8 vehicles" if account == "internal:3" else "7 vehicles") in response.text
    assert client.get("/customer").status_code == 403
    detail = client.get("/inventory/DEMO0000000000008")
    assert detail.status_code == 200
    assert "CNY 288,900.00" in detail.text and "CNY 4,000.00" in detail.text
    assert "CNY 292,900.00" not in detail.text
    assert "DEMO-RESERVED-0002" not in client.get("/inventory/DEMO0000000000002").text


def test_customer_and_anonymous_access_controls(app):
    client = app.test_client()
    assert client.get("/inventory").status_code == 302
    assert client.get("/inventory/DEMO0000000000001").status_code == 302
    response = login(client, "customer:1")
    assert response.status_code == 200
    assert "Review a vehicle" in response.text
    assert client.get("/inventory").status_code == 403
    assert client.get("/inventory/DEMO0000000000001").status_code == 403


def test_auth_csrf_and_invalid_identity(app):
    client = app.test_client()
    assert client.post("/accounts", data={"account": "internal:1"}).status_code == 400
    client.get("/accounts")
    with client.session_transaction() as state:
        token = state["csrf"]
    assert client.post("/accounts", data={"account": "admin:1", "csrf_token": token}).status_code == 400
    assert client.post("/accounts", data={"account": "internal:999", "csrf_token": token}).status_code == 400
    login(client)
    assert client.post("/sign-out").status_code == 404
    assert "Sign out" not in client.get("/inventory").text
    client.get("/accounts")
    with client.session_transaction() as state:
        token = state["csrf"]
    assert client.post("/sign-out", data={"csrf_token": token}).status_code == 404
    assert client.get("/inventory").status_code == 200


def test_switching_accounts_preserves_time_and_data(app):
    client = app.test_client()
    before = search(app, {})[0]
    for account in ("internal:1", "customer:1", "internal:3"):
        login(client, account)
        assert app.extensions["clock"].now() == DEMO_NOW
        assert search(app, {})[0] == before


def test_empty_error_detail_and_assets(app):
    client = app.test_client()
    login(client)
    assert "No matching vehicles" in client.get("/inventory?vin=NOTFOUND").text
    invalid = client.get("/inventory?price_min=20&price_max=10")
    assert invalid.status_code == 400
    assert 'aria-invalid="true"' in invalid.text
    assert client.get("/inventory/DOESNOTEXIST").status_code == 404
    for path in ("/static/app.css", "/static/app.js", "/static/vendor/bootstrap.min.css"):
        assert client.get(path).status_code == 200


def test_startup_never_seeds_and_init_is_explicit(tmp_path):
    config = {"TESTING": True, "SECRET_KEY": "test", "DEMO_MODE": True,
              "DATABASE_URL": "sqlite:///" + str(tmp_path / "new.sqlite")}
    app = create_app(config)
    engine = app.extensions["db_engine"]
    assert inspect(engine).get_table_names() == []
    assert app.test_client().get("/accounts").status_code == 503
    result = app.test_cli_runner().invoke(args=["init-db"])
    assert result.exit_code == 0, result.output
    with app.extensions["db_session_factory"]() as db, db.begin():
        db.get(Vehicle, "DEMO0000000000001").final_sale_price_minor = 25000000
    second = create_app(config)
    assert second.test_cli_runner().invoke(args=["init-db"]).exit_code == 0
    with second.extensions["db_session_factory"]() as db:
        assert db.get(Vehicle, "DEMO0000000000001").final_sale_price_minor == 25000000
        assert db.scalar(select(func.count()).select_from(Vehicle)) == 8
    engine.dispose()
    second.extensions["db_engine"].dispose()


def test_no_future_business_endpoints_and_ordinary_mode_reset_disabled(app):
    client = app.test_client()
    login(client)
    for path in ("/reservations", "/waitlist", "/orders", "/analytics"):
        assert client.post(path).status_code == 404
    app.config["DEMO_MODE"] = False
    result = app.test_cli_runner().invoke(args=["init-db", "--reset"])
    assert result.exit_code != 0
    assert "only in Demo Mode" in result.output
