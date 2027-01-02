import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app import models
from app.auth import hash_password
from app.database import Base, get_db
from app.integration_models import AccountingRoomBooking, ExternalUserIdentity
from app.main import app
from app.routers.housekeeping import ITEMS

NOW = datetime(2026, 11, 2, 17, tzinfo=timezone.utc)  # November 3 in Manila
PASSWORD = "Fictional-Staff-917!"
BASE_URL = "https://testserver"
ORIGIN = "http://localhost:3000"


@pytest.fixture
def workspace(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'reception.db'}")
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 0"))
    session = sessionmaker(bind=engine)
    monkeypatch.setattr("app.session_lifecycle.SessionLocal", session)
    monkeypatch.setattr("app.login_rate_limit.SessionLocal", session)
    monkeypatch.setattr("app.authorization_freshness.SessionLocal", session)
    monkeypatch.setattr("app.routers.reception.utc_now", lambda: NOW)
    monkeypatch.setattr("app.routers.housekeeping.utc_now", lambda: NOW)
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("ALLOW_DEMO_SEED", "false")

    def db_override():
        with session() as db:
            yield db

    with session() as db:
        db.add_all([models.Department(id=1, name="Front Desk"), models.Department(id=2, name="Kitchen")])
        db.flush()
        for user_id, name, department, temporary in [
            (1, "Alex Reception", 1, False), (2, "Sam Reception", 1, False),
            (3, "Morgan Kitchen", 2, False), (4, "New Reception", 1, True),
        ]:
            db.add(models.User(id=user_id, name=name, department_id=department,
                               email=f"fiction-{user_id}", role="staff", is_active=True,
                               password_hash=hash_password(PASSWORD), must_change_password=temporary))
        db.flush()
        db.add(models.DeliveryReceiverGrant(user_id=1, enabled=True, updated_by_id=1))
        db.add_all([
            models.Task(title="Alex Manila task", department_id=1, assigned_to_id=1, due_date=NOW),
            models.Task(title="Alex previous Manila day", department_id=1, assigned_to_id=1, due_date=NOW - timedelta(hours=2)),
            models.Task(title="Out of scope", department_id=2, assigned_to_id=1, due_date=NOW),
            models.Task(title="Sam Manila task", department_id=1, assigned_to_id=2, due_date=NOW),
            models.ShiftNote(title="Reception handover", note="Full note omitted", department_id=1, created_at=NOW),
            models.ShiftNote(title="Kitchen handover", department_id=2, created_at=NOW + timedelta(minutes=1)),
        ])
        db.commit()

    app.dependency_overrides[get_db] = db_override
    try:
        yield TestClient(app, base_url=BASE_URL), session
    finally:
        app.dependency_overrides.pop(get_db)
        engine.dispose()


def sign_in(client, user_id):
    result = client.post("/api/auth/login", json={"email": f"fiction-{user_id}", "password": PASSWORD},
                         headers={"Origin": ORIGIN})
    assert result.status_code == 200, result.text
    return result


def test_session_identity_work_scope_and_next_employee(workspace):
    client, _ = workspace
    assert client.get("/api/reception").status_code == 401
    sign_in(client, 1)
    response = client.get("/api/reception?employee_id=2")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    first = response.json()
    assert first["employee"] == {"id": 1, "name": "Alex Reception", "role": "staff"}
    assert [task["title"] for task in first["tasks"]] == ["Alex Manila task"]
    assert first["handover"]["title"] == "Reception handover"
    assert "Full note omitted" not in response.text
    assert first["can_receive"] is True
    assert client.post("/api/auth/logout", headers={"Origin": ORIGIN}).status_code == 200
    assert client.get("/api/reception").status_code == 401
    sign_in(client, 2)
    second = client.get("/api/reception").json()
    assert second["employee"]["name"] == "Sam Reception"
    assert [task["title"] for task in second["tasks"]] == ["Sam Manila task"]
    assert second["can_receive"] is False


def test_permission_and_temporary_password(workspace):
    client, _ = workspace
    sign_in(client, 3)
    assert client.get("/api/reception").status_code == 403
    sign_in(client, 4)
    blocked = client.get("/api/reception")
    assert blocked.status_code == 428
    assert blocked.json()["code"] == "password_change_required"


