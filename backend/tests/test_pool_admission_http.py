from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app import models
from app.auth import hash_password
from app.pool_admission_models import PoolAdmissionEvent, PoolAdmissionWindow
from test_reception import ORIGIN, PASSWORD, sign_in, workspace  # noqa: F401

PATH = "/api/pool-admissions"
START = datetime(2026, 11, 3, 0, tzinfo=timezone.utc)
OPEN = datetime(2026, 11, 3, 1, tzinfo=timezone.utc)
CLOSE = datetime(2026, 11, 3, 12, tzinfo=timezone.utc)
KEY = "2026-11-03:day"


@pytest.fixture
def pilot(workspace, monkeypatch):
    client, session = workspace
    with session() as db:
        db.add(models.Department(id=3, name="Security"))
        db.flush()
        for user_id, name, dept, role in ((5, "Fictional guard", 3, "staff"),
                                           (6, "Fictional owner", None, "owner"),
                                           (7, "Other guard", 3, "staff")):
            db.add(models.User(id=user_id, name=name, department_id=dept, role=role,
                               email=f"fiction-{user_id}", password_hash=hash_password(PASSWORD),
                               is_active=True, must_change_password=False))
        db.commit()
    monkeypatch.setenv("POOL_ADMISSIONS_ENABLED", "true")
    monkeypatch.setenv("POOL_ADMISSION_WINDOWS_JSON", '[["day","08:00","20:00",60]]')
    monkeypatch.setenv("POOL_ADMISSION_RECEPTION_STAFF_LINKS_JSON", '{"1":"101","2":"102"}')
    monkeypatch.setenv("POOL_ADMISSION_SECURITY_STAFF_LINKS_JSON", '{"5":"105","7":"107"}')
    monkeypatch.setenv("POOL_ADMISSION_OWNER_USER_IDS_JSON", '["6"]')
    monkeypatch.setenv("RECEPTION_STAFF_EMPLOYEE_LINKS_JSON", '{"1":"101","2":"102"}')
    monkeypatch.setenv("RECEPTION_WORK_SESSIONS_ENABLED", "false")
    now = [OPEN]
    monkeypatch.setattr("app.routers.pool_admissions.utc_now", lambda: now[0])
    return client, session, now


def login(client, account):
    client.post("/api/auth/logout", headers={"Origin": ORIGIN})
    sign_in(client, account)


def current(client, account):
    return client.get(PATH, params={"expected_account_id": account})


def payload(account, revision, action="change", category="chargeable_adult", delta=1, reason=""):
    return {"request_id": str(uuid4()), "expected_account_id": account,
            "expected_revision": revision, "action": action, "category": category,
            "delta": delta, "reason": reason}


def write(client, data, key=KEY):
    return client.post(f"{PATH}/windows/{key}/events", json=data, headers={"Origin": ORIGIN})


def owner(client):
    return client.get(PATH + "/review", params={"business_date": "2026-11-03", "expected_account_id": 6})


def test_default_off_and_named_roles(pilot, monkeypatch):
    client, _, _ = pilot
    assert current(client, 1).status_code == 401
    login(client, 3)
    assert current(client, 3).status_code == 403
    login(client, 1)
    assert current(client, 1).status_code == 200
    assert current(client, 5).status_code == 409
    monkeypatch.setenv("POOL_ADMISSIONS_ENABLED", "false")
    assert current(client, 1).status_code == 404
    assert write(client, payload(1, 0)).status_code == 404


def test_staff_counts_are_blind_and_owner_only_comparison(pilot):
    client, session, now = pilot
    login(client, 5)
    r = write(client, payload(5, 0, delta=5))
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["chargeable_adult"] == 5
    assert "payment" not in r.text and "reception" not in r.text
    assert client.get(PATH + "/review", params={"business_date": "2026-11-03", "expected_account_id": 5}).status_code == 403
    login(client, 1)
    assert current(client, 1).json()["windows"][0]["counts"]["chargeable_adult"] == 0
    r = write(client, payload(1, 0, delta=3))
    assert r.status_code == 200 and r.json()["counts"]["chargeable_adult"] == 3
    now[0] = CLOSE
    assert write(client, payload(1, 1, "submit", None, 0)).status_code == 200
    login(client, 5)
    assert write(client, payload(5, 1, "submit", None, 0)).status_code == 200
    assert write(client, payload(5, 2)).status_code == 409
    login(client, 6)
    result = owner(client)
    assert result.status_code == 200, result.text
    shown = result.json()["windows"][0]
    assert shown["both_submitted"] and shown["independent"]
    assert shown["count_difference"]["chargeable_adult"] == 2
    assert shown["payment_evidence"] is None and shown["security_minus_paid"] is None
    assert shown["status"] == "review_required"
    assert write(client, payload(6, 0)).status_code == 403
    corrected = client.post(f"{PATH}/review/{KEY}/security/corrections", headers={"Origin": ORIGIN},
                            json={"expected_account_id": 6, "expected_revision": 2, "request_id": str(uuid4()),
                                  "category": "chargeable_adult", "delta": -1, "reason": "Verified duplicate entry"})
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["security_original"]["chargeable_adult"] == 5
    assert corrected.json()["security_corrected"]["chargeable_adult"] == 4
    login(client, 5)
    staff = current(client, 5).json()["windows"][0]
    assert staff["revision"] == 2 and staff["counts"]["chargeable_adult"] == 5
    with session() as db:
        assert db.query(PoolAdmissionWindow).count() == 1
        assert db.query(PoolAdmissionEvent).count() == 5


