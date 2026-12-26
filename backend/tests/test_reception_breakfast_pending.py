from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from app.services import reception_breakfast_pending as breakfast
from app.services import reception_status as status
from test_reception import workspace  # noqa: F401

NOW = datetime(2026, 12, 26, 17, tzinfo=timezone.utc)
POS_KEY = "a9b8c7d6e5f4g3h2j1k0m9n8p7q6r5s4"
POS_URL = "http://127.0.0.1:8100/api/kitchen/operations-summary"
PLANS_URL = "http://127.0.0.1:8100/api/kitchen/operations-breakfast-plans"


def configure(monkeypatch):
    monkeypatch.setattr(status, "utc_now", lambda: NOW)
    monkeypatch.setenv("RECEPTION_BREAKFAST_PLANS_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_BREAKFAST_PLANS_USER_IDS", "1")
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_URL", POS_URL)
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_KEY", POS_KEY)


def payload():
    return {"business_date": "2026-12-27", "observed_at": NOW.isoformat(),
            "scope": "eligible_unreserved_planned_slots_only", "days": [
                {"state": "available", "service_date": "2026-12-27", "pending_planned_slots": 3,
                 "drink_choices": {"brewed_coffee": 1, "sikwate": 2}, "guest_name": "private"},
                {"state": "available", "service_date": "2026-12-28", "pending_planned_slots": 0,
                 "drink_choices": {"brewed_coffee": 0, "sikwate": 0}},
            ], "guest_allowance": 1200}


def test_independent_named_scope_and_dedicated_pos_origin(monkeypatch):
    db = Mock()
    mapping = db.query.return_value.filter_by.return_value.limit.return_value
    mapping.all.return_value = [("101",)]
    user = SimpleNamespace(id=1, is_active=True)
    calls = []
    monkeypatch.setattr(breakfast, "_fetch", lambda *args: calls.append(args) or payload())
    monkeypatch.delenv("RECEPTION_BREAKFAST_PLANS_ENABLED", raising=False)
    assert breakfast.pending_breakfast(db, user) is None
    configure(monkeypatch)
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_USER_IDS", "2")
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_ENABLED", "false")
    # The dedicated POS service key is reused, but browser KDS permission is
    # independent; only this exact Breakfast allowlist authorizes this call.
    assert breakfast.pending_breakfast(db, SimpleNamespace(id=2, is_active=True)) is None
    assert breakfast.pending_breakfast(db, SimpleNamespace(id=1, is_active=False)) is None
    for bad_mapping in ([], [("x",)], [("1",), ("2",)]):
        mapping.all.return_value = bad_mapping
        assert breakfast.pending_breakfast(db, user) is None
    assert calls == []
    mapping.all.return_value = [("101",)]
    result = breakfast.pending_breakfast(db, user)
    assert result["days"][0]["pending_planned_slots"] == 3
    assert result["days"][1]["pending_planned_slots"] == 0
    assert "private" not in str(result) and "guest_allowance" not in result
    assert calls == [(PLANS_URL, POS_KEY, "X-POS-Reception-Key")]
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_URL", POS_URL.replace("127.0.0.1", "example.test"))
    assert breakfast.pending_breakfast(db, user) is None
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_URL", POS_URL + "?redirect=1")
    assert breakfast.pending_breakfast(db, user) is None
    monkeypatch.setenv("RECEPTION_POS_SUMMARY_URL", POS_URL)
    monkeypatch.setenv("RECEPTION_STAFFING_KEY", POS_KEY)
    assert breakfast.pending_breakfast(db, user) is None
    monkeypatch.delenv("RECEPTION_STAFFING_KEY")
    monkeypatch.setenv("RECEPTION_BREAKFAST_PLANS_USER_IDS", "1,invalid")
    assert breakfast.pending_breakfast(db, user) is None
    assert len(calls) == 1


def test_partial_invalid_days_and_manila_freshness(monkeypatch):
    configure(monkeypatch)
    data = payload()
    data["days"][0]["pending_planned_slots"] = -1
    result = breakfast._projection(data)
    assert result["days"][0] == {"state":"unavailable", "service_date":"2026-12-27"}
    assert result["days"][1]["pending_planned_slots"] == 0
    data["days"][0]["state"] = "disabled"
    assert breakfast._projection(data)["days"][0] == {"state":"disabled", "service_date":"2026-12-27"}
    data = payload()
    data["days"][1]["drink_choices"]["sikwate"] = 1
    result = breakfast._projection(data)
    assert result["days"][1] == {"state":"unavailable", "service_date":"2026-12-28"}
    for t in (NOW - timedelta(seconds=61), NOW + timedelta(seconds=1)):
        with pytest.raises(ValueError):
            breakfast._projection({**payload(), "observed_at": t.isoformat()})
    with pytest.raises(ValueError):
        breakfast._projection({**payload(), "business_date":"2026-12-26"})
    data = payload()
    data["days"][1]["service_date"] = "2026-12-27"
    with pytest.raises(ValueError):
        breakfast._projection(data)
    with pytest.raises(ValueError):
        breakfast._projection({**payload(), "scope":"all_guests"})


def test_source_outage_is_independent(monkeypatch):
    configure(monkeypatch)
    db = Mock()
    db.query.return_value.filter_by.return_value.limit.return_value.all.return_value = [("1",)]
    user = SimpleNamespace(id=1, is_active=True)
    def fail(*args):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(breakfast, "_fetch", fail)
    assert breakfast.pending_breakfast(db, user) is None


def test_real_reception_scope_and_revocation(workspace, monkeypatch):
    from app.integration_models import ExternalUserIdentity
    from test_reception import sign_in
    client, session = workspace
    configure(monkeypatch)
    calls=[]
    monkeypatch.setattr(breakfast, "_fetch", lambda *args: calls.append(args) or payload())
    sign_in(client, 1)
    assert client.get("/api/reception").json()["pending_breakfast"] is None
    with session() as db:
        db.add(ExternalUserIdentity(user_id=1, source_app="hidden_oasis_staff_payroll", external_user_id="101", status="active"))
        db.commit()
    result = client.get("/api/reception")
    assert result.status_code == 200
    assert result.headers["cache-control"] == "private, no-store"
    assert result.json()["pending_breakfast"]["days"][0]["pending_planned_slots"] == 3
    assert "private" not in result.text
    with session() as db:
        db.query(ExternalUserIdentity).filter_by(user_id=1).one().status = "inactive"
        db.commit()
    assert client.get("/api/reception").json()["pending_breakfast"] is None
    sign_in(client, 2)
    assert client.get("/api/reception").json()["pending_breakfast"] is None
    sign_in(client, 3)
    assert client.get("/api/reception").status_code == 403
    assert len(calls) == 1
