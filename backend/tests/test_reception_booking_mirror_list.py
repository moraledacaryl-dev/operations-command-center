from datetime import datetime, timedelta, timezone
from app.services import reception_booking_mirror_list as service

NOW = datetime(2026, 12, 26, 16, 0, tzinfo=timezone.utc)
URL = "http://127.0.0.1:8000/api/integrations/reception/booking-mirror-list"
KEY = "fictional-key-for-booking-evidence-receiver-43ab97"

def test_private_named_list_and_payload_minimization(monkeypatch):
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_USER_IDS", "1")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY", KEY)
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_URL", URL)
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    monkeypatch.setattr(service, "_canonical_staff_link", lambda db, user_id: True)
    row = {"guest_name":"Fictional Guest","room_name":"Suite","unit_name":"Room 5",
           "arrival":"2026-12-27","departure":"2026-12-28","schedule":"arrival",
           "guest_count":2, "mirrored_balance_php":None,"mirrored_at":(NOW-timedelta(days=1)).isoformat(),
           "email":"do-not-forward"}
    payload = {"coverage":"partial_booking_mirror","complete_manifest_verified":False,"property_id":"253718",
               "business_date":"2026-12-27","retrieved_at":NOW.isoformat(),"rows":[row]}
    monkeypatch.setattr(service,"_fetch", lambda url,key: payload)
    assert service.booking_mirror_list(None, 1) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_PROPERTY_ID", "253718")
    assert service.booking_mirror_list(None, 2) is None
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY", KEY)
    assert service.booking_mirror_list(None,1) is None
    monkeypatch.delenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY")
    result = service.booking_mirror_list(None,1)
    assert result["rows"][0]["guest_name"] == "Fictional Guest"
    assert "email" not in result["rows"][0]
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_URL", URL.replace("http://127.0.0.1:8000","https://accounting.hiddenoasis.app"))
    assert service.booking_mirror_list(None,1) is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_URL", URL)
    for field, bad in [("schedule","overnight"),("mirrored_balance_php","unknown"),("guest_count",True),("mirrored_at",(NOW+timedelta(days=1)).isoformat())]:
        original = row[field]
        row[field] = bad
        assert service.booking_mirror_list(None, 1) is None
        row[field] = original
    payload["property_id"] = "456"
    assert service.booking_mirror_list(None,1) is None
    payload["property_id"] = "253718"
    payload["retrieved_at"] = (NOW-timedelta(minutes=2)).isoformat()
    assert service.booking_mirror_list(None,1) is None