def test_reports_and_housekeeping_have_distinct_meanings(workspace):
    client, session = workspace
    sign_in(client, 1)
    assert client.get("/api/reception").json()["bookings"] == {
        "last_update_at": None, "stale": False, "arrivals": None, "checkouts": None,
    }
    checklist = json.dumps({key: False for key, _ in ITEMS})
    with session() as db:
        db.add_all([models.RoomArea(id=i, name=f"Fictional Room {i}") for i in range(1, 4)])
        db.flush()
        db.add_all([
            AccountingRoomBooking(booking_id="1", origin="beds24", revision=1, status="confirmed",
                                  room_ids_json="[1,2]", check_in="2026-11-02", check_out="2026-11-03", reported_at=NOW),
            AccountingRoomBooking(booking_id="2", origin="beds24", revision=1, status="confirmed",
                                  room_ids_json="[3]", check_in="2026-11-03", check_out="2026-11-04", reported_at=NOW),
            models.RoomTurnover(room_area_id=1, service_date="2026-11-03", status="Needs cleaning",
                                source="accounting", items_json=checklist),
            models.RoomTurnover(room_area_id=2, service_date="2026-11-03", status="Cleared", vacated_confirmed=True,
                                vacated_at=NOW, inspected_at=NOW, items_json=checklist),
            models.RoomTurnover(room_area_id=3, service_date="2026-11-03", status="For inspection", items_json=checklist),
        ])
        db.commit()
    response = client.get("/api/reception")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["bookings"]["checkouts"] == 1
    assert result["bookings"]["arrivals"] == 1
    assert result["housekeeping"] == {"needs_cleaning": 1, "cleaning": 0, "for_inspection": 1, "cleared": 1}
    with session() as db:
        first = db.query(AccountingRoomBooking).filter_by(booking_id="1").one()
        first.check_out = "2026-11-05"
        first.room_ids_json = "[3]"
        first.revision = 2
        second = db.query(AccountingRoomBooking).filter_by(booking_id="2").one()
        second.status = "cancelled"
        db.commit()
    changed = client.get("/api/reception").json()
    assert changed["bookings"]["arrivals"] is None and changed["bookings"]["checkouts"] is None
    with session() as db:
        db.query(AccountingRoomBooking).update({"reported_at": NOW - timedelta(days=2)})
        db.commit()
    stale = client.get("/api/reception").json()
    assert stale["bookings"]["stale"] and stale["bookings"]["last_update_at"]
    assert stale["housekeeping"] == changed["housekeeping"]


def test_recent_reports_include_accounting_local_bookings(workspace):
    client, session = workspace
    sign_in(client, 1)
    with session() as db:
        db.add_all([
            AccountingRoomBooking(booking_id="local", origin="accounting", revision=1, status="confirmed",
                                  room_ids_json="[]", check_in="2026-11-03", check_out="2026-11-04", reported_at=NOW),
            AccountingRoomBooking(booking_id="mirror", origin="beds24", revision=1, status="confirmed",
                                  room_ids_json="[]", check_in="2026-11-02", check_out="2026-11-03", reported_at=NOW),
            AccountingRoomBooking(booking_id="stale", origin="accounting", revision=1, status="confirmed",
                                  room_ids_json="[]", check_in="2026-11-03", check_out="2026-11-04", reported_at=NOW - timedelta(days=2)),
        ])
        db.commit()
    result = client.get("/api/reception").json()["bookings"]
    assert result["arrivals"] == 1
    assert result["checkouts"] == 1
    assert not result["stale"]
    with session() as db:
        db.query(AccountingRoomBooking).filter_by(booking_id="local").one().status = "cancelled"
        db.commit()
    result = client.get("/api/reception").json()["bookings"]
    assert result["arrivals"] is None
    assert result["checkouts"] == 1


