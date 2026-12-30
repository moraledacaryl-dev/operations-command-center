from datetime import datetime, timedelta, timezone

import httpx
import pytest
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


@pytest.fixture
def covered_room_mirror(monkeypatch):
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_USER_IDS", "1")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY", KEY)
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_URL", URL)
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_PROPERTY_ID", "253718")
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    monkeypatch.setattr(service, "_canonical_staff_link", lambda db, user_id: user_id == 1)
    return {
        "coverage": "partial_booking_mirror", "complete_manifest_verified": False,
        "property_id": "253718", "business_date": "2026-12-27",
        "retrieved_at": NOW.isoformat(), "rows": [],
        # Accounting native importer + protected product catalog fixture:
        # two physical components of a combined booked product, and one
        # separate mapped black-status physical product.
        "room_state_coverage": {
            "coverage": "partial_room_state_guard", "property_id": "253718",
            "business_date": "2026-12-27", "observed_at": NOW.isoformat(),
            "physical_registry": {"coverage": "complete_verified_room_registry", "count": 3,
                                  "observed_at": (NOW - timedelta(hours=1)).isoformat()},
            "black_status_subset": {"coverage": "positive_mirrored_provider_black_rooms", "count": 1,
                                    "observed_at": NOW.isoformat()},
            "complete_block_manifest": False,
            "availability": {"state": "unavailable", "count": None,
                             "reason": "provider_availability_and_complete_blocks_missing"},
            "physical_occupancy": {"state": "unavailable", "count": None,
                                    "reason": "authoritative_physical_occupancy_missing"},
        },
    }


def test_existing_named_reception_reader_only_receives_honest_room_state_coverage(monkeypatch, covered_room_mirror):
    original = httpx.Client
    calls = []
    def response(request):
        assert request.url == httpx.URL(URL) and request.headers['x-reception-booking-key'] == KEY
        calls.append(request)
        return httpx.Response(200, json=covered_room_mirror, headers={'cache-control': 'private, no-store'})
    def client(**kwargs):
        assert not kwargs['follow_redirects'] and not kwargs['trust_env']
        return original(transport=httpx.MockTransport(response), **kwargs)
    monkeypatch.setattr(service.httpx, 'Client', client)
    assert service.booking_mirror_list(None, 2) is None and not calls
    result = service.booking_mirror_list(None, 1)
    guard = result['room_state_coverage']
    assert guard['physical_registry']['count'] == 3 and guard['black_status_subset']['count'] == 1
    assert guard['availability']['count'] is None and guard['physical_occupancy']['count'] is None
    assert guard['complete_block_manifest'] is False
    # Parent's existing internal reader intentionally never projects this
    # Reception coverage extension. Confirmed booked-room flow is unchanged.
    parent = service._read_booking_mirror()
    assert 'room_state_coverage' not in parent and parent['rows'] == result['rows']
    assert len(calls) == 2


@pytest.mark.parametrize('case', ['foreign_property', 'wrong_date', 'future', 'stale',
    'complete_blocks', 'invented_available', 'invented_occupied', 'zero_registry',
    'zero_blocks', 'stale_registry', 'stale_blocks', 'block_count_gt_registry',
    'unknown_has_value', 'unknown_registry_with_block', 'private_detail', 'invalid_coverage', 'missing_extension'])
def test_invalid_room_state_extension_never_hides_valid_booking_list(monkeypatch, covered_room_mirror, case):
    guard = covered_room_mirror['room_state_coverage']
    if case == 'foreign_property': guard['property_id'] = '999'
    elif case == 'wrong_date': guard['business_date'] = '2026-12-26'
    elif case == 'future': guard['observed_at'] = (NOW + timedelta(seconds=1)).isoformat()
    elif case == 'stale': guard['observed_at'] = (NOW - timedelta(minutes=2)).isoformat()
    elif case == 'complete_blocks': guard['complete_block_manifest'] = True
    elif case == 'invented_available': guard['availability'] = {'state': 'verified', 'count': 2}
    elif case == 'invented_occupied': guard['physical_occupancy']['count'] = 2
    elif case == 'zero_registry': guard['physical_registry']['count'] = 0
    elif case == 'zero_blocks': guard['black_status_subset']['count'] = 0
    elif case == 'stale_registry': guard['physical_registry']['observed_at'] = (NOW - timedelta(days=2)).isoformat()
    elif case == 'stale_blocks': guard['black_status_subset']['observed_at'] = (NOW - timedelta(minutes=12)).isoformat()
    elif case == 'block_count_gt_registry': guard['black_status_subset']['count'] = 4
    elif case == 'unknown_has_value': guard['black_status_subset']['coverage'] = 'unknown'
    elif case == 'unknown_registry_with_block': guard['physical_registry'] = {
        'coverage': 'unknown', 'count': None, 'observed_at': None}
    elif case == 'private_detail': guard['guest_name'] = 'Fictional private'
    elif case == 'invalid_coverage': guard['coverage'] = 'complete_daily_room_state'
    elif case == 'missing_extension': covered_room_mirror.pop('room_state_coverage')
    monkeypatch.setattr(service, '_fetch', lambda url, key: covered_room_mirror)
    result = service.booking_mirror_list(None, 1)
    assert result and result['room_state_coverage'] is None and result['rows'] == []


def test_no_known_blocks_is_unknown_not_verified_zero(monkeypatch, covered_room_mirror):
    guard = covered_room_mirror['room_state_coverage']
    guard['black_status_subset'] = {'coverage': 'unknown', 'count': None, 'observed_at': None}
    monkeypatch.setattr(service, '_fetch', lambda url, key: covered_room_mirror)
    result = service.booking_mirror_list(None, 1)['room_state_coverage']
    assert result['black_status_subset']['count'] is None
    assert result['availability']['count'] is None and result['physical_occupancy']['count'] is None


def test_duplicate_fields_and_cacheable_private_response_fail_closed(monkeypatch):
    original = httpx.Client
    def duplicate(request):
        return httpx.Response(200, text='{"rows":[],"rows":[]}', headers={
            'content-type': 'application/json', 'cache-control': 'private, no-store'})
    monkeypatch.setattr(service.httpx, 'Client', lambda **kwargs: original(transport=httpx.MockTransport(duplicate), **kwargs))
    with pytest.raises(ValueError):
        service._fetch(URL, KEY)
    def cacheable(request):
        return httpx.Response(200, json={'rows': []}, headers={'cache-control': 'public, max-age=120'})
    monkeypatch.setattr(service.httpx, 'Client', lambda **kwargs: original(transport=httpx.MockTransport(cacheable), **kwargs))
    with pytest.raises(ValueError):
        service._fetch(URL, KEY)
