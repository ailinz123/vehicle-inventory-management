"""Customer HTTP flow, ownership, stale previews, and immutable order facts."""
from datetime import timedelta
import re

import pytest
from sqlalchemy import func, select

from inventory_app import create_app
from inventory_app.demo import advance_clock, reset_scenario
from inventory_app.models import Customer, InternalUser, Organization, Reservation, SalesOrder, Vehicle, WaitlistEntry
from inventory_app.orders import submit_order
from inventory_app.reservations import release
from inventory_app.seed import initialize_database

CODE = "DEMO-RESERVED-0002"
VIN = "DEMO0000000000002"


@pytest.fixture
def app(tmp_path):
    application = create_app({"TESTING": True, "SECRET_KEY": "portal-tests", "DEMO_MODE": True,
                              "DATABASE_URL": f"sqlite:///{tmp_path / 'portal.sqlite'}"})
    initialize_database(application.extensions["db_engine"])
    with application.extensions["db_session_factory"]() as db, db.begin():
        db.add(Customer(id=2, account_key="customer.second", display_name="Second Customer"))
    yield application
    application.extensions["db_engine"].dispose()


def login(client, account="customer:1"):
    page = client.get("/accounts")
    token = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
    return client.post("/accounts", data={"csrf_token": token, "account": account}, follow_redirects=True)


def form(client):
    client.get("/accounts")
    with client.session_transaction() as state:
        return {"csrf_token": state["csrf"], "generation": state["generation"], "order_code": CODE}


def test_preview_submit_confirmation_and_personal_history(app):
    client = app.test_client()
    assert login(client).status_code == 200
    data = form(client)
    preview = client.post("/customer/preview", data=data)
    assert preview.status_code == 200
    for content in (VIN, "Aurora Sedan", "Performance", "Ocean Blue", "Ivory", "90 kWh",
                    "CNY 304,900.00", "CNY 5,000.00", "Submit order"):
        assert content in preview.text
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, 1).status == "Active"
        assert db.get(WaitlistEntry, 1).status == "Waiting"
        assert db.scalar(select(func.count()).select_from(SalesOrder)) == 1
    # Browser-supplied display fields cannot determine customer, price, or snapshots.
    data.update(customer_id="2", price_snapshot_minor="1", salesperson_id="3",
                sales_organization_id="7", vehicle_location_id="7", vehicle_vin="DEMO0000000000006")
    response = client.post("/customer/orders", data=data)
    assert response.status_code == 303
    location = response.headers["Location"]
    confirmation = client.get(location)
    assert confirmation.status_code == 200 and "Order confirmed" in confirmation.text
    with app.extensions["db_session_factory"]() as db:
        order = db.scalar(select(SalesOrder).where(SalesOrder.vehicle_vin == VIN))
        assert (order.customer_id, order.salesperson_id, order.sales_organization_id,
                order.vehicle_location_id, order.price_snapshot_minor) == (1, 1, 4, 6, 30490000)
        assert order.order_number in confirmation.text
        assert order.order_number in client.get("/customer/orders").text
        assert db.get(Reservation, 1).status == "Converted"
        assert db.get(WaitlistEntry, 1).status == "Closed"
    assert CODE not in confirmation.text
    assert CODE not in client.get("/customer/orders").text
    assert client.post("/customer/orders", data=data).status_code == 409
    assert client.get(location).status_code == 200  # Refresh reads; never resubmits.


@pytest.mark.parametrize("change", ["expiry", "release", "used", "blocked"])
def test_preview_does_not_authorize_later_invalid_submission(app, change):
    client = app.test_client()
    login(client)
    data = form(client)
    assert client.post("/customer/preview", data=data).status_code == 200
    engine, clock = app.extensions["db_engine"], app.extensions["clock"]
    if change == "expiry":
        assert advance_clock(engine, True, "customer", 1, data["generation"],
                             delta=timedelta(minutes=20)).ok
    elif change == "release":
        assert release(engine, clock, 1, 1).ok
    elif change == "used":
        assert submit_order(engine, clock, 2, CODE).ok
    else:
        with app.extensions["db_session_factory"]() as db, db.begin():
            db.get(Vehicle, VIN).base_sale_eligible = False
    response = client.post("/customer/orders", data=data)
    assert response.status_code == 409
    assert 'aria-invalid="true"' in response.text and "Review vehicle" in response.text
    with app.extensions["db_session_factory"]() as db:
        assert db.scalar(select(func.count()).select_from(SalesOrder).where(
            SalesOrder.vehicle_vin == VIN, SalesOrder.customer_id == 1)) == 0


