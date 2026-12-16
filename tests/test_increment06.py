"""Increment 06 policy-preserving presentation, facets and optional reset checks."""
import re
from datetime import timedelta

import pytest
from sqlalchemy import select
from werkzeug.datastructures import MultiDict

from inventory_app import create_app
from inventory_app.analytics import build_overview
from inventory_app.demo import reset_scenario
from inventory_app.inventory import query_inventory
from inventory_app.models import Base, DemoState, InternalUser, Organization, Reservation, SalesOrder, Vehicle
from inventory_app.seed import DEMO_NOW, initialize_database


@pytest.fixture
def app(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": "inc06", "DEMO_MODE": True,
                      "DATABASE_URL": f"sqlite:///{tmp_path / 'demo.sqlite'}"})
    initialize_database(app.extensions['db_engine'])
    yield app
    app.extensions['db_engine'].dispose()


def login(client, account):
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get('/accounts').text).group(1)
    return client.post('/accounts', data={'csrf_token': token, 'account': account})


def snapshot(app):
    with app.extensions['db_engine'].connect() as connection:
        return {table.name: connection.execute(select(table)).all() for table in Base.metadata.sorted_tables}


def test_facets_respect_other_filters_and_keep_incompatible_selection(app):
    with app.extensions['db_session_factory']() as db:
        user = db.get(InternalUser, 1)
        args = MultiDict({'model': '1', 'variant': '3'})
        rows, choices, errors = query_inventory(db, args, DEMO_NOW, user)
        assert not errors and not rows
        assert choices.counts['variant']['3'] == 0
        assert choices.counts['variant']['1'] > 0
        assert choices.counts['model']['2'] > 0
    client = app.test_client()
    login(client, 'internal:1')
    text = client.get('/inventory?model=1&variant=3').text
    selected = re.search(r'<option value="3"[^>]*selected[^>]*>', text).group()
    assert 'disabled' not in selected
    assert 'No matching vehicles' in text


def test_facets_never_reveal_foreign_local_configuration(app):
    with app.extensions['db_session_factory'].begin() as db:
        db.get(Vehicle, 'DEMO0000000000005').exterior_color = 'Hidden Local Color'
    with app.extensions['db_session_factory']() as db:
        rows, choices, errors = query_inventory(db, MultiDict(), DEMO_NOW, db.get(InternalUser, 1))
        assert len(rows) == 7 and not errors
        assert 'Hidden Local Color' not in repr(choices)
        assert 'Hidden Local Color' not in repr(choices.counts)
        _, ba_choices, _ = query_inventory(db, MultiDict(), DEMO_NOW, db.get(InternalUser, 3))
        assert 'Hidden Local Color' in repr(ba_choices)


def test_facets_amount_and_equipment_intersection(app):
    with app.extensions['db_session_factory']() as db:
        args = MultiDict([('option', '1'), ('option', '2'), ('price_max', '260000')])
        rows, choices, errors = query_inventory(db, args, DEMO_NOW, db.get(InternalUser, 3))
        assert not errors and rows
        assert choices.counts['option']['1'] == len(rows)
        assert choices.counts['option']['2'] == len(rows)
        assert choices.counts['option']['3'] == 0
        rows, choices, errors = query_inventory(db, MultiDict({'price_max':'garbage'}), DEMO_NOW, db.get(InternalUser, 3))
        assert errors and not rows
        assert all(n == 0 for counts in choices.counts.values() for n in counts.values())


def test_explorer_defaults_purpose_status_and_kpis_independent(app):
    with app.extensions['db_session_factory']() as db:
        default = build_overview(db, DEMO_NOW, {})
        assert default['structure']['total'] == 6
        assert default['metrics']['reservation_rate'] == pytest.approx(1/6)
        assert build_overview(db, DEMO_NOW, {'availability':'all'})['structure']['total'] == 8
        assert build_overview(db, DEMO_NOW, {'availability':'Blocked','purpose':'Test Drive'})['structure']['total'] == 1
        empty = build_overview(db, DEMO_NOW, {'availability':'Available','purpose':'Test Drive'})
        assert empty['structure']['total'] == 0 and empty['metrics'] == default['metrics']
        for args in ({'purpose':'invalid'}, {'availability':'invalid'}):
            with pytest.raises(ValueError):
                build_overview(db, DEMO_NOW, args)
        for vehicle in db.scalars(select(Vehicle)):
            vehicle.base_sale_eligible = False
        db.flush()
        assert build_overview(db, DEMO_NOW, {})['metrics']['reservation_rate'] is None


@pytest.mark.parametrize('sales_org,vehicle_org,expected', [(6,6,'same_city_orders'),(4,6,'cross_city_orders'),
    (1,6,'regional_level_orders'),(1,1,'regional_level_orders'),(4,1,'unclassified_orders')])
