"""Read-only personal sales history, with server-side attribution isolation."""
import re

import pytest
from sqlalchemy import select

from inventory_app import create_app
from inventory_app.models import Customer, InternalUser, Organization, Reservation, SalesOrder
from inventory_app.seed import initialize_database


@pytest.fixture
def app(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": "sales-history-test", "DEMO_MODE": True,
                      "DATABASE_URL": f"sqlite:///{tmp_path / 'sales.sqlite'}"})
    initialize_database(app.extensions["db_engine"])
    yield app
    app.extensions["db_engine"].dispose()


def login(client, account):
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get('/accounts').text).group(1)
    assert client.post('/accounts', data={"csrf_token": token, "account": account}).status_code == 302


def test_owner_sees_configuration_and_captured_facts_without_codes(app):
    client = app.test_client()
    login(client, 'internal:2')
    with app.extensions['db_session_factory']() as db:
        order = db.get(SalesOrder, 1)
        expected = [order.order_number, order.vehicle_vin, order.vehicle.variant.model.model_name,
                    order.vehicle.variant.variant_name, order.vehicle.exterior_color,
                    order.vehicle.interior_color, order.ordered_at.isoformat(sep=' '),
                    db.get(Organization, order.sales_organization_id).name]
        codes = list(db.scalars(select(Reservation.order_code)))
    response = client.get('/sales/orders')
    assert response.status_code == 200
    assert all(value in response.text for value in expected)
    assert '337,900.00' in response.text
    assert all(code not in response.text for code in codes)
    assert 'href="/sales/orders" aria-current="page"' in response.text
    assert 'History &amp; Export' not in response.text


def test_unrelated_sales_cannot_select_another_salesperson(app):
    client = app.test_client()
    login(client, 'internal:1')
    response = client.get('/sales/orders?salesperson_id=2&account_id=2&vin=DEMO0000000000003')
    assert response.status_code == 200
    assert 'No sales orders yet' in response.text
    assert 'ORD-DEMO-000001' not in response.text
    assert 'DEMO0000000000003' not in response.text


@pytest.mark.parametrize('account', ['internal:3', 'customer:1'])
def test_other_roles_cannot_access_sales_history(app, account):
    client = app.test_client()
    login(client, account)
    response = client.get('/sales/orders')
    assert response.status_code == 403
    assert 'ORD-DEMO-000001' not in response.text
    assert 'href="/sales/orders"' not in response.text


def test_anonymous_redirect_and_read_only_endpoint(app):
    client = app.test_client()
    response = client.get('/sales/orders')
    assert response.status_code == 302
    assert response.location.endswith('/accounts')
    login(client, 'internal:2')
    assert client.post('/sales/orders', data={'order_number': 'ORD-DEMO-000001'}).status_code == 405
    with app.extensions['db_session_factory']() as db:
        assert db.get(SalesOrder, 1).order_number == 'ORD-DEMO-000001'


def test_history_retains_sales_organization_after_account_transfer(app):
    with app.extensions['db_session_factory'].begin() as db:
        original_org = db.get(Organization, db.get(SalesOrder, 1).sales_organization_id).name
        db.get(InternalUser, 2).organization_id = 4
    client = app.test_client()
    login(client, 'internal:2')
    response = client.get('/sales/orders')
    assert response.status_code == 200
    assert 'ORD-DEMO-000001' in response.text
    assert original_org in response.text


def test_customer_orders_remain_customer_scoped(app):
    with app.extensions['db_session_factory'].begin() as db:
        db.add(Customer(id=2, account_key='other-customer', display_name='Other Customer'))
    client = app.test_client()
    login(client, 'customer:1')
    assert 'ORD-DEMO-000001' in client.get('/customer/orders').text
    login(client, 'customer:2')
    assert 'ORD-DEMO-000001' not in client.get('/customer/orders').text
