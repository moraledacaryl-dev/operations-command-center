from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app import models
from app.auth import hash_password
from app.database import Base, get_db
from app.main import app
from app.routers import parent_resort_overview as route

PASSWORD = "Fictional-Viewer-275!"
ORIGIN = "http://localhost:3000"


@pytest.fixture
def workspace(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'parent-viewer.db'}")
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE users ADD COLUMN session_version INTEGER NOT NULL DEFAULT 0"))
    session = sessionmaker(bind=engine)
    monkeypatch.setattr("app.session_lifecycle.SessionLocal", session)
    monkeypatch.setattr("app.login_rate_limit.SessionLocal", session)
    monkeypatch.setattr("app.authorization_freshness.SessionLocal", session)
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.setenv("ALLOW_DEMO_SEED", "false")
    monkeypatch.delenv("PARENT_RESORT_OVERVIEW_ENABLED", raising=False)
    monkeypatch.delenv("PARENT_RESORT_OVERVIEW_ROOM_SOURCE_ENABLED", raising=False)

    def db_override():
        with session() as db:
            yield db

    with session() as db:
        db.add(models.Department(id=1, name="Front Desk"))
        db.flush()
        for ident, role, department, temporary in [
            (21, "resort_viewer", None, False), (22, "resort_viewer", None, True),
            (23, "resort_viewer", 1, False), (24, "owner", None, False),
            (25, "resort_viewer", None, False),
        ]:
            db.add(models.User(id=ident, name=f"Fictional {ident}", department_id=department,
                role=role, email=f"fiction-parent-{ident}", is_active=True,
                password_hash=hash_password(PASSWORD), must_change_password=temporary))
        db.commit()

    app.dependency_overrides[get_db] = db_override
    try:
        yield TestClient(app, base_url="https://testserver"), session
    finally:
        app.dependency_overrides.pop(get_db)
        engine.dispose()


def login(client, ident):
    return client.post("/api/auth/login", json={"email": f"fiction-parent-{ident}", "password": PASSWORD},
                       headers={"Origin": ORIGIN})


def grant(monkeypatch):
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ENABLED", "true")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_USER_IDS", "21,22,23")


def test_default_off_and_no_borrowed_owner_permission(workspace, monkeypatch):
    client, _ = workspace
    assert client.get("/api/parent-resort-overview").status_code == 401
    assert login(client, 21).status_code == 403
    grant(monkeypatch)
    assert login(client, 25).status_code == 403
    assert login(client, 23).status_code == 403  # department membership
    assert login(client, 24).status_code == 200
    assert client.get("/api/parent-resort-overview").status_code == 403
    assert client.get("/api/meta").status_code == 200


def test_viewer_cannot_access_existing_private_routes_and_revocation(workspace, monkeypatch):
    client, _ = workspace
    grant(monkeypatch)
    assert login(client, 21).status_code == 200
    response = client.get("/api/parent-resort-overview")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["rooms"]["occupied"]["value"] is None
    assert response.json()["pool"]["payments"]["cash"]["submitted"]["value"] is None
    for path in ("/api/meta", "/api/reception", "/api/rooms", "/api/guests", "/api/users",
                 "/api/admin/users", "/api/notifications", "/api/owner-notices", "/api/tasks",
                 "/uploads/private.jpg", "/api/parent-resort-overview/"):
        denied = client.get(path)
        assert denied.status_code == 403, (path, denied.status_code, denied.text)
    assert client.post("/api/tasks", json={}, headers={"Origin": ORIGIN}).status_code >= 400
    assert client.get("/api/auth/me").status_code == 200
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ENABLED", "false")
    assert client.get("/api/parent-resort-overview").status_code == 403
    assert client.post("/api/auth/logout", headers={"Origin": ORIGIN}).status_code == 200
    assert client.get("/api/parent-resort-overview").status_code == 401


def test_viewer_temporary_password_is_enforced(workspace, monkeypatch):
    client, _ = workspace
    grant(monkeypatch)
    assert login(client, 22).status_code == 200
    result = client.get("/api/parent-resort-overview")
    assert result.status_code == 428
    assert result.json()["code"] == "password_change_required"


def test_room_adapter_only_reads_exact_approved_source(monkeypatch):
    calls = []
    monkeypatch.setattr(route, "_read_booking_mirror", lambda: calls.append("read") or {"coverage": "partial_booking_mirror"})
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ROOM_SOURCE_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED", "true")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_PROPERTY_ID", "1")
    assert route.parent_room_mirror() is None
    assert not calls
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKING_MIRROR_PROPERTY_ID", "253718")
    assert route.parent_room_mirror()["coverage"] == "partial_booking_mirror"
    assert calls == ["read"]


def test_viewer_route_strips_private_rows(workspace, monkeypatch):
    client, _ = workspace
    grant(monkeypatch)
    now = datetime(2026, 12, 28, 9, 45, tzinfo=timezone.utc)
    monkeypatch.setattr(route, "utc_now", lambda: now)
    monkeypatch.setattr(route, "parent_room_mirror", lambda: {
        "coverage": "partial_booking_mirror", "complete_manifest_verified": False,
        "business_date": "2026-12-28", "fetched_at": now.isoformat(),
        "rows": [{"schedule": "arrival", "guest_name": "PRIVATE NAME", "accounting_booking_ref": "SECRET BOOKING",
                  "accounting_folio_balance_php": "100.00"}]})
    assert login(client, 21).status_code == 200
    response = client.get("/api/parent-resort-overview")
    assert response.status_code == 200
    assert response.json()["rooms"]["reported_arrivals"]["value"] == 1
    assert "PRIVATE NAME" not in response.text and "SECRET BOOKING" not in response.text


