"""Exact Accounting #513 aggregate through the actual isolated parent entry."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.routers import parent_resort_overview as route
from app.services import parent_chiller_receipts as source
from test_parent_resort_viewer_isolation import grant, login, workspace  # noqa: F401

KEY = 'Fict-Operations-9L2uNq5zJ8vT1sD7wC0bR3xA'
NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
PATH = '/api/parent-resort-overview'
# Exact scope revision computed by the Accounting private source fixture.
PIN = 'efe66b1bc2d076f8bdd8fbe09af0860afc9a973e2d469613f35ffa7a916edda4'


def aggregate():
    return {
        'property_id': '253718', 'business_date': '2026-12-30',
        'coverage': 'matched_chiller_ledger_receipts', 'currency': 'PHP',
        'observed_at': NOW.isoformat(), 'scope_revision': PIN,
        'tenders': {'cash': {'receipt_count': 1, 'ledger_net_centavos': 2500},
                    'gcash': {'receipt_count': 1, 'ledger_net_centavos': 2500}},
    }


@pytest.fixture
def configured_chiller(monkeypatch):
    grant(monkeypatch)
    monkeypatch.setattr(route, 'utc_now', lambda: NOW)
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_CHILLER_SOURCE_ENABLED', 'true')
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_CHILLER_PROPERTY_ID', '253718')
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_CHILLER_SCOPE_SHA256', PIN)
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_CHILLER_KEY', KEY)


def test_real_parent_endpoint_reads_only_exact_aggregate(workspace, configured_chiller, monkeypatch):
    client, _ = workspace
    original = httpx.Client
    calls = []
    def accounting(request):
        calls.append(request)
        assert request.url == httpx.URL(source.URL) and request.headers['x-parent-chiller-key'] == KEY
        assert 'cookie' not in request.headers
        assert 'x-pos-chiller-manifest-key' not in request.headers
        return httpx.Response(200, json=aggregate(), headers={'cache-control': 'private, no-store'})
    def loopback(**kwargs):
        assert not kwargs['follow_redirects'] and not kwargs['trust_env']
        return original(transport=httpx.MockTransport(accounting), **kwargs)
    monkeypatch.setattr(source.httpx, 'Client', loopback)
    assert client.get(PATH).status_code == 401
    assert login(client, 24).status_code == 200
    assert client.get(PATH).status_code == 403 and not calls
    assert login(client, 21).status_code == 200
    response = client.get(PATH)
    assert response.status_code == 200 and response.headers['cache-control'] == 'private, no-store'
    data = response.json()
    assert len(calls) == 1
    assert KEY not in response.text and 'scope_revision' not in response.text and 'refund_id' not in response.text
    assert data['chiller']['sales']['value'] == 5000
    assert data['chiller']['matched_receipts']['value'] == 2
    assert {method: (m['sales']['value'], m['matched_receipts']['value'])
            for method, m in data['chiller']['matched_tenders'].items()} == {'cash': (2500, 1), 'gcash': (2500, 1)}
    assert data['chiller']['pending']['value'] is None
    assert data['chiller']['receipt_match_only'] is True
    assert data['ice_cream']['sales']['value'] is None
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_CHILLER_SOURCE_ENABLED', 'false')
    assert client.get(PATH).json()['chiller']['sales']['value'] is None and len(calls) == 1
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_CHILLER_SOURCE_ENABLED', 'true')
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY', KEY)
    assert client.get(PATH).json()['chiller']['sales']['value'] is None and len(calls) == 1


@pytest.mark.parametrize('change,state', [
    ({'property_id': 'OTHER'}, 'unavailable'),
    ({'business_date': '2026-12-29'}, 'unavailable'),
    ({'scope_revision': 'b' * 64}, 'unavailable'),
    ({'currency': 'USD'}, 'unavailable'),
    ({'coverage': 'complete_chiller_sales'}, 'unavailable'),
    ({'observed_at': (NOW - timedelta(minutes=3)).isoformat()}, 'stale'),
    ({'observed_at': (NOW + timedelta(seconds=1)).isoformat()}, 'unavailable'),
    ({'tenders': {'cash': None, 'gcash': None}}, 'unavailable'),
    ({'tenders': {'cash': {'receipt_count': True, 'ledger_net_centavos': 50}, 'gcash': None}}, 'unavailable'),
    ({'tenders': {'cash': {'receipt_count': 1, 'ledger_net_centavos': -1}, 'gcash': None}}, 'unavailable'),
    ({'reference_no': 'FICT-PRIVATE'}, 'unavailable'),
])
def test_unavailable_source_never_invents_sale_value(workspace, configured_chiller, monkeypatch, change, state):
    client, _ = workspace
    monkeypatch.setattr(source, '_fetch', lambda key: {**aggregate(), **change})
    assert login(client, 21).status_code == 200
    result = client.get(PATH).json()
    assert result['chiller']['sales']['value'] is None
    assert result['chiller']['sales']['state'] == state
    tenders = result['chiller']['matched_tenders']
    if tenders is not None:
        assert all(group['sales']['value'] is None and group['matched_receipts']['value'] is None
                   for group in tenders.values())


def test_matching_fully_refunded_receipt_can_show_zero_without_invented_pending(workspace, configured_chiller, monkeypatch):
    client, _ = workspace
    monkeypatch.setattr(source, '_fetch', lambda key: {**aggregate(), 'tenders': {
        'cash': {'receipt_count': 1, 'ledger_net_centavos': 0}, 'gcash': None,
    }})
    assert login(client, 21).status_code == 200
    result = client.get(PATH).json()['chiller']
    assert result['sales']['value'] == 0 and result['matched_receipts']['value'] == 1
    assert result['pending']['value'] is None and result['receipt_match_only']
    assert result['matched_tenders']['cash']['sales']['value'] == 0
    assert result['matched_tenders']['cash']['matched_receipts']['value'] == 1
    assert result['matched_tenders']['gcash']['sales']['state'] == 'unavailable'
    assert result['matched_tenders']['gcash']['sales']['value'] is None
    assert result['matched_tenders']['gcash']['matched_receipts']['value'] is None


def test_duplicate_key_or_bad_response_cache_policy_is_unavailable(monkeypatch):
    key = KEY
    original = httpx.Client
    def fake(request):
        return httpx.Response(200, text='{"tenders":{},"tenders":{}}',
            headers={'content-type': 'application/json', 'cache-control': 'private, no-store'})
    monkeypatch.setattr(source.httpx, 'Client', lambda **kwargs: original(transport=httpx.MockTransport(fake), **kwargs))
    with pytest.raises(ValueError):
        source._fetch(key)


def test_chiller_tender_sum_mismatch_invalidates_entire_projected_source(configured_chiller):
    from app.services.parent_resort_overview import overview_projection
    projected = source._projection(aggregate(), PIN)
    assert projected['matched_ledger_centavos'] == 5000
    for change in ({'matched_ledger_centavos': 5001},
                   {'matched_receipt_count': 3},
                   {'matched_tenders': {'cash': None, 'gcash': None}},
                   {'matched_tenders': {'cash': {'receipt_count': True, 'ledger_net_centavos': 5000}, 'gcash': None}}):
        result = overview_projection(now=NOW, chiller={**projected, **change})['chiller']
        assert result['sales']['value'] is None
        assert result['matched_receipts']['value'] is None
        assert result['matched_tenders'] is None
