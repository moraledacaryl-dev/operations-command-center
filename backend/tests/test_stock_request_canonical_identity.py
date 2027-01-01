"""Canonical identity is only exposed by scoped service verification."""
import json
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app import models, foundation_models
from app.database import get_db
from app.routers.api import require_user
from uuid import uuid4
from app.routers.stock_requests import router as existing_router
from app.routers.stock_request_identity import router
from app.services.reception_source_identity import SCOPE_ENV


def test_canonical_stock_request_identity_is_explicit_and_current(monkeypatch):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    models.Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db:
        front = models.Department(name='Front Desk')
        housekeeping = models.Department(name='Housekeeping')
        db.add_all([front, housekeeping]); db.flush()
        u = models.User(name='Fictional Reception', email='reception@example.invalid', password_hash='fictional', role='staff',
                        department_id=front.id, is_active=True, must_change_password=False)
        other = models.User(name='Fictional Housekeeping', email='housekeeping@example.invalid', password_hash='fictional',
                            role='staff', department_id=housekeeping.id, is_active=True, must_change_password=False)
        db.add_all([u, other]); db.commit()
        app=FastAPI();app.include_router(existing_router);app.include_router(router)
        app.dependency_overrides[get_db]=lambda:db
        app.dependency_overrides[require_user]=lambda:u
        key='fictional-roster-key-'+'R'*32
        monkeypatch.setenv('INVENTORY_STOCK_REQUEST_ROSTER_KEY', key)
        monkeypatch.setenv('ENVIRONMENT','production')
        headers={'X-Integration-Api-Key':key}
        url=f'/api/integrations/stock-request-staff/{u.id}/canonical-verify'
        with TestClient(app) as c:
            monkeypatch.delenv(SCOPE_ENV,raising=False)
            assert c.post(url).status_code==401
            assert c.post(url,headers=headers).status_code==403
            legacy=c.post(f'/api/integrations/stock-request-staff/{u.id}/verify',headers=headers)
            assert set(legacy.json())=={'operations_user_id','display_name','departments'}
            monkeypatch.setenv(SCOPE_ENV,json.dumps({str(u.id):'701',str(other.id):'702'}))
            assert c.post(url,headers=headers).json()=={
                'operations_user_id':u.id,'display_name':u.name,'departments':['Front Desk'],'source_staff_id':701}
            assert c.post(f'/api/integrations/stock-request-staff/{other.id}/canonical-verify',headers=headers).status_code==403
            ref=str(uuid4())
            link=f'/api/stock-requests/resume-link?client_reference={ref}'
            actor_headers={'X-Stock-Request-Actor':str(u.id)}
            monkeypatch.delenv('OPERATIONS_STOCK_REQUEST_RESUME_LINK_ENABLED',raising=False)
            assert c.get(link,headers=actor_headers).status_code==404
            monkeypatch.setenv('OPERATIONS_STOCK_REQUEST_RESUME_LINK_ENABLED','true')
            assert c.get(link,headers={'X-Stock-Request-Actor':str(other.id)}).status_code==409
            assert c.get(link,headers=actor_headers).json()=={'url':f'https://inventory.hiddenoasis.app/stock-requests/resume?ref={ref}'}
            monkeypatch.setenv(SCOPE_ENV,json.dumps({str(u.id):'701',str(other.id):'701'}))
            assert c.post(url,headers=headers).status_code==403
            monkeypatch.setenv(SCOPE_ENV,json.dumps({str(u.id):'701'}))
            u.must_change_password=True;db.commit()
            assert c.post(url,headers=headers).status_code==403
            u.must_change_password=False;u.is_active=False;db.commit()
            assert c.post(url,headers=headers).status_code==403
    engine.dispose()