def test_order_history_and_detail_are_customer_owned(app):
    first, second = app.test_client(), app.test_client()
    login(first)
    response = first.post("/customer/orders", data=form(first))
    location = response.headers["Location"]
    order_number = location.rsplit("/", 1)[-1]
    login(second, "customer:2")
    listing = second.get("/customer/orders?customer_id=1")
    assert listing.status_code == 200 and "No orders yet" in listing.text
    assert order_number not in listing.text and "ORD-DEMO-000001" not in listing.text
    for path in (location, "/customer/orders/ORD-DEMO-000001", "/customer/orders/unknown"):
        result = second.get(path)
        assert result.status_code == 404 and VIN not in result.text


@pytest.mark.parametrize("account", ["internal:1", "internal:3"])
def test_internal_roles_cannot_use_customer_order_endpoints(app, account):
    client = app.test_client()
    login(client, account)
    for path in ("/customer", "/customer/orders", "/customer/orders/ORD-DEMO-000001"):
        assert client.get(path).status_code == 403
    for path in ("/customer/preview", "/customer/orders"):
        assert client.post(path, data=form(client)).status_code == 403


def test_customer_csrf_anonymous_and_tampered_generation(app):
    client = app.test_client()
    assert client.get("/customer/orders").status_code == 302
    assert client.post("/customer/orders", data={"order_code": CODE}).status_code == 302
    login(client)
    for path in ("/customer/preview", "/customer/orders"):
        assert client.post(path, data={"order_code": CODE}).status_code == 400
    data = form(client)
    assert client.post("/customer/orders", data={**data, "generation": "obsolete"}).status_code == 409
    assert client.post("/customer/orders", data={**data, "customer_id": "999"}).status_code == 303


def test_invalid_codes_are_escaped_and_do_not_reveal_configuration(app):
    client = app.test_client()
    login(client)
    data = form(client)
    for code in ("", "unknown", "x" * 81, '<script>alert("x")</script>'):
        response = client.post("/customer/preview", data={**data, "order_code": code})
        assert response.status_code == 400
        assert '<script>alert("x")</script>' not in response.text
        assert "CNY 304,900.00" not in response.text and VIN not in response.text
    for code in ("DEMO-CONSUMED-0003", "DEMO-EXPIRED-0007"):
        assert client.post("/customer/preview", data={**data, "order_code": code}).status_code == 409


def test_confirmation_uses_saved_price_organization_and_location(app):
    client = app.test_client()
    login(client)
    result = client.post("/customer/orders", data=form(client))
    location = result.headers["Location"]
    with app.extensions["db_session_factory"]() as db, db.begin():
        original_org = db.get(Organization, 4).name
        original_location = db.get(Organization, 6).name
        db.get(InternalUser, 1).organization_id = 7
        vehicle = db.get(Vehicle, VIN)
        vehicle.physical_location_id = 5
        vehicle.final_sale_price_minor = 1
    response = client.get(location)
    assert "CNY 304,900.00" in response.text and "CNY 0.01" not in response.text
    assert original_org in response.text and original_location in response.text
    assert "CNY 304,900.00" in client.get("/customer/orders").text


def test_reset_invalidates_open_customer_submission(app):
    client = app.test_client()
    login(client)
    data = form(client)
    assert client.post("/customer/preview", data=data).status_code == 200
    assert reset_scenario(app.extensions["db_engine"], True, "customer", 1,
                          data["generation"], "controlled", "RESET").ok
    assert client.post("/customer/orders", data=data).status_code == 302
    with app.extensions["db_session_factory"]() as db:
        assert db.get(Reservation, 1).status == "Active"
        assert db.scalar(select(func.count()).select_from(SalesOrder)) == 1


def test_general_scenario_customer_history_is_scoped(app):
    initialize_database(app.extensions["db_engine"], reset=True, dataset="general")
    client = app.test_client()
    with app.extensions["db_session_factory"]() as db:
        orders = db.scalars(select(SalesOrder)).all()
        owner = orders[0].customer_id
        own = [o.order_number for o in orders if o.customer_id == owner]
        others = [o.order_number for o in orders if o.customer_id != owner]
    login(client, f"customer:{owner}")
    response = client.get("/customer/orders")
    assert all(number in response.text for number in own)
    assert all(number not in response.text for number in others)
    assert all(client.get(f"/customer/orders/{number}").status_code == 404 for number in others)
