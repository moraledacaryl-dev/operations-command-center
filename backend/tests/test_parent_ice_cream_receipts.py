"""Provisional Ice Cream aggregate through the actual isolated parent route."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.routers import parent_resort_overview as route
from app.services import parent_ice_cream_receipts as source
from test_parent_resort_viewer_isolation import grant, login, workspace  # noqa: F401

KEY = 'Fict-IceCream-7S4vH1pC8xT2aL5nR9zK3uB'
NOW = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
PATH = '/api/parent-resort-overview'
SCOPE = 'e' * 64
RECEIPTS = 'f' * 64


def aggregate():
    # Same typed aggregate as the Accounting fictional receipt fixture:
    # two independently approved manual receipts (50 + 24.50), other Café
    # receipts excluded. Digests are opaque fictional pins in this test.
    return {
        'property_id': '253718', 'business_date': '2026-12-30', 'observed_at': NOW.isoformat(),
        'currency': 'PHP', 'coverage': 'reviewed_ice_cream_manual_cash_receipts',
        'source': 'daily_cash_staff', 'complete': False, 'scope_sha256': SCOPE,
        'receipt_set_sha256': RECEIPTS, 'receipt_count': 2, 'recorded_cash_centavos': 7450,
    }


@pytest.fixture
def configured_ice_cream(monkeypatch):
    grant(monkeypatch)
    monkeypatch.setattr(route, 'utc_now', lambda: NOW)
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_SOURCE_ENABLED', 'true')
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_PROPERTY_ID', '253718')
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_SCOPE_SHA256', SCOPE)
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_KEY', KEY)


def test_private_ice_cream_aggregate_through_named_parent_entry(workspace, configured_ice_cream, monkeypatch):
    client, _ = workspace
    original = httpx.Client
    calls = []
    def accounting(request):
        calls.append(request)
        assert request.url == httpx.URL(source.URL)
        assert request.headers['x-parent-ice-cream-key'] == KEY
        assert 'cookie' not in request.headers and 'x-parent-chiller-key' not in request.headers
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
    assert KEY not in response.text and SCOPE not in response.text and RECEIPTS not in response.text
    assert 'receipt_set_sha256' not in response.text and 'scope_sha256' not in response.text
    ice = data['ice_cream']
    assert ice['sales']['value'] == 7450 and ice['reviewed_receipts']['value'] == 2
    assert ice['pending']['value'] is None and ice['manual_cash_only'] is True
    assert data['chiller']['sales']['value'] is None
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_SOURCE_ENABLED', 'false')
    assert client.get(PATH).json()['ice_cream']['sales']['value'] is None and len(calls) == 1
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_SOURCE_ENABLED', 'true')
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_CHILLER_KEY', KEY)
    assert client.get(PATH).json()['ice_cream']['sales']['value'] is None and len(calls) == 1


@pytest.mark.parametrize('change,state', [
    ({'property_id': 'OTHER'}, 'unavailable'),
    ({'business_date': '2026-12-29'}, 'unavailable'),
    ({'scope_sha256': 'b' * 64}, 'unavailable'),
    ({'receipt_set_sha256': 'not-valid-hash'}, 'unavailable'),
    ({'currency': 'USD'}, 'unavailable'),
    ({'source': 'pos'}, 'unavailable'),
    ({'coverage': 'complete_ice_cream_sales'}, 'unavailable'),
    ({'complete': True}, 'unavailable'),
    ({'observed_at': (NOW - timedelta(minutes=3)).isoformat()}, 'stale'),
    ({'observed_at': (NOW + timedelta(seconds=1)).isoformat()}, 'unavailable'),
    ({'receipt_count': 0, 'recorded_cash_centavos': 0}, 'unavailable'),
    ({'receipt_count': True}, 'unavailable'),
    ({'recorded_cash_centavos': 0}, 'unavailable'),
    ({'recorded_cash_centavos': -1}, 'unavailable'),
    ({'receipt_no': 'FICT-PRIVATE'}, 'unavailable'),
])
def test_invalid_source_never_invents_ice_cream_total(workspace, configured_ice_cream, monkeypatch, change, state):
    client, _ = workspace
    monkeypatch.setattr(source, '_fetch', lambda key: {**aggregate(), **change})
    assert login(client, 21).status_code == 200
    result = client.get(PATH).json()
    assert result['ice_cream']['sales']['value'] is None
    assert result['ice_cream']['sales']['state'] == state


def test_receipt_set_pin_and_ordinary_current_day_snapshot(workspace, configured_ice_cream, monkeypatch):
    client, _ = workspace
    monkeypatch.setenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_RECEIPT_SET_SHA256', RECEIPTS)
    monkeypatch.setattr(source, '_fetch', lambda key: aggregate())
    assert login(client, 21).status_code == 200
    assert client.get(PATH).json()['ice_cream']['sales']['value'] == 7450
    monkeypatch.setattr(source, '_fetch', lambda key: {**aggregate(), 'receipt_set_sha256': 'd' * 64,
                                                      'receipt_count': 3, 'recorded_cash_centavos': 8450})
    assert client.get(PATH).json()['ice_cream']['sales']['value'] is None
    monkeypatch.delenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_RECEIPT_SET_SHA256')
    assert client.get(PATH).json()['ice_cream']['sales']['value'] == 8450


def test_duplicate_fields_and_no_store_transport_rejected(monkeypatch):
    original = httpx.Client
    def fake(request):
        return httpx.Response(200, text='{"receipt_count":2,"receipt_count":3}',
            headers={'content-type': 'application/json', 'cache-control': 'private, no-store'})
    monkeypatch.setattr(source.httpx, 'Client', lambda **kwargs: original(transport=httpx.MockTransport(fake), **kwargs))
    with pytest.raises(ValueError):
        source._fetch(KEY)
    def cacheable(request):
        return httpx.Response(200, json=aggregate(), headers={'cache-control': 'public, max-age=120'})
    monkeypatch.setattr(source.httpx, 'Client', lambda **kwargs: original(transport=httpx.MockTransport(cacheable), **kwargs))
    with pytest.raises(ValueError):
        source._fetch(KEY)