def test_duplicate_retry_stale_revision_and_shared_account_switch(pilot):
    client, session, now = pilot
    login(client, 1)
    data = payload(1, 0)
    assert write(client, data).status_code == 200
    assert write(client, data).status_code == 200
    assert write(client, {**data, "delta": 2}).status_code == 409
    assert write(client, payload(1, 0)).status_code == 409
    login(client, 2)
    assert write(client, data).status_code == 409
    reused = {**data, "expected_account_id": 2}
    assert write(client, reused).status_code == 409
    assert write(client, payload(2, 1)).status_code == 200
    now[0] = CLOSE
    assert write(client, payload(2, 2, "submit", None, 0)).status_code == 200
    login(client, 1)
    assert write(client, data).status_code == 200
    with session() as db:
        assert db.query(PoolAdmissionEvent).count() == 3


def test_reassigned_canonical_identity_cannot_certify_both_sides(pilot, monkeypatch):
    client, _, _ = pilot
    login(client, 1)
    assert write(client, payload(1, 0)).status_code == 200
    monkeypatch.setenv("POOL_ADMISSION_RECEPTION_STAFF_LINKS_JSON", '{"2":"102"}')
    monkeypatch.setenv("RECEPTION_STAFF_EMPLOYEE_LINKS_JSON", '{"2":"102"}')
    monkeypatch.setenv("POOL_ADMISSION_SECURITY_STAFF_LINKS_JSON", '{"5":"101","7":"107"}')
    login(client, 5)
    assert write(client, payload(5, 0)).status_code == 409


def test_named_reception_shift_evidence_when_enabled(pilot, monkeypatch):
    client, session, _ = pilot
    monkeypatch.setenv("RECEPTION_WORK_SESSIONS_ENABLED", "true")
    login(client, 1)
    assert write(client, payload(1, 0)).status_code == 409
    with session() as db:
        row = models.ReceptionWorkSession(user_id=1, employee_name="Alex Reception", department_id=1,
                staff_source_id="101", start_request_id=str(uuid4()), started_at=START)
        db.add(row)
        db.commit()
        session_id = row.id
    assert write(client, payload(1, 0)).status_code == 200
    with session() as db:
        assert db.query(PoolAdmissionEvent).one().reception_session_id == session_id
    login(client, 5)
    assert write(client, payload(5, 0)).status_code == 200


def test_wrong_window_stale_history_and_overlapping_schedule_changes(pilot, monkeypatch):
    client, _, now = pilot
    login(client, 5)
    assert write(client, payload(5, 0), key="2026-11-02:day").status_code == 409
    assert write(client, payload(5, 0, "submit", None, 0)).status_code == 409
    assert write(client, payload(5, 0)).status_code == 200
    monkeypatch.setenv("POOL_ADMISSION_WINDOWS_JSON", '[["replacement","08:00","20:00",60]]')
    assert write(client, payload(5, 0), key="2026-11-03:replacement").status_code == 409
    monkeypatch.setenv("POOL_ADMISSION_WINDOWS_JSON", '[["a","08:00","20:00",60],["b","14:00","22:00",60]]')
    assert current(client, 5).status_code == 503
    monkeypatch.setenv("POOL_ADMISSION_WINDOWS_JSON", '[["day","08:00","20:00",60]]')
    now[0] = datetime(2026, 11, 4, 0, tzinfo=timezone.utc)
    assert write(client, payload(5, 1)).status_code == 409


def test_unreviewed_owner_scope_and_bad_role_mapping_hold(pilot, monkeypatch):
    client, _, _ = pilot
    login(client, 6)
    assert owner(client).status_code == 200
    monkeypatch.setenv("POOL_ADMISSION_OWNER_USER_IDS_JSON", "[]")
    assert owner(client).status_code == 503
    monkeypatch.setenv("POOL_ADMISSION_OWNER_USER_IDS_JSON", '["6"]')
    monkeypatch.setenv("POOL_ADMISSION_SECURITY_STAFF_LINKS_JSON", '{"5":"101"}')
    assert owner(client).status_code == 503


