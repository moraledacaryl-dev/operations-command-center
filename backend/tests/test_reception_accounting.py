from datetime import datetime, timedelta, timezone
import httpx
import pytest
from types import SimpleNamespace

from app.services import reception_accounting as service

NOW = datetime(2026, 12, 26, 16, 0, tzinfo=timezone.utc)
KEY = "a9b8c7d6e5f4g3h2j1k0m9n8p7q6r5s4"
URL = "https://accounting.example.test/api/integrations/reception/daily-cash"
SUMMARY_URL = "https://accounting.example.test/api/integrations/reception/daily-drawer-summary"


def user(user_id):
    return SimpleNamespace(id=user_id, is_active=True)


def configure(monkeypatch):
    # Router tests exercise the real identity mapping table.
    monkeypatch.setattr(service, "_mapped", lambda db, actor: True)
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_USER_IDS", "1")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_URL", URL)
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_USER_IDS", "1")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_URL", SUMMARY_URL)
    monkeypatch.setenv("RECEPTION_ACCOUNTING_TRUSTED_HOSTS", "accounting.example.test")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_KEY", KEY)
    monkeypatch.setattr(service, "utc_now", lambda: NOW)


def payload():
    return {"business_date": "2026-12-27", "currency": "PHP", "opening_ledger": "100.0000",
            "counted_cash": "120.0000", "variance": "-2.0000", "retrieved_at": NOW.isoformat(),
            "source_updated_at": NOW.isoformat(), "notes": "must not be forwarded"}


def summary_payload():
    return {
        "business_date": "2026-12-27", "currency": "PHP", "opening_ledger": "120.0000",
        "money_in": "67.0000", "money_out": "12.0000", "transfer_in": "3.0000",
        "transfer_out": "8.0000", "expected_cash": "170.0000", "reconciliation_status": "missing",
        "counted_cash": None, "variance": None, "source_updated_at": None, "retrieved_at": NOW.isoformat(),
        "bank_balance": "private",
    }


def test_scope_validation_and_outage(monkeypatch):
    calls = []
    monkeypatch.setattr(service, "_fetch", lambda url, key: calls.append((url, key)) or payload())
    monkeypatch.delenv("RECEPTION_ACCOUNTING_CASH_ENABLED", raising=False)
    assert service.cash_snapshot(None, user(1)) is None
    configure(monkeypatch)
    assert service.cash_snapshot(None, user(2)) is None
    assert calls == []
    result = service.cash_snapshot(None, user(1))
    assert result["opening_ledger"] == "100.0000"
    assert set(result) == {"business_date", "currency", "opening_ledger", "counted_cash", "variance", "fetched_at"}
    assert calls == [(URL, KEY)]
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_USER_IDS", "1,bad")
    assert service.cash_snapshot(None, user(1)) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_USER_IDS", "1")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_URL", URL.replace("https:", "http:"))
    assert service.cash_snapshot(None, user(1)) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_URL", URL)
    for bad in ({**payload(), "business_date": "2026-12-26"},
                {**payload(), "retrieved_at": (NOW - timedelta(minutes=2)).isoformat()},
                {**payload(), "variance": "NaN"}, {**payload(), "currency": "BANK"},
                {**payload(), "currency": "USD"}, {**payload(), "source_updated_at": None}):
        monkeypatch.setattr(service, "_fetch", lambda url, key, bad=bad: bad)
        assert service.cash_snapshot(None, user(1)) is None
    def fail(url, key):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(service, "_fetch", fail)
    assert service.cash_snapshot(None, user(1)) is None


def test_transport_does_not_follow_redirects_and_caps_response(monkeypatch):
    real_client = httpx.Client
    seen = []
    def handler(request):
        seen.append(request)
        return httpx.Response(302, headers={"Location": "https://other.example.test/"}, request=request)
    monkeypatch.setattr(service.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    with pytest.raises(httpx.HTTPStatusError):
        service._fetch(URL, KEY)
    assert len(seen) == 1 and seen[0].headers["X-Reception-Cash-Key"] == KEY
    def huge(request):
        return httpx.Response(200, content=b"x" * 16385, request=request)
    monkeypatch.setattr(service.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(huge), **kw))
    with pytest.raises(ValueError):
        service._fetch(URL, KEY)


def test_negative_count_is_held_but_zero_is_valid(monkeypatch):
    configure(monkeypatch)
    data = payload()
    monkeypatch.setattr(service, "_fetch", lambda url, key: data)
    data["counted_cash"] = "-0.0001"
    assert service.cash_snapshot(None, user(1)) is None
    data["counted_cash"] = "0.0000"
    result = service.cash_snapshot(None, user(1))
    assert result["counted_cash"] == "0.0000"
    assert result["variance"] == "-2.0000"


def test_summary_is_separately_default_off_and_allowlisted(monkeypatch):
    calls = []
    monkeypatch.setattr(service, "_fetch", lambda url, key: calls.append((url, key)) or summary_payload())
    configure(monkeypatch)
    monkeypatch.delenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_ENABLED")
    assert service.drawer_summary(None, user(1)) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_USER_IDS", "2")
    assert service.drawer_summary(None, user(1)) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_USER_IDS", "1,2147483648")
    assert service.drawer_summary(None, user(1)) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_USER_IDS", "1")
    assert calls == []
    assert service.drawer_summary(None, user(1))["counted_cash"] is None
    assert calls == [(SUMMARY_URL, KEY)]


