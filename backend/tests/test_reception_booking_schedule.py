from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.services import reception_booking_schedule as service

NOW = datetime(2026, 12, 26, 16, 30, tzinfo=timezone.utc)
KEY = "fictional-unique-schedule-reception-key-f02b"
URL = "https://accounting.example.test/api/integrations/reception/booking-schedule"


def configure(monkeypatch):
    for name, value in {
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_ENABLED": "true",
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_USER_IDS": "1",
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_PROPERTY_ID": "123",
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_URL": URL,
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_HOST": "accounting.example.test",
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_KEY": KEY,
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    monkeypatch.setattr(service, "_canonical_staff_link", lambda db, user_id: True)


def payload():
    return {"coverage": "validated_paginated_scheduled_booking_groups", "business_date": "2026-12-27",
            "timezone": "Asia/Manila", "property_scope_id": 123, "source_read_started_at": NOW.isoformat(),
            "source_read_finished_at": NOW.isoformat(), "scheduled_arrival_booking_groups": 2,
            "scheduled_checkout_booking_groups": 0, "scheduled_overnight_booking_groups": 4,
            "actual_arrival_booking_groups": None, "actual_checkout_booking_groups": None,
            "actual_in_house_guest_count": None, "private_guest": "not forwarded"}


def test_default_off_user_allowlist_property_and_keys(monkeypatch):
    monkeypatch.delenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_ENABLED", raising=False)
    calls = []
    monkeypatch.setattr(service, "_fetch", lambda url, key: calls.append((url,key)) or payload())
    assert service.booking_schedule_snapshot(None, 1) is None
    configure(monkeypatch)
    assert service.booking_schedule_snapshot(None, 2) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_USER_IDS", "1,bad")
    assert service.booking_schedule_snapshot(None, 1) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_USER_IDS", "1")
    for name in ("RECEPTION_ACCOUNTING_CASH_KEY", "RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY",
                 "RECEPTION_POS_SUMMARY_KEY", "RECEPTION_STAFFING_KEY", "PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY"):
        monkeypatch.setenv(name, KEY)
        assert service.booking_schedule_snapshot(None, 1) is None
        monkeypatch.delenv(name)
    for bad in (URL.replace("https:", "http:"), URL.replace("accounting.", "other."),
                URL+"/invalid", URL+"?key=1", URL.replace("accounting.example.test", "accounting.example.test:444")):
        monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_URL", bad)
        assert service.booking_schedule_snapshot(None, 1) is None
    assert calls == []
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_URL", URL)
    result = service.booking_schedule_snapshot(None, 1)
    assert calls == [(URL, KEY)]
    assert result["scheduled_checkout_booking_groups"] == 0
    assert result["actual_in_house_guest_count"] is None
    assert "property_scope_id" not in result and "private_guest" not in result


@pytest.mark.parametrize("change", [
    {"coverage": "partial_mirror_evidence"}, {"timezone": "UTC"},
    {"property_scope_id": 456}, {"property_scope_id": True}, {"business_date": "2026-12-26"},
    {"actual_in_house_guest_count": 0}, {"scheduled_checkout_booking_groups": True},
    {"scheduled_checkout_booking_groups": -1}, {"scheduled_arrival_booking_groups": 1201},
    {"scheduled_overnight_booking_groups": "4"},
    {"source_read_started_at": (NOW-timedelta(seconds=31)).isoformat()},
    {"source_read_finished_at": (NOW+timedelta(seconds=1)).isoformat()},
    {"source_read_finished_at": (NOW-timedelta(seconds=1)).isoformat()},
    {"source_read_started_at": "2026-12-26T16:30:00"},
])
def test_wrong_scope_stale_malformed_or_physical_claims_held(monkeypatch, change):
    configure(monkeypatch)
    monkeypatch.setattr(service, "_fetch", lambda *_: {**payload(), **change})
    assert service.booking_schedule_snapshot(None, 1) is None


def test_missing_actual_null_claim_or_outage_held(monkeypatch):
    configure(monkeypatch)
    data = payload()
    del data["actual_checkout_booking_groups"]
    monkeypatch.setattr(service, "_fetch", lambda *_: data)
    assert service.booking_schedule_snapshot(None, 1) is None
    stale = {**payload(), "source_read_started_at": (NOW-timedelta(seconds=65)).isoformat(),
             "source_read_finished_at": (NOW-timedelta(seconds=65)).isoformat()}
    monkeypatch.setattr(service, "_fetch", lambda *_: stale)
    assert service.booking_schedule_snapshot(None, 1) is None
    def outage(*_):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(service, "_fetch", outage)
    assert service.booking_schedule_snapshot(None, 1) is None


def test_fetch_no_redirect_and_size_bound(monkeypatch):
    real = httpx.Client
    seen = []
    def redirect(request):
        seen.append(request)
        return httpx.Response(302, headers={"Location": "https://other.example.test/"}, request=request)
    monkeypatch.setattr(service.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(redirect), **kw))
    with pytest.raises(httpx.HTTPStatusError):
        service._fetch(URL, KEY)
    assert len(seen)==1 and seen[0].headers["X-Reception-Schedule-Key"] == KEY
    monkeypatch.setattr(service.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, content=b"x"*4097, request=request)), **kw))
    with pytest.raises(ValueError):
        service._fetch(URL, KEY)
