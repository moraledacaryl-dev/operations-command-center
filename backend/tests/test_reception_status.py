from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from app.services import reception_status as service

NOW = datetime(2026, 12, 26, 17, tzinfo=timezone.utc)
POS_KEY = "a9b8c7d6e5f4g3h2j1k0m9n8p7q6r5s4"
STAFF_KEY = "z9y8x7w6v5u4t3s2r1q0p9o8n7m6l5k4"
POS_URL = "http://127.0.0.1:8100/api/kitchen/operations-summary"
STAFF_URL = "http://127.0.0.1:8200/api/v1/integrations/reception/staffing"


def pos_payload():
    station = {"active_lines": 1, "active_orders": 1,
               "line_statuses": {"queued": 0, "acknowledged": 1, "in_progress": 0, "ready": 0}}
    return {"business_date": "2026-12-27", "observed_at": NOW.isoformat(), "ticket_scope": "all_active_kds_lines",
            "stations": {station_name: dict(station) for station_name in service.STATIONS},
            "breakfast_drinks": {"state": "disabled"}, "private_notes": "do not disclose"}


def staff_payload():
    who = {"source_staff_id": 123, "employee_code": "EMP-TEST", "display_name": "Fictional Employee",
           "department": "Kitchen", "position": "Cook", "salary": 100000}
    return {"business_date": "2026-12-27", "observed_at": NOW.isoformat(),
            "schedule": {"state": "published", "shifts_today": [{**who, "scheduled_now": True,
                          "scheduled_start": "2026-12-26T22:00:00+08:00", "scheduled_end": "2026-12-27T06:00:00+08:00"}]},
            "attendance": {"state": "records_available", "scope": "current_business_date_only", "physical_presence_verified": False,
                           "records": [{**who, "recorded_in": "2026-12-27T00:30:00+08:00", "recorded_out": None, "record_state": "open_record"}]}}


def configure(monkeypatch, user_ids="1"):
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    for prefix, url, key in (
        ("RECEPTION_POS_SUMMARY", POS_URL, POS_KEY),
        ("RECEPTION_STAFFING", STAFF_URL, STAFF_KEY),
    ):
        for field, value in (("ENABLED", "true"), ("USER_IDS", user_ids), ("URL", url), ("KEY", key)):
            monkeypatch.setenv(prefix + "_" + field, value)


def test_scope_allowlist_mapping_and_no_false_counts(monkeypatch):
    db = Mock()
    mapping = db.query.return_value.filter_by.return_value.limit.return_value
    mapping.all.return_value = [("101",)]
    user = SimpleNamespace(id=1, is_active=True)
    calls = []
    monkeypatch.setattr(service, "_fetch", lambda *args: calls.append(args) or pos_payload())
    monkeypatch.delenv("RECEPTION_POS_SUMMARY_ENABLED", raising=False)
    assert service.pos_summary(db, user) is None and calls == []
    configure(monkeypatch)
    assert service.pos_summary(db, SimpleNamespace(id=2, is_active=True)) is None
    assert service.pos_summary(db, SimpleNamespace(id=1, is_active=False)) is None
    for bad_mapping in ([], [("not-id",)], [("1",), ("2",)]):
        mapping.all.return_value = bad_mapping
        assert service.pos_summary(db, user) is None
    assert calls == []
    mapping.all.return_value = [("101",)]
    result = service.pos_summary(db, user)
    assert result["stations"]["cafe"]["active_orders"] == 1
    assert result["breakfast_drinks"] == {"state": "disabled"}
    assert "private_notes" not in result
    assert calls == [(POS_URL, POS_KEY, "X-POS-Reception-Key")]
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_URL", POS_URL.replace("127.0.0.1", "example.test"))
    assert service.pos_summary(db, user) is None
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_URL", POS_URL)
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_KEY", STAFF_KEY)
    assert service.pos_summary(db, user) is None
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_KEY", POS_KEY)
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_USER_IDS", "1,invalid")
    assert service.pos_summary(db, user) is None
    assert len(calls) == 1


def test_response_freshness_and_privacy(monkeypatch):
    configure(monkeypatch)
    pos = pos_payload()
    pos["stations"]["bar"] = {"active_lines": 0, "active_orders": 0,
        "line_statuses": {"queued": 0, "acknowledged": 0, "in_progress": 0, "ready": 0}}
    assert service._pos_projection(pos)["stations"]["bar"]["active_orders"] == 0
    for stamp in (NOW + timedelta(seconds=1), NOW - timedelta(seconds=61)):
        with pytest.raises(ValueError):
            service._pos_projection({**pos, "observed_at": stamp.isoformat()})
    with pytest.raises(ValueError):
        service._pos_projection({**pos, "business_date": "2026-12-26"})
    pos["stations"]["bar"]["active_orders"] = True
    with pytest.raises(ValueError):
        service._pos_projection(pos)
    staff = staff_payload()
    result = service._staff_projection(staff)
    assert result["schedule"]["scheduled_now_count"] == 1
    assert result["attendance"]["recorded_people"] == 1
    assert result["attendance"]["physical_presence_verified"] is False
    assert result["attendance"]["records"][0]["record_state"] == "open_record"
    assert all(term not in str(result) for term in ("EMP-TEST", "source_staff_id", "salary"))
    staff["schedule"]["state"] = "unavailable"
    staff["schedule"]["shifts_today"] = None
    staff["attendance"]["state"] = "unverified"
    staff["attendance"]["records"] = None
    result = service._staff_projection(staff)
    assert result["schedule"]["scheduled_now_count"] is None
    assert result["attendance"]["recorded_people"] is None
    staff = staff_payload()
    staff["attendance"]["records"][0]["recorded_in"] = "2026-12-27T02:00:00+08:00"
    with pytest.raises(ValueError):
        service._staff_projection(staff)
    staff = staff_payload()
    staff["attendance"]["physical_presence_verified"] = True
    with pytest.raises(ValueError):
        service._staff_projection(staff)


def test_transport_refuses_redirect_and_limits_body(monkeypatch):
    real_client = httpx.Client
    seen = []
    def redirect(request):
        seen.append(request)
        return httpx.Response(302, headers={"Location": "https://example.test/"}, request=request)
    monkeypatch.setattr(service.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(redirect), **kw))
    with pytest.raises(httpx.HTTPStatusError):
        service._fetch(POS_URL, POS_KEY, "X-POS-Reception-Key")
    assert len(seen) == 1 and seen[0].headers["X-POS-Reception-Key"] == POS_KEY
    def large(request):
        return httpx.Response(200, content=b"x" * (service.MAX_RESPONSE_BYTES + 1), request=request)
    monkeypatch.setattr(service.httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(large), **kw))
    with pytest.raises(ValueError):
        service._fetch(POS_URL, POS_KEY, "X-POS-Reception-Key")