def test_cash_requires_reception_and_explicit_user_scope(workspace, monkeypatch):
    from app.services import reception_accounting as service
    client, session = workspace
    with session() as db:
        db.add(ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll", external_user_id="101", status="active"))
        db.commit()
    key = "a9b8c7d6e5f4g3h2j1k0m9n8p7q6r5s4"
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_USER_IDS", "1,3")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_URL", "https://accounting.example.test/api/integrations/reception/daily-cash")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_KEY", key)
    monkeypatch.setenv("RECEPTION_ACCOUNTING_TRUSTED_HOSTS", "accounting.example.test")
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    calls = []
    data = {"business_date": NOW.astimezone(service.PROPERTY_TIMEZONE).date().isoformat(),
            "currency": "PHP", "opening_ledger": "100.0000", "counted_cash": "120.0000",
            "variance": "-2.0000", "retrieved_at": NOW.isoformat(), "source_updated_at": NOW.isoformat(), "bank_detail": "private"}
    monkeypatch.setattr(service, "_fetch", lambda url, credential: calls.append(url) or data)
    sign_in(client, 3)
    assert client.get("/api/reception").status_code == 403
    assert calls == []
    sign_in(client, 2)
    assert client.get("/api/reception?employee_id=1").json()["accounting_cash"] is None
    assert calls == []
    sign_in(client, 1)
    response = client.get("/api/reception?employee_id=2")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["accounting_cash"]["counted_cash"] == "120.0000"
    assert "bank_detail" not in response.text and key not in response.text
    assert len(calls) == 1


def test_future_booking_report_is_held(workspace):
    client, session = workspace
    sign_in(client, 1)
    with session() as db:
        db.add(AccountingRoomBooking(booking_id="future", origin="beds24", revision=1, status="confirmed", room_ids_json="[]", check_in="2026-11-03", check_out="2026-11-04", reported_at=NOW + timedelta(minutes=1)))
        db.add(AccountingRoomBooking(booking_id="valid", origin="accounting", revision=1, status="confirmed", room_ids_json="[]", check_in="2026-11-03", check_out="2026-11-04", reported_at=NOW))
        db.commit()
    result = client.get("/api/reception").json()["bookings"]
    assert result["stale"]
    assert result["last_update_at"] is None
    assert result["arrivals"] is None
    assert result["checkouts"] is None
    with session() as db:
        db.query(AccountingRoomBooking).filter_by(booking_id="future").one().reported_at = NOW
        db.commit()
    result = client.get("/api/reception").json()["bookings"]
    assert not result["stale"]
    assert result["arrivals"] == 2


def test_work_sessions_named_idempotent_and_isolated(workspace, monkeypatch):
    from app.routers.reception import work_sessions
    from app.integration_models import ExternalUserIdentity
    client, session = workspace
    headers = {"Origin": ORIGIN}
    monkeypatch.setattr(work_sessions, "utc_now", lambda: NOW)
    start = {
        "expected_employee_id": 1, "request_id": "9af8469e-9bdb-4874-8989-b9b75565fe4a",
        "previous_session_id": None, "handover_reviewed": True, "priorities_reviewed": True,
    }
    sign_in(client, 1)
    assert client.get("/api/reception").json()["work_session"] is None
    assert client.post("/api/reception/work-session/start", json=start, headers=headers).status_code == 404
    monkeypatch.setenv("RECEPTION_WORK_SESSIONS_ENABLED", "true")
    with session() as db:
        db.add(ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll",
                                    external_user_id="1001", status="active"))
        db.commit()
    assert client.get("/api/reception").json()["work_session"] == {"active": None, "last_session_id": None}
    assert client.post("/api/reception/work-session/start", json={**start, "expected_employee_id": 2}, headers=headers).status_code == 409
    assert client.post("/api/reception/work-session/start", json={**start, "handover_reviewed": False}, headers=headers).status_code == 422
    result = client.post("/api/reception/work-session/start", json=start, headers=headers)
    assert result.status_code == 200, result.text
    opened = result.json()
    assert opened["staff_id_linked"] and opened["ended_at"] is None
    assert client.post("/api/reception/work-session/start", json=start, headers=headers).json() == opened
    late_request = {**start, "request_id": "142a4c2f-644f-445a-8c1d-02e7be793a62"}
    assert client.post("/api/reception/work-session/start", json=late_request, headers=headers).status_code == 409
    end = {"expected_employee_id": 1, "tasks_reviewed": True, "handover_reviewed": True,
           "handover_note": "Fictional next shift task"}
    path = f"/api/reception/work-session/{opened['id']}/end"
    sign_in(client, 2)
    assert client.get("/api/reception").json()["work_session"]["active"] is None
    assert client.post(path, json={**end,"expected_employee_id": 2}, headers=headers).status_code == 404
    sign_in(client, 3)
    assert client.post("/api/reception/work-session/start", json={**start,"expected_employee_id": 3}, headers=headers).status_code == 403
    sign_in(client, 1)
    assert client.post(path, json={**end,"tasks_reviewed": False}, headers=headers).status_code == 422
    monkeypatch.setattr(work_sessions, "utc_now", lambda: NOW + timedelta(hours=8))
    closed = client.post(path, json=end, headers=headers)
    assert closed.status_code == 200, closed.text
    assert closed.json()["ended_at"] and closed.json()["handover_recorded"]
    assert client.post(path, json=end, headers=headers).json() == closed.json()
    assert client.post("/api/reception/work-session/start", json=start, headers=headers).status_code == 409
    assert client.post("/api/reception/work-session/start", json=late_request, headers=headers).status_code == 409
    with session() as db:
        row = db.query(models.ReceptionWorkSession).one()
        assert row.employee_name == "Alex Reception" and row.staff_source_id == "1001"
        note = db.query(models.ShiftNote).filter_by(note="Fictional next shift task").one()
        assert note.submitted_by_id == 1 and note.department_id == 1 and note.id == row.handover_note_id
    sign_in(client, 2)
    assert client.get("/api/reception").json()["handover"]["title"] == "Reception handover"
    sign_in(client, 1)
    next_start = {**late_request, "previous_session_id": opened["id"]}
    assert client.post("/api/reception/work-session/start", json=next_start, headers=headers).status_code == 200


