from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import delivery_receiver_grants as grants


@pytest.mark.parametrize("action,fields", [
    ("receipt", {"parcel_reference": "fictional", "lines": [{"line_id": "abc", "accepted": "1", "rejected": "0"}]}),
    ("cod-payment", {"actual_amount": "25", "evidence": "fictional"}),
])
def test_delivery_context_is_a_precondition_only(monkeypatch, action, fields):
    app = FastAPI()
    app.include_router(grants.router)
    user = SimpleNamespace(id=41, is_active=True, must_change_password=False, name="Fictional")
    grant = SimpleNamespace(enabled=True, revision=7)
    db = SimpleNamespace(get=lambda *args: grant)
    app.dependency_overrides[grants.require_user] = lambda: user
    app.dependency_overrides[grants.get_db] = lambda: db
    monkeypatch.setattr(grants, "_eligible", lambda db, user: True)
    calls = []
    delivery_id = "00000000-0000-4000-8000-000000000001"

    def inventory(path, body):
        if path == "list":
            return [dict(id=delivery_id, revision=1, destination="Desk", status="expected",
                         lines=[], unit_cost="private", receiver_context="wrong")]
        calls.append(body)
        return dict(receipt_id="1", status="reported", parcel_reference="fictional", payment_report_id="2")

    monkeypatch.setattr(grants, "inventory_call", inventory)
    client = TestClient(app)
    row, = client.get("/api/expected-deliveries").json()
    assert row["receiver_context"] == "41:7" and "unit_cost" not in row
    url = f"/api/expected-deliveries/{delivery_id}/{action}"
    body = dict(revision=1, idempotency_key="fictional", **fields)
    headers = {"X-Delivery-Actor": row["receiver_context"]}
    assert client.post(url, json=body).status_code == 422
    assert client.post(url, json={**body, "receiver_id": 99}, headers=headers).status_code == 422
    user.id = 42
    assert client.post(url, json=body, headers=headers).status_code == 409
    user.id, grant.revision = 41, 8
    assert client.post(url, json=body, headers=headers).status_code == 409
    grant.enabled = False
    assert client.post(url, json=body, headers=headers).status_code == 403
    assert not calls
    grant.enabled = True
    assert client.post(url, json=body, headers={"X-Delivery-Actor": "41:8"}).status_code == 201
    assert len(calls) == 1 and calls[0]["receiver_id"] == 41
    assert "receiver_context" not in calls[0]
