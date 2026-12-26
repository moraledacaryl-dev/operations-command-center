from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app import models
from app.auth import hash_password
from app.integration_models import ExternalUserIdentity
from app.main import app
from app.owner_notice_models import OwnerNoticeRecipient
from test_reception import BASE_URL, NOW, ORIGIN, PASSWORD, sign_in, workspace

PATH = "/api/owner-notices"
HEADERS = {"Origin": ORIGIN}


@pytest.fixture
def notice_case(workspace, monkeypatch):
    client, session = workspace
    moment = [NOW]
    monkeypatch.setattr("app.routers.owner_notices.utc_now", lambda: moment[0])
    with session() as db:
        db.add(models.User(id=5, name="Fictional Owner", email="fiction-5", role="owner", is_active=True,
                           password_hash=hash_password(PASSWORD)))
        db.add(models.User(id=6, name="Fictional Manager", email="fiction-6", role="manager", is_active=True,
                           password_hash=hash_password(PASSWORD)))
        db.add(ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll", external_user_id="STAFF-0001",
                                    status="active"))
        db.commit()
    return client, session, moment


def publish(client, **overrides):
    payload = {
        "title": "Prepare the welcome area",
        "message": "Review the instructions before arrivals.",
        "target_kind": "all",
        **overrides,
    }
    response = client.post(PATH + "/manage", json=payload, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def contents(client):
    response = client.get(PATH + "/inbox")
    assert response.status_code == 200, response.text
    return response.json()


def managed(client):
    response = client.get(PATH + "/manage")
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_targets_are_enforced_on_reads_and_responses(notice_case):
    client, session, _ = notice_case
    assert client.get(PATH + "/inbox").status_code == 401
    sign_in(client, 5)
    all_staff = publish(client)["id"]
    department = publish(client, target_kind="department", department_id=1)["id"]
    role = publish(client, target_kind="role", role="manager")["id"]
    named = publish(client, target_kind="employees", employee_ids=[2])["id"]
    sign_in(client, 6)
    assert {notice["id"] for notice in contents(client)["items"]} == {all_staff, role}
    assert client.get(PATH + "/manage").status_code == 403
    assert client.get(PATH + "/audiences").status_code == 403
    assert client.post(PATH + "/manage", json={"title": "Manager", "message": "Private", "target_kind": "all"}, headers=HEADERS).status_code == 403
    assert client.post(f"{PATH}/manage/{all_staff}/archive", headers=HEADERS).status_code == 403
    sign_in(client, 2)
    assert {notice["id"] for notice in contents(client)["items"]} == {all_staff, department, named}
    assert client.post(f"{PATH}/{role}/seen", headers=HEADERS).status_code == 404
    sign_in(client, 1)
    assert {notice["id"] for notice in contents(client)["items"]} == {all_staff, department}
    assert client.post(f"{PATH}/{named}/seen", headers=HEADERS).status_code == 404
    with session() as db:
        db.get(models.User, 1).department_id = 2
        db.commit()
    sign_in(client, 1)
    assert {notice["id"] for notice in contents(client)["items"]} == {all_staff}


def test_responses_are_optional_and_checklist_and_links_are_separate(notice_case):
    client, _, moment = notice_case
    sign_in(client, 5)
    notice = publish(client, target_kind="department", department_id=1, checklist=["Check the lobby", "Confirm the sign"],
                     tracked_employee_ids=[1], link_url="https://example.test/instructions",
                     video_url="https://example.test/video", urgent=True)
    notice_id = notice["id"]
    sign_in(client, 1)
    inbox = contents(client)
    assert inbox["unread"] == 1
    assert inbox["items"][0]["video_url"] == "https://example.test/video"
    assert inbox["items"][0]["link_url"] == "https://example.test/instructions"
    assert client.post(f"{PATH}/{notice_id}/complete", json={"checked": [0]}, headers=HEADERS).status_code == 422
    assert client.post(f"{PATH}/{notice_id}/complete", json={"checked": [1, 0]}, headers=HEADERS).status_code == 200
    assert contents(client)["unread"] == 1
    assert contents(client)["items"][0]["completed_at"]
    assert client.post(f"{PATH}/{notice_id}/seen", headers=HEADERS).status_code == 200
    moment[0] += timedelta(minutes=10)
    assert client.post(f"{PATH}/{notice_id}/seen", headers=HEADERS).status_code == 200
    item = contents(client)
    assert item["unread"] == 0
    assert len(item["items"]) == 1
    sign_in(client, 2)
    assert contents(client)["unread"] == 1
    assert "recipients" not in contents(client)["items"][0]
    assert client.post(f"{PATH}/{notice_id}/seen", headers=HEADERS).status_code == 200
    sign_in(client, 5)
    rows = {row["user_id"]: row for row in managed(client)[0]["recipients"]}
    assert rows[1]["seen_name"] == "Alex Reception"
    assert rows[1]["seen_staff_id"] == "STAFF-0001"
    assert datetime.fromisoformat(rows[1]["seen_at"]) == NOW
    assert rows[1]["completed_at"] and rows[1]["tracked"]
    assert rows[2]["seen_name"] == "Sam Reception" and not rows[2]["tracked"]
    assert rows[2]["seen_staff_id"] is None and rows[2]["completed_at"] is None


def test_manila_expiry_and_manual_archive_keep_owner_history(notice_case):
    client, _, moment = notice_case
    sign_in(client, 5)
    short = publish(client)
    long = publish(client, expires_at="2026-11-06T18:30:00+08:00", track_recipients=True)
    assert datetime.fromisoformat(short["expires_at"]).isoformat() == "2026-11-03T16:00:00+00:00"
    sign_in(client, 1)
    moment[0] = datetime.fromisoformat("2026-11-03T16:00:00+00:00")
    assert [notice["id"] for notice in contents(client)["items"]] == [long["id"]]
    assert client.post(f"{PATH}/{short['id']}/seen", headers=HEADERS).status_code == 404
    sign_in(client, 5)
    assert client.post(f"{PATH}/manage/{long['id']}/archive", headers=HEADERS).status_code == 200
    responses = {notice["id"]: notice for notice in managed(client)}
    assert responses[short["id"]]["status"] == "Expired"
    assert responses[long["id"]]["status"] == "Archived"
    assert len(responses[long["id"]]["recipients"]) > 0
    sign_in(client, 1)
    assert contents(client) == {"unread": 0, "items": []}


def test_publish_validates_target_expiry_and_link_scheme(notice_case):
    client, _, _ = notice_case
    sign_in(client, 5)
    base = {"title": "Notice", "message": "Message", "target_kind": "all"}
    for bad in (
        {"link_url": "javascript:alert(1)"}, {"video_url": "https://user:pass@example.test/video"},
        {"expires_at": "2026-11-06T18:30:00"}, {"expires_at": "2026-11-02T18:30:00+08:00"},
        {"due_on": "2026-11-04"}, {"target_kind": "employees", "employee_ids": [999]},
        {"target_kind": "department", "department_id": 2, "tracked_employee_ids": [1]},
    ):
        response = client.post(PATH + "/manage", json={**base, **bad}, headers=HEADERS)
        assert response.status_code == 422, response.text
    assert managed(client) == []


def test_overlapping_acknowledgements_keep_one_audited_response(notice_case):
    client, session, _ = notice_case
    sign_in(client, 5)
    notice_id = publish(client)["id"]
    sign_in(client, 1)
    cookie = client.cookies.get("operations_session")
    start = Barrier(2)

    def send():
        requester = TestClient(app, base_url=BASE_URL)
        start.wait(timeout=5)
        return requester.post(f"{PATH}/{notice_id}/seen", headers={**HEADERS, "Cookie": f"operations_session={cookie}"}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: send(), range(2)))
    assert results == [200, 200]
    with session() as db:
        rows = db.query(OwnerNoticeRecipient).filter_by(notice_id=notice_id).all()
        seen = [row for row in rows if row.seen_at is not None]
        assert [(row.user_id, row.seen_name, row.seen_staff_id) for row in seen] == [(1, "Alex Reception", "STAFF-0001")]