def test_sqlite_stale_start_is_rejected_after_intervening_open_and_close(workspace, monkeypatch):
    from app.routers.reception import work_sessions
    client, session = workspace
    monkeypatch.setenv("RECEPTION_WORK_SESSIONS_ENABLED", "true")
    monkeypatch.setattr(work_sessions, "utc_now", lambda: NOW + timedelta(hours=2))
    sign_in(client, 1)
    original_latest_id = work_sessions._latest_id

    def simulate_intervening_session(db, user_id):
        previous = original_latest_id(db, user_id)
        with session() as other:
            other.add(models.ReceptionWorkSession(
                user_id=user_id, employee_name="Alex Reception", department_id=1,
                start_request_id="intervening-request", started_at=NOW,
                ended_at=NOW + timedelta(hours=1),
            ))
            other.commit()
        return previous

    monkeypatch.setattr(work_sessions, "_latest_id", simulate_intervening_session)
    result = client.post("/api/reception/work-session/start", headers={"Origin": ORIGIN}, json={
        "expected_employee_id": 1, "request_id": "39ce27be-3ea5-49c9-9c20-2041c8c58e69",
        "previous_session_id": None, "handover_reviewed": True, "priorities_reviewed": True,
    })
    assert result.status_code == 409, result.text
    with session() as db:
        row = db.query(models.ReceptionWorkSession).one()
        assert row.start_request_id == "intervening-request" and row.ended_at is not None


def test_booking_evidence_requires_unique_active_canonical_staff_link(workspace, monkeypatch):
    from app.integration_models import ExternalUserIdentity
    from app.services import reception_booking_source as service

    client, session = workspace
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_USER_IDS", "1,2")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_URL",
                       "https://accounting.example.test/api/integrations/reception/booking-source-evidence")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_HOST", "accounting.example.test")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY", "fictional-unique-evidence-service-key-6672")
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    calls = []
    def fetch(url, key):
        calls.append(url)
        return {"coverage": "partial_mirror_evidence", "complete_manifest_verified": False,
                "source_heartbeat_at": None, "retrieved_at": NOW.isoformat(),
                "latest_linked_successful_mirror_at": None, "latest_mapped_error_attempt_at": None}
    monkeypatch.setattr(service, "_fetch", fetch)
    sign_in(client, 1)
    assert client.get("/api/reception").json()["booking_source_evidence"] is None
    with session() as db:
        db.add(ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll",
                                    external_user_id="00101", status="inactive"))
        db.commit()
    assert client.get("/api/reception").json()["booking_source_evidence"] is None
    with session() as db:
        row = db.query(ExternalUserIdentity).filter_by(user_id=1).one()
        row.status = "active"
        db.commit()
    assert client.get("/api/reception").json()["booking_source_evidence"] is None
    with session() as db:
        row = db.query(ExternalUserIdentity).filter_by(user_id=1).one()
        row.external_user_id = "101"
        db.add(ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll",
                                    external_user_id="102", status="active"))
        db.commit()
    assert client.get("/api/reception").json()["booking_source_evidence"] is None
    assert calls == []
    with session() as db:
        second = db.query(ExternalUserIdentity).filter_by(external_user_id="102").one()
        second.status = "inactive"
        db.commit()
    result = client.get("/api/reception").json()["booking_source_evidence"]
    assert result["coverage"] == "partial_mirror_evidence"
    assert len(calls) == 1 and "staff_source_id" not in result
    sign_in(client, 2)
    assert client.get("/api/reception?employee_id=1").json()["booking_source_evidence"] is None
    assert len(calls) == 1


