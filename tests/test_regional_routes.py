"""Regional reporting permissions and clock-consistent HTTP integration."""
import csv
import io
import re
from datetime import timedelta

import pytest
from sqlalchemy import select

from inventory_app import create_app
from inventory_app.models import DemoState, Reservation
from inventory_app.seed import DEMO_NOW, initialize_database


@pytest.fixture
def app(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": "regional-test", "DEMO_MODE": True,
                      "DATABASE_URL": f"sqlite:///{tmp_path / 'regional.sqlite'}"})
    initialize_database(app.extensions["db_engine"])
    yield app
    app.extensions["db_engine"].dispose()


def login(client, account):
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get('/accounts').text).group(1)
    client.post('/accounts', data={"csrf_token": token, "account": account})


PATHS = ['/regional', '/regional/monitor'] + [f'/regional/history/{k}' for k in
    ('reservations', 'waitlist', 'orders', 'audit', 'inventory')] + [f'/regional/export/{k}.csv' for k in
    ('reservations', 'waitlist', 'orders', 'audit', 'inventory')]


@pytest.mark.parametrize('account', ['internal:1', 'internal:2', 'customer:1'])
def test_non_ba_cannot_query_or_export(app, account):
    client = app.test_client()
    login(client, account)
    for path in PATHS:
        response = client.get(path + '?vin=DEMO&organization_id=1')
        assert response.status_code == 403
        assert 'DEMO-RESERVED' not in response.text


def test_anonymous_reports_redirect_to_accounts(app):
    client = app.test_client()
    for path in PATHS:
        assert client.get(path).status_code == 302


def test_ba_pages_exports_are_complete_without_codes(app):
    client = app.test_client()
    login(client, 'internal:3')
    with app.extensions['db_session_factory']() as db:
        codes = list(db.scalars(select(Reservation.order_code)))
    for path in PATHS:
        response = client.get(path)
        assert response.status_code == 200, (path, response.text)
        assert all(code not in response.text for code in codes)
        if '.csv' in path:
            assert response.mimetype == 'text/csv'
            assert 'attachment' in response.headers['Content-Disposition']
    response = client.get('/regional/export/inventory.csv')
    records = list(csv.DictReader(io.StringIO(response.data.decode('utf-8-sig'))))
    assert len(records) == 8
    assert all(any(f'DEMO{i:013}' == value for value in row.values()) for i, row in enumerate(records, 1))


def test_visibility_and_holder_details_do_not_grant_code_access(app):
    client = app.test_client()
    login(client, 'internal:2')
    assert client.get('/inventory/DEMO0000000000001').status_code == 404
    response = client.get('/inventory/DEMO0000000000002')
    assert response.status_code == 200
    assert 'Alex Chen' in response.text
    assert '20 min 00 sec' in response.text
    assert 'DEMO-RESERVED-0002' not in response.text
    assert 'View queue and related history' not in response.text
    login(client, 'internal:3')
    response = client.get('/inventory/DEMO0000000000002')
    assert 'Your queue position' in response.text and '<dd>1</dd>' in response.text
    assert 'View queue and related history' in response.text


def test_report_settles_expiry_and_promotion_at_backend_time(app):
    client = app.test_client()
    login(client, 'internal:3')
    with app.extensions['db_session_factory'].begin() as db:
        db.get(DemoState, 1).current_time = DEMO_NOW + timedelta(minutes=20)
    response = client.get('/regional/monitor')
    assert response.status_code == 200
    with app.extensions['db_session_factory']() as db:
        assert db.get(Reservation, 1).status == 'Expired'
        active = db.scalar(select(Reservation).where(Reservation.status == 'Active'))
        assert active.internal_user_id == 3
        assert active.starts_at == DEMO_NOW + timedelta(minutes=20)
    assert 'Jordan Wu' in response.text
    assert '2026-12-08 12:20:00 UTC' in client.get('/regional').text


@pytest.mark.parametrize('path', ['/regional?options_min=abc', '/regional?age_max=-1',
    '/regional/history/orders?from=invalid', '/regional/history/reservations?status=fake',
    '/regional/export/audit.csv?organization_id=99999', '/regional/history/orders?page=0'])
def test_invalid_report_filters_fail_clearly(app, path):
    client = app.test_client()
    login(client, 'internal:3')
    assert client.get(path).status_code == 400


def test_history_export_respects_vin_and_keeps_terminal_records(app):
    client = app.test_client()
    login(client, 'internal:3')
    response = client.get('/regional/export/reservations.csv?vin=0000003&status=Converted')
    records = list(csv.DictReader(io.StringIO(response.data.decode('utf-8-sig'))))
    assert len(records) == 1
    assert 'Converted' in records[0].values()
    assert 'DEMO0000000000003' in records[0].values()
