import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.database import get_db
from app.routers.api import require_user
from app.routers.authorized_crud import router as crud_router


@pytest.fixture()
def context():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    department = models.Department(name='Fictional Reception')
    db.add(department)
    db.flush()
    first = models.User(name='Fictional Manager One', email='first@example.invalid', role='owner', department_id=department.id, is_active=True)
    next_actor = models.User(name='Fictional Manager Two', email='second@example.invalid', role='owner', department_id=department.id, is_active=True)
    db.add_all([first, next_actor])
    db.commit()
    note = models.ShiftNote(title='Fictional note', status='New', department_id=department.id, submitted_by_id=first.id)
    db.add(note)
    db.commit()
    app = FastAPI()
    app.include_router(crud_router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_user] = lambda: next_actor
    try:
        with TestClient(app) as client:
            yield client, db, first, next_actor, note, department
    finally:
        db.close()
        engine.dispose()


def test_old_workspace_cannot_publish_under_new_signed_in_manager(context):
    client, db, first, next_actor, note, department = context
    payload = {'title':'Fictional new handover', 'note':'Fictional detail', 'shift':'AM', 'category':'Other', 'urgency':'Normal', 'status':'New', 'department_id':department.id}
    rejected = client.post('/api/shift-notes', json=payload, headers={'X-Shift-Actor':str(first.id)})
    assert rejected.status_code == 409
    assert db.query(models.ShiftNote).count() == 1
    accepted = client.post('/api/shift-notes', json=payload, headers={'X-Shift-Actor':str(next_actor.id)})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()['submitted_by_id'] == next_actor.id
    assert db.query(models.ShiftNote).count() == 2


def test_legacy_publish_remains_compatible_and_attributed(context):
    client, db, _, next_actor, _, department = context
    payload = {'title':'Fictional legacy handover', 'note':'Fictional detail', 'department_id':department.id}
    accepted = client.post('/api/shift-notes', json=payload)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()['submitted_by_id'] == next_actor.id
    assert db.query(models.ShiftNote).count() == 2
