import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.database import Base
from app.pool_admission_models import PoolAdmissionEvent, PoolAdmissionWindow
from app.routers.pool_admissions import _windows
from app.routers import parent_resort_overview as parent_route
from test_parent_resort_viewer_isolation import workspace, grant, login
from app.services.parent_pool_submissions import submitted_security_count
from app.services.parent_resort_overview import overview_projection

NOW = datetime(2026, 12, 28, 9, 45, tzinfo=timezone.utc)  # 17:45 Manila
CONFIG = '[["morning","08:00","12:00",30],["afternoon","13:00","17:00",30]]'


@pytest.fixture
def source(monkeypatch, tmp_path):
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_COUNT_SOURCE_ENABLED", "true")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PROPERTY_ID", "253718")
    monkeypatch.setenv("POOL_ADMISSIONS_ENABLED", "true")
    monkeypatch.setenv("POOL_ADMISSION_WINDOWS_JSON", CONFIG)
    engine = create_engine(f"sqlite:///{tmp_path / 'parent-pool.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)
    with session() as db:
        db.add(models.Department(id=4, name="Security"))
        db.add(models.Department(id=5, name="Front Desk"))
        db.add(models.User(id=40, name="Fictional Guard", role="staff", email="fiction-guard",
                           department_id=4, is_active=True))
        db.add(models.User(id=41, name="Fictional Owner", role="owner", email="fiction-owner", is_active=True))
        db.add(models.User(id=42, name="Fictional Reception", role="staff", email="fiction-reception", department_id=5, is_active=True))
        db.flush()
        windows = _windows(NOW.astimezone(ZoneInfo("Asia/Manila")).date())
        for window in windows:
            db.add(PoolAdmissionWindow(key=window.key, business_date=window.business_date.isoformat(),
                starts_at=window.starts_at, ends_at=window.ends_at, submit_until=window.submit_until,
                security_revision=0, reception_revision=0))
        db.commit()
        yield db, windows
    engine.dispose()


def append(db, window, action, category=None, delta=0, *, owner=False, side="security"):
    row = db.get(PoolAdmissionWindow, window.key)
    attr = side + "_revision"
    revision = getattr(row, attr) + 1
    setattr(row, attr, revision)
    timestamp = window.ends_at if action == "submit" else (window.ends_at if owner else window.starts_at)
    db.add(PoolAdmissionEvent(window_key=window.key, side=side, revision=revision, request_id=str(uuid.uuid4()),
        actor_user_id=41 if owner else (42 if side == "reception" else 40),
        actor_staff_id="OWNER" if owner else ("RECEPTION" if side == "reception" else "GUARD"),
        actor_name="PRIVATE NAME", action=action, category=category, delta=delta,
        reason="review correction" if owner else "", recorded_at=timestamp))
    db.commit()


def test_partial_count_uses_only_submitted_original_security_first_entries(source):
    db, (morning, afternoon) = source
    for category, count in (("chargeable_adult", 6), ("chargeable_child", 2),
                            ("included_guest", 1), ("complimentary", 1),
                            ("reentry", 5), ("non_chargeable_visitor", 2), ("unknown", 1)):
        append(db, morning, "change", category, count)
    append(db, morning, "submit")
    append(db, morning, "owner_correction", "chargeable_adult", 3, owner=True)
    append(db, morning, "change", "chargeable_adult", 99, side="reception")
    append(db, afternoon, "change", "chargeable_adult", 50)  # not submitted
    evidence = submitted_security_count(db, NOW)
    assert evidence["security_admissions"] == 10
    assert evidence["chargeable_admissions"] == 8
    assert evidence["security_adults"] == 6 and evidence["security_kids"] == 2
    assert evidence["security_included_guests"] == 1 and evidence["security_complimentary"] == 1
    assert evidence["security_reentries"] == 5 and evidence["security_visitors"] == 2
    assert evidence["unclassified_entries"] == 1
    assert not evidence["complete"]
    assert evidence["submitted_windows"] == 1 and evidence["expected_windows"] == 2
    assert "PRIVATE NAME" not in str(evidence) and "GUARD" not in str(evidence)
    result = overview_projection(now=NOW, pool_count=evidence)["pool"]
    assert result["admissions"]["state"] == "reported" and result["admissions"]["value"] == 10
    assert result["chargeable"]["value"] == 8
    assert result["security_categories"]["adults"]["value"] == 6
    assert result["security_categories"]["kids"]["value"] == 2
    assert result["security_categories"]["included_guests"]["value"] == 1
    assert result["security_categories"]["complimentary"]["value"] == 1
    assert result["security_categories"]["reentries"]["value"] == 5
    assert result["window_coverage"]["complete"] is False
    assert result["payments"]["cash"]["submitted"]["value"] is None


def test_missing_unsubmitted_never_invents_zero_and_all_windows_empty_is_reported(source):
    db, (morning, afternoon) = source
    assert submitted_security_count(db, NOW) is None
    append(db, morning, "submit")
    append(db, afternoon, "submit")
    evidence = submitted_security_count(db, NOW)
    assert evidence["complete"] is True
    assert evidence["security_admissions"] == 0
    result = overview_projection(now=NOW, pool_count=evidence)["pool"]
    assert result["admissions"]["state"] == "reported" and result["admissions"]["value"] == 0
    assert result["window_coverage"]["complete"] is True


def test_gate_and_exact_property_and_changed_window_fail_closed(source, monkeypatch):
    db, (morning, afternoon) = source
    append(db, morning, "submit")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_COUNT_SOURCE_ENABLED", "false")
    assert submitted_security_count(db, NOW) is None
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_COUNT_SOURCE_ENABLED", "true")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PROPERTY_ID", "1")
    assert submitted_security_count(db, NOW) is None
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PROPERTY_ID", "253718")
    monkeypatch.setenv("POOL_ADMISSION_WINDOWS_JSON", '[["morning","08:00","11:00",30],["afternoon","13:00","17:00",30]]')
    assert submitted_security_count(db, NOW) is None