def test_reception_sources_require_current_named_mapping_and_scope(workspace, monkeypatch):
    from app.integration_models import ExternalUserIdentity
    from app.services import reception_status as status
    from test_reception_status import configure, pos_payload, staff_payload

    client, session = workspace
    configure(monkeypatch, "1,2,3")
    calls = []
    def fetch(url, key, header):
        calls.append(header)
        if header == "X-POS-Reception-Key":
            return pos_payload()
        return staff_payload()
    monkeypatch.setattr(status, "_fetch", fetch)
    sign_in(client, 1)
    first = client.get("/api/reception").json()
    assert first["pos_summary"] is None and first["staffing"] is None and calls == []
    with session() as db:
        db.add(ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll", external_user_id="101", status="active"))
        db.commit()
    result = client.get("/api/reception")
    assert result.status_code == 200
    assert result.json()["pos_summary"]["stations"]["kitchen"]["active_orders"] == 1
    assert result.json()["staffing"]["schedule"]["scheduled_now_count"] == 1
    assert "EMP-TEST" not in result.text and "salary" not in result.text
    assert calls == ["X-POS-Reception-Key", "X-Staff-Reception-Key"]
    with session() as db:
        db.query(ExternalUserIdentity).filter_by(user_id=1).one().status = "inactive"
        db.commit()
    held = client.get("/api/reception").json()
    assert held["staffing"] is None and held["pos_summary"] is None
    sign_in(client, 2)
    held = client.get("/api/reception").json()
    assert held["staffing"] is None and held["pos_summary"] is None
    sign_in(client, 3)
    assert client.get("/api/reception").status_code == 403
    assert calls == ["X-POS-Reception-Key", "X-Staff-Reception-Key"]


def test_drawer_summary_requires_named_reception_and_does_not_forward_private_fields(workspace, monkeypatch):
    from app.services import reception_accounting as service
    client, session = workspace
    key = "a9b8c7d6e5f4g3h2j1k0m9n8p7q6r5s4"
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_USER_IDS", "1,3")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_DRAWER_SUMMARY_URL", "https://accounting.example.test/api/integrations/reception/daily-drawer-summary")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_TRUSTED_HOSTS", "accounting.example.test")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_CASH_KEY", key)
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    calls = []
    data = {"business_date": NOW.astimezone(service.PROPERTY_TIMEZONE).date().isoformat(),
            "currency": "PHP", "opening_ledger": "100.0000", "money_in": "20.0000",
            "money_out": "5.0000", "transfer_in": "0.0000", "transfer_out": "10.0000",
            "expected_cash": "105.0000", "reconciliation_status": "missing",
            "counted_cash": None, "variance": None, "source_updated_at": None,
            "retrieved_at": NOW.isoformat(), "bank_detail": "private"}
    monkeypatch.setattr(service, "_fetch", lambda url, credential: calls.append(url) or data)
    sign_in(client, 3)
    assert client.get("/api/reception").status_code == 403
    sign_in(client, 2)
    assert client.get("/api/reception?employee_id=1").json()["accounting_drawer_summary"] is None
    assert calls == []
    sign_in(client, 1)
    assert client.get("/api/reception").json()["accounting_drawer_summary"] is None
    assert calls == []
    with session() as db:
        db.add(ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll", external_user_id="EMP-NOT-CANONICAL", status="active"))
        db.commit()
    assert client.get("/api/reception").json()["accounting_drawer_summary"] is None
    with session() as db:
        db.query(ExternalUserIdentity).filter_by(user_id=1).one().status = "inactive"
        db.commit()
    assert client.get("/api/reception").json()["accounting_drawer_summary"] is None
    with session() as db:
        db.add_all([ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll", external_user_id="101", status="active"), ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll", external_user_id="102", status="active")])
        db.commit()
    assert client.get("/api/reception").json()["accounting_drawer_summary"] is None
    assert calls == []
    with session() as db:
        db.query(ExternalUserIdentity).filter_by(external_user_id="102").one().status = "inactive"
        db.commit()
    response = client.get("/api/reception?employee_id=2")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    result = response.json()
    assert result["accounting_drawer_summary"]["expected_cash"] == "105.0000"
    assert result["accounting_drawer_summary"]["counted_cash"] is None
    assert result["accounting_cash"] is None
    assert "bank_detail" not in response.text and key not in response.text
    assert len(calls) == 1


