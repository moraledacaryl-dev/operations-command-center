import json

import pytest

from app import models
from test_reception import ORIGIN, sign_in, workspace  # noqa: F401

PATH = "/api/auth/app-switcher"


@pytest.fixture
def pilot(monkeypatch):
    monkeypatch.setenv("OPERATIONS_APP_SWITCHER_ENABLED", "true")
    monkeypatch.setenv("APP_SWITCHER_STAFF_LINKS_JSON", '{"1":"101","3":"103","4":"104"}')
    monkeypatch.setenv("APP_SWITCHER_WORKFLOWS_JSON", json.dumps([
        ["101", ["reception", "stock", "schedule", "attendance"]],
        ["103", ["kitchen", "cafe", "cashier", "recipes"]],
        ["104", ["my_work"]],
    ]))


def test_disabled_by_default_and_standalone_login(workspace, pilot, monkeypatch):
    monkeypatch.delenv("OPERATIONS_APP_SWITCHER_ENABLED")
    client, _ = workspace
    sign_in(client, 1)
    assert client.get(PATH).status_code == 404
    assert client.get("/api/auth/me").json()["name"] == "Alex Reception"


def test_authenticated_switching_and_independent_workflow_grants(workspace, pilot):
    client, _ = workspace
    assert client.get(PATH).status_code == 401
    sign_in(client, 1)
    response = client.get(f"{PATH}?staff_id=103")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert [link["href"] for link in response.json()] == [
        "/reception", "https://inventory.hiddenoasis.app/stock-requests",
        "https://staff.hiddenoasis.app/me#my-schedule",
        "https://staff.hiddenoasis.app/me#my-attendance",
    ]
    assert all(set(link) == {"app", "label", "href"} for link in response.json())

    assert client.post("/api/auth/logout", headers={"Origin": ORIGIN}).status_code == 200
    assert client.get(PATH).status_code == 401
    sign_in(client, 3)
    assert {link["label"] for link in client.get(PATH).json()} == {
        "Kitchen tickets", "Café tickets", "Cashier", "Recipes",
    }


def test_ownership_does_not_grant_access(workspace, pilot):
    client, session = workspace
    with session() as db:
        db.get(models.User, 2).role = "owner"
        db.commit()
    sign_in(client, 2)
    assert client.get(PATH).status_code == 403


def test_temporary_password_and_deactivated_sessions(workspace, pilot):
    client, session = workspace
    sign_in(client, 4)
    assert client.get(PATH).status_code == 428
    sign_in(client, 1)
    assert client.get(PATH).status_code == 200
    with session() as db:
        db.get(models.User, 1).is_active = False
        db.commit()
    assert client.get(PATH).status_code == 401


@pytest.mark.parametrize(("key", "raw"), [
    ("APP_SWITCHER_STAFF_LINKS_JSON", '{"1":"101","1":"103"}'),
    ("APP_SWITCHER_STAFF_LINKS_JSON", '{"1":"101","3":"101"}'),
    ("APP_SWITCHER_WORKFLOWS_JSON", '[["101",["stock"]],["101",["cashier"]]]'),
    ("APP_SWITCHER_WORKFLOWS_JSON", '[["101",["https://example.invalid"]]]'),
    ("APP_SWITCHER_WORKFLOWS_JSON", '[["101",["stock"]],["999",["cashier"]]]'),
])
def test_invalid_maps_fail_closed(workspace, pilot, monkeypatch, key, raw):
    client, _ = workspace
    monkeypatch.setenv(key, raw)
    sign_in(client, 1)
    assert client.get(PATH).status_code == 403


@pytest.mark.parametrize("mapping", [
    '{"1":"103"}', '{"2":"101"}', '{"1":"101","2":"101"}', 'broken',
])
def test_crosswalk_conflicts_never_route_to_another_employee(workspace, pilot, monkeypatch, mapping):
    client, _ = workspace
    monkeypatch.setenv("RECEPTION_STAFF_EMPLOYEE_LINKS_JSON", mapping)
    sign_in(client, 1)
    assert client.get(PATH).status_code == 403


def test_reception_needs_a_current_link_and_separate_grants(workspace, pilot, monkeypatch):
    client, session = workspace
    monkeypatch.setenv("APP_SWITCHER_WORKFLOWS_JSON", json.dumps([
        ["101", ["breakfast_plan", "breakfast_send", "night_sales", "reception_drawer"]]]))
    monkeypatch.delenv("RECEPTION_STAFF_EMPLOYEE_LINKS_JSON", raising=False)
    sign_in(client, 1)
    assert client.get(PATH).status_code == 403
    monkeypatch.setenv("RECEPTION_STAFF_EMPLOYEE_LINKS_JSON", '{"1":"101"}')
    response = client.get(PATH, headers={"X-Operations-User": "1"})
    assert [item["href"] for item in response.json()] == [
        "https://accounting.hiddenoasis.app/breakfast-planning",
        "https://pos.hiddenoasis.app/reception-breakfast",
        "https://accounting.hiddenoasis.app/reception-transactions",
    ]
    assert client.get(PATH, headers={"X-Operations-User": "2"}).status_code == 409
    with session() as db:
        db.get(models.User, 1).department_id = 2
        db.commit()
    assert client.get(PATH).status_code == 403


def test_security_can_plan_and_sell_only_if_individually_listed(workspace, pilot, monkeypatch):
    client, session = workspace
    monkeypatch.setenv("APP_SWITCHER_WORKFLOWS_JSON", json.dumps([
        ["103", ["breakfast_plan", "breakfast_send", "night_sales", "reception_drawer", "reception"]]]))
    sign_in(client, 3)
    assert client.get(PATH).status_code == 403
    with session() as db:
        db.add(models.Department(id=3, name="Security"))
        db.flush()
        db.get(models.User, 3).department_id = 3
        db.commit()
    assert [item["label"] for item in client.get(PATH).json()] == ["Plan breakfast", "After-hours sales"]
    monkeypatch.setenv("APP_SWITCHER_WORKFLOWS_JSON", '[["103",["breakfast_plan"]]]')
    assert [item["label"] for item in client.get(PATH).json()] == ["Plan breakfast"]