@pytest.mark.parametrize("url", [
    SUMMARY_URL.replace("https:", "http:"),
    SUMMARY_URL.replace("accounting.example.test", "accounting.example.test.evil.test"),
    SUMMARY_URL.replace("accounting.example.test", "accounting.example.test@evil.test"),
    SUMMARY_URL.replace("accounting.example.test", "accounting.example.test:8443"),
    SUMMARY_URL + "?key=secret", SUMMARY_URL + "#fragment",
    SUMMARY_URL.replace("/api/", "/wrong/api/"), URL,
])
def test_invalid_summary_destination_never_sends_credential(monkeypatch, url):
    configure(monkeypatch)
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_URL", url)
    monkeypatch.setattr(service, "_fetch", lambda *args: pytest.fail("Credential sent to untrusted destination"))
    assert service.drawer_summary(None, user(1)) is None


@pytest.mark.parametrize("patch", [
    {"business_date": "2026-12-26"}, {"currency": "USD"}, {"money_in": "67.0"},
    {"money_in": 67}, {"money_in": "NaN"}, {"money_in": "1e2"},
    {"money_in": "0067.00000"}, {"transfer_in": "-3.0000"},
    {"expected_cash": "169.0000"}, {"reconciliation_status": "unknown"},
    {"counted_cash": "170.0000"}, {"variance": "0.0000"}, {"source_updated_at": NOW.isoformat()},
    {"retrieved_at": (NOW + timedelta(seconds=1)).isoformat()},
    {"retrieved_at": (NOW - timedelta(seconds=61)).isoformat()}, {"retrieved_at": "2026-12-26T16:00:00"},
    {"money_in": "10000000000000000.0000"},
])
def test_invalid_summary_is_held(monkeypatch, patch):
    configure(monkeypatch)
    monkeypatch.setattr(service, "_fetch", lambda *args: {**summary_payload(), **patch})
    assert service.drawer_summary(None, user(1)) is None


def test_summary_preserves_only_whitelisted_fields_and_consistent_count(monkeypatch):
    configure(monkeypatch)
    data = summary_payload()
    monkeypatch.setattr(service, "_fetch", lambda *args: data)
    result = service.drawer_summary(None, user(1))
    assert set(result) == {"business_date", "currency", "opening_ledger", "money_in", "money_out",
                           "transfer_in", "transfer_out", "expected_cash", "reconciliation_status",
                           "counted_cash", "variance", "source_updated_at", "retrieved_at", "fetched_at"}
    assert result["expected_cash"] == "170.0000"
    assert result["counted_cash"] is None and result["variance"] is None
    data.update(reconciliation_status="closed", counted_cash="0.0000", variance="-170.0000", source_updated_at=NOW.isoformat())
    result = service.drawer_summary(None, user(1))
    assert result["counted_cash"] == "0.0000" and result["variance"] == "-170.0000"
    data["variance"] = "-169.0000"
    assert service.drawer_summary(None, user(1)) is None
    data["variance"] = "-170.0000"
    data["source_updated_at"] = (NOW + timedelta(seconds=1)).isoformat()
    assert service.drawer_summary(None, user(1)) is None
    data.update(reconciliation_status="ambiguous", counted_cash=None, variance=None, source_updated_at=None)
    assert service.drawer_summary(None, user(1))["reconciliation_status"] == "ambiguous"


def test_summary_holds_transport_failure_and_never_reuses_other_integration_key(monkeypatch):
    configure(monkeypatch)
    calls = []
    monkeypatch.setenv("INTEGRATION_API_KEY", KEY)
    monkeypatch.setattr(service, "_fetch", lambda *args: calls.append(args))
    assert service.drawer_summary(None, user(1)) is None and calls == []
    monkeypatch.delenv("INTEGRATION_API_KEY")
    def fail(*args):
        raise httpx.ConnectError("outage")
    monkeypatch.setattr(service, "_fetch", fail)
    assert service.drawer_summary(None, user(1)) is None


def test_missing_canonical_staff_mapping_never_fetches(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(service, "_mapped", lambda db, actor: False)
    monkeypatch.setattr(service, "_fetch", lambda *args: pytest.fail("Unmapped user reached Accounting"))
    assert service.cash_snapshot(None, user(1)) is None
    assert service.drawer_summary(None, user(1)) is None


def test_source_specific_and_other_reception_credentials_cannot_be_reused(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(service, "_fetch", lambda *args: pytest.fail("Reused credential sent"))
    monkeypatch.setenv("INTEGRATION_API_KEYS_JSON", '{"accounting_program":"' + KEY + '"}')
    assert service.drawer_summary(None, user(1)) is None
    monkeypatch.delenv("INTEGRATION_API_KEYS_JSON")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY", KEY)
    assert service.drawer_summary(None, user(1)) is None


def test_exact_private_loopback_drawer_only(monkeypatch):
    configure(monkeypatch)
    calls = []
    monkeypatch.setattr(service, "_fetch", lambda url, key: calls.append(url) or summary_payload())
    url = "http://127.0.0.1:8000/api/integrations/reception/daily-drawer-summary"
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_URL", url)
    assert service.drawer_summary(None, user(1)) is not None
    for bad in (url.replace("8000", "8100"), url.replace("127.0.0.1", "localhost"), url + "?x=1"):
        monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_URL", bad)
        assert service.drawer_summary(None, user(1)) is None
    assert calls == [url]