def test_schedule_scope_canonical_numeric_link_and_partial_fallback(workspace, monkeypatch):
    from app.integration_models import ExternalUserIdentity
    from app.services import reception_booking_schedule as service
    from app.services import reception_booking_source as evidence_service

    client, session = workspace
    for key, value in {
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_ENABLED": "true",
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_USER_IDS": "1,2",
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_PROPERTY_ID": "123",
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_URL": "https://accounting.example.test/api/integrations/reception/booking-schedule",
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_HOST": "accounting.example.test",
        "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_KEY": "fictional-schedule-unique-service-key-8c03",
        "RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED": "true",
        "RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_USER_IDS": "1,2",
        "RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_URL": "https://accounting.example.test/api/integrations/reception/booking-source-evidence",
        "RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_HOST": "accounting.example.test",
        "RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY": "fictional-evidence-unique-service-key-3d36",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    monkeypatch.setattr(evidence_service, "utc_now", lambda: NOW)
    calls = []
    def schedule_fetch(url, key):
        calls.append("schedule")
        return {"coverage": "validated_paginated_scheduled_booking_groups",
                "business_date": "2026-11-03", "timezone": "Asia/Manila", "property_scope_id": 123,
                "source_read_started_at": NOW.isoformat(), "source_read_finished_at": NOW.isoformat(),
                "scheduled_arrival_booking_groups": 2, "scheduled_checkout_booking_groups": 1,
                "scheduled_overnight_booking_groups": 4, "actual_arrival_booking_groups": None,
                "actual_checkout_booking_groups": None, "actual_in_house_guest_count": None}
    def evidence_fetch(url, key):
        calls.append("partial")
        return {"coverage": "partial_mirror_evidence", "complete_manifest_verified": False,
                "source_heartbeat_at": None, "retrieved_at": NOW.isoformat(),
                "latest_linked_successful_mirror_at": None, "latest_mapped_error_attempt_at": None}
    monkeypatch.setattr(service, "_fetch", schedule_fetch)
    monkeypatch.setattr(evidence_service, "_fetch", evidence_fetch)
    sign_in(client, 1)
    assert client.get("/api/reception").json()["booking_schedule"] is None
    with session() as db:
        db.add(ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll",
                                    external_user_id="00101", status="active"))
        db.commit()
    blocked = client.get("/api/reception").json()
    assert blocked["booking_schedule"] is None and blocked["booking_source_evidence"] is None and calls == []
    with session() as db:
        db.query(ExternalUserIdentity).filter_by(user_id=1).one().external_user_id = "101"
        db.commit()
    valid = client.get("/api/reception").json()
    assert valid["booking_schedule"]["scheduled_arrival_booking_groups"] == 2
    assert "property_scope_id" not in valid["booking_schedule"]
    assert valid["booking_source_evidence"] is None and calls == ["schedule"]
    monkeypatch.setattr(service, "_fetch", lambda *_: {"coverage": "partial"})
    fallback = client.get("/api/reception").json()
    assert fallback["booking_schedule"] is None
    assert fallback["booking_source_evidence"]["coverage"] == "partial_mirror_evidence" and calls == ["schedule", "partial"]
    sign_in(client, 2)
    blocked = client.get("/api/reception?employee_id=1").json()
    assert blocked["booking_schedule"] is None and blocked["booking_source_evidence"] is None
    assert calls == ["schedule", "partial"]