def test_bad_history_not_counted(source):
    db, (morning, afternoon) = source
    append(db, morning, "submit")
    row = db.get(PoolAdmissionWindow, morning.key)
    row.security_revision += 1
    db.commit()
    assert submitted_security_count(db, NOW) is None


def test_real_parent_route_reads_aggregate_only_after_named_viewer_and_source_gates(workspace, monkeypatch):
    client, session = workspace
    grant(monkeypatch)
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_COUNT_SOURCE_ENABLED", "true")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PROPERTY_ID", "253718")
    monkeypatch.setenv("POOL_ADMISSIONS_ENABLED", "true")
    monkeypatch.setenv("POOL_ADMISSION_WINDOWS_JSON", CONFIG)
    monkeypatch.setattr(parent_route, "utc_now", lambda: NOW)
    with session() as db:
        db.add(models.Department(id=4, name="Security"))
        db.add(models.User(id=40, name="Fictional Guard", email="fiction-guard",
                           role="staff", department_id=4, is_active=True))
        db.flush()
        morning = _windows(NOW.astimezone(ZoneInfo("Asia/Manila")).date())[0]
        db.add(PoolAdmissionWindow(key=morning.key, business_date=morning.business_date.isoformat(),
            starts_at=morning.starts_at, ends_at=morning.ends_at, submit_until=morning.submit_until,
            security_revision=0, reception_revision=0))
        db.commit()
        append(db, morning, "change", "chargeable_adult", 5)
        append(db, morning, "submit")
    assert login(client, 21).status_code == 200
    response = client.get("/api/parent-resort-overview")
    assert response.status_code == 200, response.text
    pool = response.json()["pool"]
    assert pool["admissions"]["value"] == 5
    assert pool["security_categories"]["adults"]["value"] == 5
    assert pool["security_categories"]["kids"]["value"] == 0
    assert pool["window_coverage"]["complete"] is False
    assert "PRIVATE NAME" not in response.text and "GUARD" not in response.text
    assert client.get("/api/pool-admissions/owner/windows").status_code == 403
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_COUNT_SOURCE_ENABLED", "false")
    assert client.get("/api/parent-resort-overview").json()["pool"]["admissions"]["value"] is None


def test_inconsistent_typed_security_total_fails_closed(source):
    db, (morning, afternoon) = source
    append(db, morning, "change", "chargeable_adult", 5)
    append(db, morning, "submit")
    evidence = submitted_security_count(db, NOW)
    evidence["security_kids"] = 9  # contradicts the exact ledger total
    result = overview_projection(now=NOW, pool_count=evidence)["pool"]
    assert result["admissions"]["value"] is None
    assert result["security_categories"] is None
