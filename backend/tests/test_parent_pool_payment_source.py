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


def intraday():
    return {**aggregate(), "coverage": "reported_pool_receipts",
            "cash": {"submitted": dict(receipt_count=2, centavos=60000, adults=4, children=0),
                     "verified": dict(receipt_count=1, centavos=45000, adults=3, children=0)},
            "gcash": {"submitted": dict(receipt_count=1, centavos=25025, adults=1, children=1),
                      "verified": None}}


def test_intraday_opt_in_partial_then_closed_register(workspace, configured, monkeypatch):
    client, _ = workspace
    data = intraday()
    monkeypatch.setattr(source, "_fetch", lambda _: data)
    assert login(client, 21).status_code == 200

    def pool():
        return client.get(PATH).json()["pool"]

    assert pool()["pending"]["value"] is None
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_INTRADAY_ENABLED", "true")
    result = pool()
    assert result["pending"] == {"state": "reported", "value": 2, "observed_at": NOW.isoformat()}
    cash = result["payments"]["cash"]
    assert cash["submitted"]["state"] == "reported" and cash["submitted"]["value"] == 60000
    assert cash["verified"]["state"] == "verified" and cash["verified"]["value"] == 45000
    assert cash["admissions"]["submitted_kids"]["value"] == 0
    assert cash["admissions"]["submitted_adults"]["state"] == "reported"
    assert cash["admissions"]["verified_adults"]["value"] == 3
    assert result["payments"]["gcash"]["verified"]["value"] is None
    assert result["payments"]["bank"]["submitted"]["value"] is None
    assert result["admissions"]["value"] is None
    data["gcash"] = {"submitted": None, "verified": None}
    data["cash"]["verified"] = data["cash"]["submitted"]
    assert pool()["pending"] == {"state": "reported", "value": 0, "observed_at": NOW.isoformat()}
    assert pool()["payments"]["gcash"]["submitted"]["value"] is None
    data = aggregate()
    assert pool()["pending"]["state"] == "verified"


@pytest.mark.parametrize("bad", [
    {"adults": 5}, {"centavos": 60001}, {"receipt_count": 2}, {"children": 1},
    {"receipt_count": True}, {"centavos": 0}, {"account": "private"}, {"adults": 4},
])
def test_invalid_verified_subset_holds_entire_response(configured, monkeypatch, bad):
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_INTRADAY_ENABLED", "true")
    data = intraday()
    data["cash"]["verified"].update(bad)
    assert source._projection(data) is None


def test_intraday_stale_and_wrong_day_erase_verified_and_pending(workspace, configured, monkeypatch):
    client, _ = workspace
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_INTRADAY_ENABLED", "true")
    data = intraday()
    monkeypatch.setattr(source, "_fetch", lambda _: data)
    assert login(client, 21).status_code == 200
    for change, state in [({"observed_at": (NOW-timedelta(minutes=3)).isoformat()}, "stale"),
                          ({"business_date": "2026-12-27"}, "unavailable")]:
        data.update(change)
        pool = client.get(PATH).json()["pool"]
        for item in [pool["pending"], pool["payments"]["cash"]["submitted"], pool["payments"]["cash"]["verified"]]:
            assert item["state"] == state and item["value"] is None


def test_bank_opt_in_is_exact_and_pending_includes_bank(workspace, configured, monkeypatch):
    client, _ = workspace
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_INTRADAY_ENABLED", "true")
    cash=dict(receipt_count=1,centavos=45000,adults=3,children=0)
    bank=dict(receipt_count=1,centavos=25000,adults=1,children=1)
    payload={**aggregate(),"coverage":"reported_pool_receipts",
             "cash":{"submitted":cash,"verified":cash},
             "gcash":{"submitted":None,"verified":None},
             "bank":{"submitted":bank,"verified":None}}
    monkeypatch.setattr(source,"_fetch",lambda _:payload)
    assert login(client,21).status_code==200
    assert client.get(PATH).json()["pool"]["pending"]["value"] is None
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_BANK_ENABLED","true")
    result=client.get(PATH).json()["pool"]
    assert result["bank_included"] is True
    assert result["pending"]["value"]==1
    assert result["payments"]["bank"]["submitted"]["value"]==25000
    assert result["payments"]["bank"]["verified"]["value"] is None
    assert result["payments"]["gcash"]["submitted"]["value"] is None
    payload["bank"]["verified"]=bank
    assert client.get(PATH).json()["pool"]["pending"]["value"]==0
    payload["bank"]["verified"]={**bank,"centavos":30000}
    assert client.get(PATH).json()["pool"]["pending"]["value"] is None
    payload=aggregate()
    # Consumer opt-in may not silently accept legacy partial coverage.
    assert client.get(PATH).json()["pool"]["pending"]["value"] is None
    payload["bank"]={"centavos":25000,"adults":1,"children":1}
    result=client.get(PATH).json()["pool"]
    assert result["payments"]["bank"]["verified"]["value"]==25000 and result["pending"]["state"]=="verified"
    payload["bank"]["centavos"]=0
    assert client.get(PATH).json()["pool"]["pending"]["value"] is None
