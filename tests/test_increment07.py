"""Inventory Explorer projection and result-target regressions."""
import pytest
from test_increment06 import app, login
from inventory_app.analytics import build_overview
from inventory_app.seed import DEMO_NOW

@pytest.mark.parametrize("filters", [{}, {"availability":"all"}, {"purpose":"Display"}, {"purpose":"Test Drive","availability":"Available"}])
def test_purpose_buckets_reconcile_with_filtered_inventory(app, filters):
    with app.extensions['db_session_factory']() as db:
        report = build_overview(db, DEMO_NOW, filters)
        buckets = report['structure']['purposes']
        assert {b['label'] for b in buckets} == {'Ordinary Stock', 'Display', 'Test Drive'}
        assert sum(b['count'] for b in buckets) == report['structure']['total']
        if filters.get('purpose'):
            assert all(b['count'] == 0 for b in buckets if b['label'] != filters['purpose'])
        assert report['metrics'] == build_overview(db, DEMO_NOW, {})['metrics']

def test_explorer_submit_targets_results(app):
    client = app.test_client()
    login(client, 'internal:3')
    response = client.get('/regional?purpose=Display')
    assert response.status_code == 200
    assert 'action="/regional#explorer-results"' in response.text
    assert 'id="explorer-results"' in response.text
    assert 'chart-purposes' in response.text
    assert 'Choose Analyze inventory to apply your selections.' in response.text