@pytest.mark.parametrize("role", ["staff", "lead", "supervisor"])
def test_reviewed_operational_roles_are_blind_counters(pilot, role):
    client, session, now = pilot
    with session() as db:
        db.get(models.User, 5).role = role
        db.get(models.User, 1).role = role
        db.commit()

    # Current authenticated named Security account, not a caller-chosen side.
    login(client, 5)
    shown = current(client, 5)
    assert shown.status_code == 200, shown.text
    assert shown.json()["role"] == "security"
    guard_event = payload(5, 0, delta=3)
    assert write(client, guard_event).status_code == 200
    assert write(client, guard_event).status_code == 200
    assert current(client, 1).status_code == 409

    # A Front Desk person with the same operational title sees only Reception.
    login(client, 1)
    shown = current(client, 1)
    assert shown.status_code == 200, shown.text
    assert shown.json()["role"] == "reception"
    assert shown.json()["windows"][0]["counts"]["chargeable_adult"] == 0
    assert "payment" not in shown.text.lower() and "security" not in shown.text.lower()
    desk_event = payload(1, 0, delta=2)
    assert write(client, desk_event).status_code == 200
    for fake_claim in ({"side": "security"}, {"role": "owner"}, {"actor_staff_id": "105"}):
        assert write(client, {**payload(1, 1), **fake_claim}).status_code == 422
    assert client.get(PATH + "/review", params={
        "business_date": "2026-11-03", "expected_account_id": 1,
    }).status_code == 403
    assert client.post(f"{PATH}/review/{KEY}/security/corrections", headers={"Origin": ORIGIN},
                       json={"expected_account_id": 1, "expected_revision": 1, "request_id": str(uuid4()),
                             "category": "chargeable_adult", "delta": 1, "reason": "Fictional"}).status_code == 403
    now[0] = CLOSE
    assert write(client, payload(1, 1, "submit", None, 0)).status_code == 200
    login(client, 5)
    shown = current(client, 5)
    assert shown.json()["windows"][0]["counts"]["chargeable_adult"] == 3
    assert "payment" not in shown.text.lower() and "reception" not in shown.text.lower()
    assert write(client, payload(5, 1, "submit", None, 0)).status_code == 200
    assert client.get(PATH + "/review", params={
        "business_date": "2026-11-03", "expected_account_id": 5,
    }).status_code == 403
    login(client, 6)
    compared = owner(client).json()["windows"][0]
    assert compared["independent"] and compared["both_submitted"]
    assert compared["count_difference"]["chargeable_adult"] == 1
    with session() as db:
        events = db.query(PoolAdmissionEvent).order_by(PoolAdmissionEvent.id).all()
        assert [(e.actor_user_id, e.actor_staff_id, e.side) for e in events] == [
            (5, "105", "security"), (1, "101", "reception"),
            (1, "101", "reception"), (5, "105", "security"),
        ]


@pytest.mark.parametrize("account", [1, 5])
@pytest.mark.parametrize("role", ["admin", "manager", "owner"])
def test_other_roles_do_not_inherit_pool_scope(pilot, account, role):
    client, session, _ = pilot
    with session() as db:
        db.get(models.User, account).role = role
        db.commit()
    login(client, account)
    assert current(client, account).status_code == 403
    assert write(client, payload(account, 0)).status_code == 403
    assert client.get(PATH + "/review", params={
        "business_date": "2026-11-03", "expected_account_id": account,
    }).status_code == 403


@pytest.mark.parametrize("account", [1, 5])
@pytest.mark.parametrize("role", ["lead", "supervisor"])
def test_operational_titles_require_exact_scope_and_current_department(pilot, account, role, monkeypatch):
    client, session, _ = pilot
    with session() as db:
        db.get(models.User, account).role = role
        db.commit()
    login(client, account)
    assert current(client, account).status_code == 200

    scope = "POOL_ADMISSION_RECEPTION_STAFF_LINKS_JSON" if account == 1 else "POOL_ADMISSION_SECURITY_STAFF_LINKS_JSON"
    original = '{"1":"101","2":"102"}' if account == 1 else '{"5":"105","7":"107"}'
    remaining = '{"2":"102"}' if account == 1 else '{"7":"107"}'
    monkeypatch.setenv(scope, remaining)
    assert current(client, account).status_code == 403
    assert write(client, payload(account, 0)).status_code == 403
    monkeypatch.setenv(scope, original)
    if account == 1:
        # A mismatched independently reviewed Reception canonical ID is denied.
        monkeypatch.setenv("RECEPTION_STAFF_EMPLOYEE_LINKS_JSON", '{"1":"103","2":"102"}')
        assert current(client, account).status_code == 403
        monkeypatch.setenv("RECEPTION_STAFF_EMPLOYEE_LINKS_JSON", '{"1":"101","2":"102"}')
    else:
        # Security cannot use a canonical identity already reviewed for Front Desk,
        # even if a duplicate account is placed in an apparently disjoint scope.
        monkeypatch.setenv("RECEPTION_STAFF_EMPLOYEE_LINKS_JSON", '{"1":"101","2":"102","4":"105"}')
        assert current(client, account).status_code == 403
        monkeypatch.setenv("RECEPTION_STAFF_EMPLOYEE_LINKS_JSON", '{"1":"101","2":"102"}')

    # Current department memberships are canonical; a legacy department_id is
    # not enough when the membership record says Kitchen instead.
    with session() as db:
        db.add(models.UserDepartment(user_id=account, department_id=2, is_primary=True))
        db.commit()
    assert current(client, account).status_code == 403
    assert write(client, payload(account, 0)).status_code == 403
    with session() as db:
        assert db.query(PoolAdmissionEvent).count() == 0
