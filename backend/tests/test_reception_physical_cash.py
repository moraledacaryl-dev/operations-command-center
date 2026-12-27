"""Fictional named custody; no payments, ledger close, or payroll writes."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import models
from app.auth import hash_password
from app.integration_models import ExternalUserIdentity
from app.main import app
from app.services import reception_physical_cash as cash, reception_work_sessions as work
from test_reception import BASE_URL, NOW, ORIGIN, PASSWORD, sign_in, workspace

HEADERS = {"Origin": ORIGIN}


@pytest.fixture
def case(workspace, monkeypatch):
    client, sessions = workspace
    moment = [NOW]
    monkeypatch.setattr(work, "utc_now", lambda: moment[0])
    monkeypatch.setattr(cash, "utc_now", lambda: moment[0])
    monkeypatch.setenv("RECEPTION_WORK_SESSIONS_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_PHYSICAL_CASH_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_PHYSICAL_CASH_CAPTURE_AUTHORITY", "operations_only")
    monkeypatch.setenv("RECEPTION_PHYSICAL_CASH_DRAWER_CODE", "FICTIONAL-DRAWER")
    monkeypatch.setenv("RECEPTION_PHYSICAL_CASH_DRAWER_LABEL", "Fictional drawer")
    monkeypatch.setenv("RECEPTION_PHYSICAL_CASH_USER_IDS", "1,2,3")
    with sessions() as db:
        db.add_all([
            models.User(id=5, name="Fictional Owner", email="fiction-5", role="owner", is_active=True,
                        password_hash=hash_password(PASSWORD)),
            models.User(id=6, name="Fictional Manager", email="fiction-6", role="manager", is_active=True,
                        password_hash=hash_password(PASSWORD)),
            ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll",
                                 external_user_id="1001", status="active"),
            ExternalUserIdentity(user_id=2, source_app="hidden_oasis_staff_payroll",
                                 external_user_id="1002", status="active"),
        ])
        db.commit()
    return client, sessions, moment


def start(client, user_id, last=None):
    sign_in(client, user_id)
    response = client.post("/api/reception/work-session/start", json={
        "expected_employee_id": user_id, "request_id": str(uuid4()), "previous_session_id": last,
        "handover_reviewed": True, "priorities_reviewed": True,
    }, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def payload(user_id, kind="opening", amount="0.00"):
    return {"expected_employee_id": user_id, "kind": kind, "amount_php": amount, "request_id": str(uuid4())}


def observe(client, session_id, data):
    return client.post(f"/api/reception/work-session/{session_id}/cash-observations", json=data, headers=HEADERS)


def end(client, user_id, session_id):
    return client.post(f"/api/reception/work-session/{session_id}/end", json={
        "expected_employee_id": user_id, "tasks_reviewed": True, "handover_reviewed": True,
        # Shared Reception fixture has due work; satisfy handover so this
        # test isolates immutable cash custody and closing-count behavior.
        "handover_note": "Fictional unresolved task handover",
    }, headers=HEADERS)


def snapshot(client):
    response = client.get("/api/reception")
    assert response.status_code == 200, response.text
    return response.json()["physical_cash"]


def test_immutable_counts_and_owner_only_history(case, monkeypatch):
    client, sessions, moment = case
    one = start(client, 1)
    opening = payload(1)
    monkeypatch.setenv("RECEPTION_PHYSICAL_CASH_CAPTURE_AUTHORITY", "")
    assert snapshot(client) is None
    assert observe(client, one, opening).status_code == 404
    monkeypatch.setenv("RECEPTION_PHYSICAL_CASH_CAPTURE_AUTHORITY", "operations_only")
    assert snapshot(client)["available"] is True
    assert observe(client, one, payload(1, "closing")).status_code == 409
    for invalid in (-1, "-1", "NaN", "1e4", "1.001", "10000000000", "", 0, True):
        assert observe(client, one, {**opening, "amount_php": invalid}).status_code == 422
    response = observe(client, one, opening)
    assert response.status_code == 200, response.text
    recorded = response.json()
    assert recorded["status"] == "recorded_not_reconciled"
    assert recorded["property_day"] == "2026-11-03"
    assert "amount_php" not in recorded
    assert observe(client, one, {**opening, "amount_php": "0"}).json() == recorded
    assert observe(client, one, {**opening, "amount_php": "0.01"}).status_code == 409
    assert observe(client, one, payload(1)).status_code == 409
    assert snapshot(client)["opening"] == recorded
    assert end(client, 1, one).status_code == 409
    assert client.get("/api/reception/cash-observations/review").status_code == 403
    # Real Manila calendar dates per observation, not a daily closing ledger.
    moment[0] = NOW + timedelta(hours=24)
    closing = payload(1, "closing", "120.01")
    response = observe(client, one, closing)
    assert response.status_code == 200, response.text
    assert response.json()["property_day"] == "2026-11-04"
    assert end(client, 1, one).status_code == 200
    assert observe(client, one, closing).json() == response.json()
    assert observe(client, one, {**closing, "amount_php": "121.01"}).status_code == 409
    assert snapshot(client) is None
    sign_in(client, 6)
    assert client.get("/api/reception/cash-observations/review").status_code == 403
    sign_in(client, 5)
    monkeypatch.setenv("RECEPTION_PHYSICAL_CASH_ENABLED", "false")
    review = client.get("/api/reception/cash-observations/review")
    assert review.status_code == 200, review.text
    assert review.headers["cache-control"] == "private, no-store"
    rows = {r["kind"]: r for r in review.json()["items"]}
    assert rows["opening"]["amount_php"] == "0.00" and rows["closing"]["amount_php"] == "120.01"
    for row in rows.values():
        assert row["session_id"] == one and row["operations_user_id"] == 1
        assert row["staff_source_id"] == "1001" and row["employee_name"] == "Alex Reception"
        assert row["currency"] == "PHP" and row["status"] == "recorded_not_reconciled"
        assert row["custody_released_at"]
    with sessions() as db:
        assert db.query(models.ReceptionCashCustody).count() == 1
        assert db.query(models.ReceptionCashObservation).count() == 2


def test_exclusive_drawer_until_work_session_ends(case):
    client, _, moment = case
    one = start(client, 1)
    two = start(client, 2)
    assert observe(client, one, payload(2)).status_code == 404
    sign_in(client, 1)
    assert observe(client, one, payload(1, amount="50.50")).status_code == 200
    sign_in(client, 2)
    assert snapshot(client)["available"] is False
    assert observe(client, two, payload(2)).status_code == 409
    sign_in(client, 1)
    moment[0] += timedelta(hours=8)
    assert observe(client, one, payload(1, "closing", "75")).status_code == 200
    sign_in(client, 2)
    assert observe(client, two, payload(2)).status_code == 409
    sign_in(client, 1)
    assert end(client, 1, one).status_code == 200
    sign_in(client, 2)
    assert snapshot(client)["available"] is True
    assert observe(client, two, payload(2)).status_code == 200


def test_scope_and_canonical_identity_fail_closed(case, monkeypatch):
    client, sessions, _ = case
    one = start(client, 1)
    monkeypatch.setenv("RECEPTION_PHYSICAL_CASH_USER_IDS", "2")
    assert snapshot(client) is None
    assert observe(client, one, payload(1)).status_code == 403
    monkeypatch.setenv("RECEPTION_PHYSICAL_CASH_USER_IDS", "1,2,3")
    with sessions() as db:
        db.query(ExternalUserIdentity).filter_by(user_id=1).update({"status": "inactive"})
        db.commit()
    assert snapshot(client) is None
    assert observe(client, one, payload(1)).status_code == 409
    sign_in(client, 3)
    assert observe(client, one, payload(3)).status_code == 403


def test_simultaneous_opening_one_drawer_one_custodian(case):
    client, sessions, _ = case
    one = start(client, 1)
    cookie_one = client.cookies.get("operations_session")
    two = start(client, 2)
    cookie_two = client.cookies.get("operations_session")
    barrier = Barrier(2)

    def claim(item):
        user_id, session_id, cookie = item
        requester = TestClient(app, base_url=BASE_URL)
        barrier.wait(timeout=5)
        return requester.post(f"/api/reception/work-session/{session_id}/cash-observations",
                              json=payload(user_id), headers={**HEADERS, "Cookie": f"operations_session={cookie}"}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, [(1, one, cookie_one), (2, two, cookie_two)]))
    assert sorted(results) == [200, 409]
    with sessions() as db:
        assert db.query(models.ReceptionCashCustody).count() == 1
        assert db.query(models.ReceptionCashObservation).count() == 1
