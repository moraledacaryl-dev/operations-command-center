from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.routers import parent_resort_overview as route
from app.services import parent_pool_payments as source
from test_parent_resort_viewer_isolation import grant, login, workspace  # noqa: F401


KEY = "Fict-ParentKey-h2z8qC6E1xP4Nv9L3f"
NOW = datetime(2026, 12, 28, 15, 30, tzinfo=timezone.utc)
MANILA_DAY = "2026-12-28"
PATH = "/api/parent-resort-overview"


def aggregate():
    return {
        "property_id": "253718", "business_date": MANILA_DAY, "observed_at": NOW.isoformat(),
        "coverage": "complete_pool_receipt_evidence", "currency": "PHP",
        "cash": {"centavos": 45000, "adults": 3, "children": 0},
        "gcash": {"centavos": 25025, "adults": 1, "children": 1},
    }


@pytest.fixture
def configured(monkeypatch):
    grant(monkeypatch)
    monkeypatch.setattr(route, "utc_now", lambda: NOW)
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_SOURCE_ENABLED", "true")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_PROPERTY_ID", "253718")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY", KEY)


def test_exact_parent_grant_and_default_off(workspace, configured, monkeypatch):
    client, _ = workspace
    calls = []
    monkeypatch.setattr(source, "_fetch", lambda key: calls.append(key) or aggregate())
    assert client.get(PATH).status_code == 401
    assert login(client, 24).status_code == 200
    assert client.get(PATH).status_code == 403
    assert calls == []
    assert login(client, 21).status_code == 200
    monkeypatch.delenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_SOURCE_ENABLED")
    assert client.get(PATH).json()["pool"]["payments"]["cash"]["verified"]["value"] is None
    assert calls == []
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_SOURCE_ENABLED", "true")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_KEY", KEY)
    assert client.get(PATH).json()["pool"]["payments"]["cash"]["verified"]["value"] is None
    assert calls == []


def test_transport_and_aggregates_through_named_parent_entry(workspace, configured, monkeypatch):
    client, _ = workspace
    direct_client = httpx.Client
    requests = []

    def accounting(request):
        requests.append(request)
        return httpx.Response(200, json=aggregate())

    def loopback_client(**kwargs):
        assert not kwargs["follow_redirects"] and not kwargs["trust_env"]
        return direct_client(transport=httpx.MockTransport(accounting), **kwargs)

    monkeypatch.setattr(source.httpx, "Client", loopback_client)
    assert login(client, 21).status_code == 200
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert len(requests) == 1
    assert str(requests[0].url) == source.URL
    assert requests[0].headers["X-Parent-Pool-Payments-Key"] == KEY
    assert "cookie" not in requests[0].headers
    assert KEY not in response.text
    data = response.json()
    payments = data["pool"]["payments"]
    assert payments["cash"]["verified"]["value"] == payments["cash"]["submitted"]["value"] == 45000
    assert payments["cash"]["admissions"]["verified_adults"]["value"] == 3
    assert payments["cash"]["admissions"]["verified_kids"]["value"] == 0
    assert payments["gcash"]["verified"]["value"] == 25025
    assert payments["gcash"]["admissions"]["verified_kids"]["value"] == 1
    assert payments["bank"]["verified"]["value"] is None
    assert data["pool"]["pending"]["value"] == 0
    assert data["chiller"]["sales"]["value"] is None and data["ice_cream"]["sales"]["value"] is None


@pytest.mark.parametrize(("changes", "status"), [
    ({"coverage": "staff_reported"}, "unavailable"),
    ({"business_date": "2026-12-29"}, "unavailable"),
    ({"property_id": "1"}, "unavailable"),
    ({"gcash": {"centavos": 25025, "adults": 1}}, "unavailable"),
    ({"cash": {"centavos": 1, "adults": True, "children": 0}}, "unavailable"),
    ({"receipt_no": "Fict-private"}, "unavailable"),
    ({"observed_at": (NOW - timedelta(minutes=3)).isoformat()}, "stale"),
])
def test_partial_stale_or_foreign_data_cannot_be_reported(workspace, configured, monkeypatch, changes, status):
    client, _ = workspace
    monkeypatch.setattr(source, "_fetch", lambda _: {**aggregate(), **changes})
    assert login(client, 21).status_code == 200
    data = client.get(PATH).json()["pool"]
    assert data["pending"]["value"] is None
    assert data["payments"]["cash"]["verified"]["state"] == status
    assert data["payments"]["cash"]["verified"]["value"] is None