def test_parent_open_timestamp_is_explicit_throttled_and_owner_only(workspace, monkeypatch):
    client, session = workspace
    grant(monkeypatch)
    now = datetime(2026,12,28,9,45,tzinfo=timezone.utc)
    clock = [now]
    monkeypatch.setattr(route,"utc_now",lambda:clock[0])
    monkeypatch.setattr(route,"parent_room_registry",lambda:{
        "coverage":"verified_mapped_room_subset","business_date":"2026-12-28","property_id":"253718",
        "observed_at":clock[0].isoformat(),"catalog_verified_at":now.isoformat(),
        "physical_room_count":2,"room_names":["Fictional room A","Fictional room B"]})
    from app.services.parent_view_history import ENTITY
    with session() as db:
        db.add(models.User(id=26,name="Fictional Admin",role="admin",email="fiction-parent-26",
                   is_active=True,password_hash=hash_password(PASSWORD)))
        db.commit()
    assert login(client,21).status_code == 200
    initial = client.get("/api/parent-resort-overview")
    assert initial.status_code == 200 and initial.json()["rooms"]["registry"]["mapped"]["value"] == 2
    with session() as db:
        assert db.query(models.ActivityLog).filter_by(entity_type=ENTITY).count() == 0
    marker = {"X-Parent-Overview-Open":"true"}
    assert client.get("/api/parent-resort-overview",headers=marker).status_code == 200
    clock[0] += timedelta(minutes=1)
    assert client.get("/api/parent-resort-overview",headers=marker).status_code == 200
    clock[0] += timedelta(minutes=2)
    assert client.get("/api/parent-resort-overview").status_code == 200
    with session() as db:
        assert db.query(models.ActivityLog).filter_by(entity_type=ENTITY).count() == 1
    assert client.get("/api/parent-resort-overview",headers=marker).status_code == 200
    assert client.get("/api/parent-resort-overview/owner/viewers").status_code == 403
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ENABLED","false")
    assert client.get("/api/parent-resort-overview",headers=marker).status_code == 403
    with session() as db:
        rows = db.query(models.ActivityLog).filter_by(entity_type=ENTITY).all()
        assert len(rows) == 2 and all(row.actor_id==21 and row.entity_id==21 and row.metadata_json is None for row in rows)
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ENABLED","true")
    assert login(client,26).status_code == 200
    assert client.get("/api/parent-resort-overview/owner/viewers").status_code == 403
    assert client.get("/api/parent-resort-overview",headers=marker).status_code == 403
    assert login(client,24).status_code == 200
    result = client.get("/api/parent-resort-overview/owner/viewers")
    assert result.status_code == 200 and result.headers["cache-control"] == "private, no-store"
    viewer = next(row for row in result.json()["viewers"] if row["user_id"]==21)
    assert viewer["last_login_at"] and viewer["last_overview_opened_at"] == clock[0].isoformat()
    assert set(viewer)=={"user_id","name","last_login_at","last_overview_opened_at"}
    with session() as db:
        assert db.query(models.ActivityLog).filter_by(entity_type=ENTITY).count() == 2


def test_registry_adapter_default_off_wrong_property_and_key_collision(monkeypatch):
    from app.services import parent_room_registry as registry
    calls=[]
    monkeypatch.setattr(registry,"_fetch",lambda key:calls.append(key) or {"coverage":"verified_mapped_room_subset"})
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_ENABLED","false")
    key="fictional-room-registry-key-472hj8mdLQ5"
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_KEY",key)
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_PROPERTY_ID","253718")
    assert registry.parent_room_registry() is None
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_ENABLED","true")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_PROPERTY_ID","999")
    assert registry.parent_room_registry() is None
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_PROPERTY_ID","253718")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY",key)
    assert registry.parent_room_registry() is None
    assert not calls
    monkeypatch.delenv("RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY")
    monkeypatch.setenv("RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY",key)
    assert registry.parent_room_registry() is None
    monkeypatch.delenv("RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY")
    assert registry.parent_room_registry()["coverage"] == "verified_mapped_room_subset"
    assert calls == [key]


def test_room_only_presentation_hides_only_unconfigured_sections(workspace, monkeypatch):
    client, _ = workspace
    grant(monkeypatch)
    for flag in ("POOL_COUNT", "POOL_PAYMENT", "CHILLER", "ICE_CREAM"):
        monkeypatch.delenv("PARENT_RESORT_OVERVIEW_" + flag + "_SOURCE_ENABLED", raising=False)
    assert login(client,21).status_code == 200
    response = client.get("/api/parent-resort-overview").json()
    assert response["sections"] == {"pool":False,"chiller":False,"ice_cream":False}
    # Source opted in but currently unavailable: keep the card visible.
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_COUNT_SOURCE_ENABLED","true")
    monkeypatch.setenv("POOL_ADMISSIONS_ENABLED","false")
    response = client.get("/api/parent-resort-overview").json()
    assert response["sections"] == {"pool":True,"chiller":False,"ice_cream":False}
    assert response["pool"]["admissions"]["value"] is None
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_CHILLER_SOURCE_ENABLED","true")
    assert client.get("/api/parent-resort-overview").json()["sections"]["chiller"] is True
