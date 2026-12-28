from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.services import reception_booking_source as service

NOW = datetime(2026, 12, 26, 16, 0, tzinfo=timezone.utc)
KEY = "fictional-key-for-booking-evidence-receiver-43ab97"
URL = "https://accounting.example.test/api/integrations/reception/booking-source-evidence"


def configure(monkeypatch):
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_USER_IDS", "1")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_URL", URL)
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_HOST", "accounting.example.test")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY", KEY)
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    monkeypatch.setattr(service, "_canonical_staff_link", lambda db, user_id: True)


def payload():
    return {
        "coverage": "partial_mirror_evidence",
        "complete_manifest_verified": False,
        "source_heartbeat_at": None,
        "latest_linked_successful_mirror_at": (NOW - timedelta(days=1)).isoformat(),
        "latest_mapped_error_attempt_at": None,
        "retrieved_at": NOW.isoformat(),
        "private": "do not forward", "unexpected_balance": 12345,
    }


def test_scope_default_off_allowlist_and_exact_destination(monkeypatch):
    calls = []
    monkeypatch.setattr(service, "_fetch", lambda url, key: calls.append((url, key)) or payload())
    monkeypatch.delenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED", raising=False)
    assert service.booking_source_evidence(None, 1) is None
    configure(monkeypatch)
    assert service.booking_source_evidence(None, 2) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_USER_IDS", "1,broken")
    assert service.booking_source_evidence(None, 1) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_USER_IDS", "1")
    for bad in (URL.replace("https:", "http:"), URL.replace("accounting.", "other."),
                URL+"?key=abc", URL+"/other"):
        monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_URL", bad)
        assert service.booking_source_evidence(None, 1) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_URL", URL)
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_KEY", KEY)
    assert service.booking_source_evidence(None, 1) is None
    assert calls == []
    monkeypatch.delenv("RECEPTION_ACCOUNTING_CASH_KEY")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY", KEY)
    assert service.booking_source_evidence(None, 1) is None and calls == []
    monkeypatch.delenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY")
    result = service.booking_source_evidence(None, 1)
    assert calls == [(URL, KEY)]
    assert result["complete_manifest_verified"] is False and result["source_heartbeat_at"] is None
    assert set(result) == {"coverage", "complete_manifest_verified", "source_heartbeat_at",
                           "latest_linked_successful_mirror_at", "latest_mapped_error_attempt_at", "fetched_at"}


def test_stale_malformed_and_future_evidence_hold(monkeypatch):
    configure(monkeypatch)
    for bad in (
        {**payload(), "coverage": "complete"}, {**payload(), "complete_manifest_verified": 0},
        {**payload(), "source_heartbeat_at": NOW.isoformat()},
        {**payload(), "retrieved_at": (NOW - timedelta(minutes=2)).isoformat()},
        {**payload(), "retrieved_at": (NOW + timedelta(seconds=1)).isoformat()},
        {**payload(), "latest_linked_successful_mirror_at": "invalid"},
        {**payload(), "latest_mapped_error_attempt_at": (NOW + timedelta(seconds=1)).isoformat()},
    ):
        monkeypatch.setattr(service, "_fetch", lambda url, key, bad=bad: bad)
        assert service.booking_source_evidence(None, 1) is None
    def fail(url, key):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(service, "_fetch", fail)
    assert service.booking_source_evidence(None, 1) is None


def test_transport_no_redirect_or_oversized_response(monkeypatch):
    real = httpx.Client
    seen = []
    def redirect(request):
        seen.append(request)
        return httpx.Response(302, headers={"Location": "https://other.example.test/"}, request=request)
    monkeypatch.setattr(service.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(redirect), **kw))
    with pytest.raises(httpx.HTTPStatusError):
        service._fetch(URL, KEY)
    assert len(seen) == 1 and seen[0].headers["X-Reception-Booking-Key"] == KEY
    def huge(request):
        return httpx.Response(200, content=b"x" * 4097, request=request)
    monkeypatch.setattr(service.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(huge), **kw))
    with pytest.raises(ValueError):
        service._fetch(URL, KEY)


def test_private_loopback_mirror_only(monkeypatch):
    configure(monkeypatch)
    calls = []
    monkeypatch.setattr(service, "_fetch", lambda url, key: calls.append(url) or payload())
    url = "http://127.0.0.1:8000/api/integrations/reception/booking-source-evidence"
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_URL", url)
    assert service.booking_source_evidence(None, 1) is not None
    for bad in (url.replace("8000", "8100"), url.replace("127.0.0.1", "localhost"), url + "?x=1"):
        monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_URL", bad)
        assert service.booking_source_evidence(None, 1) is None
    assert calls == [url]