def test_city_classes_exclusive_and_complete(app, sales_org, vehicle_org, expected):
    with app.extensions['db_session_factory']() as db:
        order = db.get(SalesOrder, 1)
        order.sales_organization_id, order.vehicle_location_id = sales_org, vehicle_org
        db.flush()
        m = build_overview(db, DEMO_NOW, {})['metrics']
        keys = ('same_city_orders','cross_city_orders','regional_level_orders','unclassified_orders')
        assert sum(m[key] for key in keys) == m['order_count'] == 1
        assert m[expected] == 1
        assert m['cross_city_ratio'] == (1 if expected == 'cross_city_orders' else 0 if expected == 'same_city_orders' else None)


@pytest.mark.parametrize('account,visible', [('internal:1',False),('internal:2',True),('internal:3',True)])
def test_sold_vehicle_summary_authorized_by_salesperson(app, account, visible):
    client = app.test_client()
    login(client, account)
    with app.extensions['db_session_factory']() as db:
        order = db.get(SalesOrder,1)
        number = order.order_number
        codes = list(db.scalars(select(Reservation.order_code)))
    page = client.get('/inventory/DEMO0000000000003')
    assert page.status_code == 200
    assert (number in page.text) == visible
    assert ('View order record' in page.text) == (account == 'internal:3')
    assert 'Current reservation holder' not in page.text
    assert all(code not in page.text for code in codes)
    assert client.get('/regional/history/orders?vin=DEMO0000000000003').status_code == (200 if account == 'internal:3' else 403)


def test_order_owner_does_not_override_vehicle_scope(app):
    with app.extensions['db_session_factory'].begin() as db:
        db.get(Vehicle,'DEMO0000000000003').sharing_scope = 'Local'
        db.get(InternalUser,2).organization_id = 4
    client=app.test_client()
    login(client,'internal:2')
    assert client.get('/inventory/DEMO0000000000003').status_code == 404


def test_customer_history_and_confirmation_show_vehicle_configuration(app):
    client = app.test_client()
    login(client,'customer:1')
    with app.extensions['db_session_factory']() as db:
        order = db.get(SalesOrder,1)
        number = order.order_number
        model, variant, exterior, interior = order.vehicle.variant.model.model_name, order.vehicle.variant.variant_name, order.vehicle.exterior_color, order.vehicle.interior_color
    for url in ('/customer/orders', '/customer/orders/'+number):
        page=client.get(url)
        assert page.status_code == 200
        for value in (model,variant,exterior,interior,number,'UTC'):
            assert value in page.text


def test_general_accounts_grouped_all_retained(tmp_path):
    app=create_app({'TESTING':True,'SECRET_KEY':'accounts-test','DEMO_MODE':True,'DATABASE_URL':f"sqlite:///{tmp_path / 'general.sqlite'}"})
    initialize_database(app.extensions['db_engine'],dataset='general')
    client=app.test_client()
    page=client.get('/accounts')
    assert page.text.count('class="city-account-group"') == 5
    assert page.text.count('class="account-more"') == 5
    assert page.text.count('name="account"') == 82
    for name in ('Shanghai','Hangzhou','Suzhou','Nanjing','Ningbo'):
        assert f'Show 4 more sales accounts in {name}' in page.text
    before=snapshot(app)
    login(client,'internal:6')
    page=client.get('/accounts')
    assert page.text.count('>Switch account</a>') == 1 and 'Sign out' not in page.text
    assert snapshot(app)==before
    app.extensions['db_engine'].dispose()


@pytest.mark.parametrize('backup',[False,True])
def test_optional_reset_backup_and_full_rollback(app,monkeypatch,backup):
    import inventory_app.demo as service
    calls=[]
    monkeypatch.setattr(service,'backup_database',lambda engine:calls.append(True))
    original=service.seed_dataset
    def fail(db,dataset):
        original(db,dataset)
        raise RuntimeError('seed failure')
    monkeypatch.setattr(service,'seed_dataset',fail)
    before=snapshot(app)
    with app.extensions['db_session_factory']() as db:
        generation=db.get(DemoState,1).generation
    with pytest.raises(RuntimeError,match='seed failure'):
        reset_scenario(app.extensions['db_engine'],True,'customer',1,generation,'general','RESET',backup_requested=backup)
    assert calls==([True] if backup else [])
    assert snapshot(app)==before


def test_web_reset_defaults_general_and_does_not_backup_without_checkbox(app,monkeypatch,tmp_path):
    def forbidden(engine):
        raise AssertionError('backup must not be called')
    monkeypatch.setattr('inventory_app.demo.backup_database',forbidden)
    client=app.test_client()
    login(client,'customer:1')
    page=client.get('/demo/reset')
    assert re.search('id="dataset-general"[^>]*checked',page.text)
    assert 'checked' not in re.search('<input[^>]+id="backup-requested"[^>]*>',page.text).group()
    assert re.search('<details[^>]*>.*id="dataset-controlled"',page.text,re.S)
    with client.session_transaction() as s:
        form={'csrf_token':s['csrf'],'generation':s['generation'],'dataset':'general','confirmation':'RESET'}
    assert client.post('/demo/reset',data=form).status_code == 303
    assert not list(tmp_path.glob('*.backup-*.sqlite'))
    with app.extensions['db_session_factory']() as db:
        assert len(db.scalars(select(Vehicle)).all()) == 120