def test_property_scope_never_displays_unscoped_mirror_counts(monkeypatch):
    from unittest.mock import Mock
    from app.routers.reception import booking_updates
    from datetime import datetime, timezone
    db = Mock()
    for flag in ("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED", "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_ENABLED"):
        monkeypatch.setenv(flag, "true")
        result = booking_updates(db, datetime.now(timezone.utc))
        assert result == {"last_update_at": None, "stale": False, "arrivals": None, "checkouts": None, "property_scope_only": True}
        db.query.assert_not_called()
        monkeypatch.delenv(flag)


def test_booking_mirror_list_route_named_identity_only(workspace, monkeypatch):
    from app.services import reception_booking_mirror_list as service
    client, session = workspace
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_USER_IDS", "1")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY", "fictional-unique-evidence-service-key-6672")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_URL", "http://127.0.0.1:8000/api/integrations/reception/booking-mirror-list")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_PROPERTY_ID", "253718")
    monkeypatch.setattr(service, "utc_now", lambda: NOW)
    calls = []
    folio_balance = "750.00"
    booking_id = "987654321"
    def fetch(url, key):
        calls.append(url)
        return {"coverage":"partial_booking_mirror","complete_manifest_verified":False,"property_id":"253718",
                "business_date":"2026-11-03","retrieved_at":NOW.isoformat(),
                "rows":[{"guest_name":"Fictional Guest","room_name":"Suite","unit_name":"Room 5",
                         "arrival":"2026-11-03","departure":"2026-11-04","schedule":"arrival",
                         "guest_count":2,"mirrored_balance_php":None,"mirrored_at":NOW.isoformat(),
                         "accounting_booking_ref":"BOOK-123","accounting_status":"checked_in",
                         "accounting_folio_balance_php":folio_balance, "beds24_booking_id":booking_id,
                         "booking_url":"https://example.invalid/private", "private_note":"must not forward"}]}
    monkeypatch.setattr(service,"_fetch",fetch)
    sign_in(client,1)
    assert client.get("/api/reception").json()["booking_mirror_list"] is None
    with session() as db:
        db.add(ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll", external_user_id="101", status="active"))
        db.commit()
    row = client.get("/api/reception").json()["booking_mirror_list"]["rows"][0]
    assert row["guest_name"] == "Fictional Guest"
    assert "accounting_folio_balance_php" not in row
    assert "beds24_booking_id" not in row
    assert "booking_url" not in row
    assert "private_note" not in row
    sign_in(client,2)
    assert client.get("/api/reception?employee_id=1").json()["booking_mirror_list"] is None
    sign_in(client,3)
    assert client.get("/api/reception").status_code == 403
    assert len(calls) == 1
    # Owner access is a separate exact ID and role gate, not generic manager access.
    with session() as db:
        db.query(models.User).filter_by(id=2).one().role = "owner"
        db.commit()
    sign_in(client,2)
    assert client.get("/api/reception").json()["booking_mirror_list"] is None
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_OWNER_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_OWNER_USER_ID", "2")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_FOLIO_DETAILS_ENABLED", "true")
    row = client.get("/api/reception").json()["booking_mirror_list"]["rows"][0]
    assert row["unit_name"] == "Room 5"
    assert row["accounting_booking_ref"] == "BOOK-123"
    assert row["accounting_status"] == "checked_in"
    assert row["accounting_folio_balance_php"] == "750.00"
    assert row["beds24_booking_id"] == "987654321"
    assert "booking_url" not in row
    assert "private_note" not in row
    with session() as db:
        db.query(models.User).filter_by(id=2).one().role = "manager"
        db.commit()
    assert client.get("/api/reception").status_code == 401
    client.cookies.clear()
    sign_in(client,2)
    assert client.get("/api/reception").json()["booking_mirror_list"] is None
    assert len(calls) == 2
    sign_in(client, 1)
    booking_id = "987654321&logincode=bad"
    row = client.get("/api/reception").json()["booking_mirror_list"]["rows"][0]
    assert row["accounting_folio_balance_php"] == "750.00"
    assert "beds24_booking_id" not in row
    booking_id = "987654321"
    folio_balance = "USD 750.00"
    row = client.get("/api/reception").json()["booking_mirror_list"]["rows"][0]
    assert row["guest_name"] == "Fictional Guest"
    assert "accounting_folio_balance_php" not in row
    assert "accounting_booking_ref" not in row
    assert "beds24_booking_id" not in row


