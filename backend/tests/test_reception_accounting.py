from datetime import datetime, timedelta, timezone
import httpx
import pytest

from app.services import reception_accounting as service

NOW = datetime(2026, 12, 26, 16, 0, tzinfo=timezone.utc)
KEY = "a9b8c7d6e5f4g3h2j1k0m9n8p7q6r5s4"
URL = "https://accounting.example.test/api/integrations/reception/daily-cash"


def configure(monkeypatch):
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_USER_IDS", "1")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_URL", URL)
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_KEY", KEY)
    monkeypatch.setattr(service, "utc_now", lambda: NOW)


def payload():
    return {"business_date": "2026-12-27", "currency": "PHP", "opening_ledger": "100.0000",
            "counted_cash": "120.0000", "variance": "-2.0000", "retrieved_at": NOW.isoformat(),
            "notes": "must not be forwarded"}


def test_scope_validation_and_outage(monkeypatch):
    calls = []
    monkeypatch.setattr(service, "_fetch", lambda url, key: calls.append((url, key)) or payload())
    monkeypatch.delenv("RECEPTION_ACCOUNTING_CASH_ENABLED", raising=False)
    assert service.cash_snapshot(1) is None
    configure(monkeypatch)
    assert service.cash_snapshot(2) is None
    assert calls == []
    result = service.cash_snapshot(1)
    assert result["opening_ledger"] == "100.0000"
    assert set(result) == {"business_date", "currency", "opening_ledger", "counted_cash", "variance", "fetched_at"}
    assert calls == [(URL, KEY)]
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_USER_IDS", "1,bad")
    assert service.cash_snapshot(1) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_USER_IDS", "1")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_URL", URL.replace("https:", "http:"))
    assert service.cash_snapshot(1) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_URL", URL)
    for bad in ({**payload(), "business_date": "2026-12-26"},
                {**payload(), "retrieved_at": (NOW - timedelta(minutes=2)).isoformat()},
                {**payload(), "variance": "NaN"}, {**payload(), "currency": "BANK"}):
        monkeypatch.setattr(service, "_fetch", lambda url, key, bad=bad: bad)
        assert service.cash_snapshot(1) is None
    def fail(url, key):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(service, "_fetch", fail)
    assert service.cash_snapshot(1) is None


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
    assert service.cash_snapshot(1) is None
    data["counted_cash"] = "0.0000"
    result = service.cash_snapshot(1)
    assert result["counted_cash"] == "0.0000"
    assert result["variance"] == "-2.0000"