def test_handover_exact_note_actor_version_and_replay(workspace):
    client, session = workspace
    headers = {"Origin": ORIGIN}
    with session() as db:
        for user_id in (1, 2):
            db.get(models.User, user_id).role = "lead"
        note_id = db.query(models.ShiftNote.id).filter_by(title="Reception handover").scalar()
        db.commit()

    sign_in(client, 1)
    assert client.get("/api/reception").json()["handover"]["id"] == note_id
    detail = client.get(f"/api/shift-notes/{note_id}").json()
    assert "acknowledge" in detail["allowed_actions"]
    first = {"note": "Fictional review", "expected_actor_id": 1, "expected_updated_at": detail["updated_at"]}
    path = f"/api/workflow/shift-notes/{note_id}/acknowledge"
    assert client.post(path, json={"expected_actor_id": 1}, headers=headers).status_code == 422
    result = client.post(path, json=first, headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "Seen" and result.json()["seen_by_id"] == 1
    assert client.post(path, json=first, headers=headers).status_code == 409

    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    sign_in(client, 2)
    next_path = f"/api/workflow/shift-notes/{note_id}/follow-up-seen"
    fresh = client.get(f"/api/shift-notes/{note_id}").json()
    assert "follow-up-seen" in fresh["allowed_actions"]
    assert client.post(next_path, json={**first, "expected_updated_at": fresh["updated_at"]}, headers=headers).status_code == 409
    assert client.post(next_path, json={**first, "expected_actor_id": 2}, headers=headers).status_code == 409
    with session() as db:
        row = db.get(models.ShiftNote, note_id)
        assert row.status == "Seen" and row.seen_by_id == 1
        assert db.query(models.ActivityLog).filter_by(entity_type="shift-notes", entity_id=note_id, action="acknowledge").count() == 1

    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    sign_in(client, 3)
    assert client.get(f"/api/shift-notes/{note_id}").status_code == 403
    assert client.post(next_path, json={**first, "expected_actor_id": 3, "expected_updated_at": fresh["updated_at"]}, headers=headers).status_code == 403


def test_seen_handover_remains_for_next_manila_day_until_resolved(workspace, monkeypatch):
    from app.auto_archive import run_auto_archive

    client, session = workspace
    headers = {"Origin": ORIGIN}
    with session() as db:
        for user_id in (1, 2):
            db.get(models.User, user_id).role = "lead"
        note_id = db.query(models.ShiftNote.id).filter_by(title="Reception handover").scalar()
        db.commit()

    sign_in(client, 1)
    detail = client.get(f"/api/shift-notes/{note_id}").json()
    ack = client.post(f"/api/workflow/shift-notes/{note_id}/acknowledge",
        json={"expected_actor_id": 1, "expected_updated_at": detail["updated_at"]},
        headers=headers)
    assert ack.status_code == 200 and ack.json()["status"] == "Seen"
    next_day = NOW + timedelta(days=1)
    monkeypatch.setattr("app.auto_archive.utc_now", lambda: next_day)
    monkeypatch.setattr("app.routers.reception.utc_now", lambda: next_day)
    with session() as db:
        row = db.get(models.ShiftNote, note_id)
        # Set fixture timestamps relative to the frozen Manila business date.
        row.updated_at = NOW
        row.seen_at = NOW
        db.commit()
        assert run_auto_archive(db)["shift"] == 0
        assert run_auto_archive(db)["shift"] == 0
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    sign_in(client, 2)
    assert client.get("/api/reception").json()["handover"]["id"] == note_id
    next_detail = client.get(f"/api/shift-notes/{note_id}").json()
    assert next_detail["status"] == "Seen" and next_detail["seen_by_id"] == 1
    assert "resolve-seen" in next_detail["allowed_actions"]
    close = client.post(f"/api/workflow/shift-notes/{note_id}/resolve-seen",
        json={"expected_actor_id": 2, "expected_updated_at": next_detail["updated_at"]},
        headers=headers)
    assert close.status_code == 200 and close.json()["status"] == "Done"
    assert client.get("/api/reception").json()["handover"] is None
    with session() as db:
        assert db.query(models.ActivityLog).filter_by(entity_type="shift-notes",
            entity_id=note_id, action="acknowledge").count() == 1
        assert db.query(models.ActivityLog).filter_by(entity_type="shift-notes",
            entity_id=note_id, action="resolve-seen").count() == 1
