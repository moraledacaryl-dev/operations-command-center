"""Synthetic counterpart contract; real named Operations authorization and allowlist."""
import uuid
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app import models,foundation_models
from app.database import get_db
from app.routers.api import require_user
from app.routers import stock_requests as bridge

def test_ops_stock_request_named_identity(monkeypatch):
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);models.Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db:
        hk=models.Department(name='Housekeeping');front=models.Department(name='Front Desk');kitchen=models.Department(name='Kitchen');db.add_all([hk,front,kitchen]);db.flush()
        people={}
        for name,dept,role,temp in [('cleaner',hk,'staff',False),('front',front,'staff',False),('cook',kitchen,'staff',False),('owner',hk,'owner',False),('temp',hk,'staff',True)]:
            u=models.User(name='Synthetic '+name,role=role,department_id=dept.id,is_active=True,must_change_password=temp);people[name]=u;db.add(u)
        db.commit();actor={'user':people['cleaner']};test=FastAPI();test.include_router(bridge.router);test.dependency_overrides[get_db]=lambda:db;test.dependency_overrides[require_user]=lambda:actor['user'];c=TestClient(test)
        c.headers['X-Stock-Request-Actor']=str(people['cleaner'].id)
        with monkeypatch.context() as m:
            m.delenv('INVENTORY_STOCK_REQUEST_URL',raising=False);assert c.get('/api/stock-requests/access').json()=={'enabled':False};assert c.get('/api/stock-requests/catalog').status_code==503
        monkeypatch.setenv('INVENTORY_STOCK_REQUEST_ROSTER_KEY','test-roster-'+'R'*32);roster={'X-Integration-Api-Key':'test-roster-'+'R'*32}
        assert c.post('/api/integrations/stock-request-staff/roster',headers={'X-Integration-Api-Key':'wrong'}).status_code==401;r=c.post('/api/integrations/stock-request-staff/roster',headers=roster);assert r.status_code==200,r.text;assert {x['operations_user_id'] for x in r.json()}=={people['cleaner'].id,people['front'].id};assert all(set(x)=={'operations_user_id','display_name','departments'} for x in r.json())
        calls=[];loc,item=str(uuid.uuid4()),str(uuid.uuid4())
        def call(path,payload):
            calls.append((path,payload));assert payload['operations_user_id']==actor['user'].id
            if path=='catalog':return {'locations':[{'id':loc,'name':'Store','grant_revision':1,'private_cost':'1'}],'location_id':loc,'items':[{'id':item,'name':'Soap','unit':'PC','precision':0,'price':'1'}],'secret':'fixture-only'}
            view={'id':'REQ','reference':'PR-OP-REQ','status':'submitted','location_id':loc,'location_name':'Store','note':'low','private_cost':'99','lines':[{'item_id':item,'item_name':'Soap','unit':'PC','quantity':'2','price':'12'}]}
            return [view] if path=='history' else view
        monkeypatch.setattr(bridge,'inventory_call',call)
        cat=c.get('/api/stock-requests/catalog');assert cat.status_code==200 and 'cost' not in cat.text and 'price' not in cat.text;assert c.get('/api/stock-requests/access').json()=={'enabled':True}
        body={'location_id':loc,'item_id':item,'quantity':'2','note':'low','grant_revision':1,'client_reference':str(uuid.uuid4())}
        assert c.post('/api/stock-requests',json={**body,'operations_user_id':people['front'].id}).status_code==422
        assert c.post('/api/stock-requests',json={**body,'price':'1'}).status_code==422
        r=c.post('/api/stock-requests',json=body);assert r.status_code==201 and 'cost' not in r.text and 'price' not in r.text;assert calls[-1][1]['operations_user_id']==people['cleaner'].id
        original=calls[-1]
        assert original == ('submit', {**body, 'operations_user_id':people['cleaner'].id})
        # A lost acknowledgement followed by a shared-PC switch must never
        # re-key the same reference under another eligible employee.
        actor['user']=people['front']
        before=len(calls)
        assert c.post('/api/stock-requests',json=body).status_code==409
        assert c.get('/api/stock-requests/catalog').status_code==409
        assert c.get('/api/stock-requests').status_code==409
        actor['user']=people['cook']
        assert c.post('/api/stock-requests',json=body).status_code==409
        del c.headers['X-Stock-Request-Actor']
        assert c.post('/api/stock-requests',json=body).status_code==409
        assert len(calls)==before
        actor['user']=people['cleaner']
        c.headers['X-Stock-Request-Actor']=str(people['cleaner'].id)
        assert c.post('/api/stock-requests',json=body).status_code==201
        assert calls[-1]==original
        c.headers['X-Stock-Request-Actor']=str(people['front'].id)
        actor['user']=people['front'];assert c.get('/api/stock-requests').status_code==200;assert calls[-1][1]['operations_user_id']==people['front'].id
        for role in ('owner','cook','temp'):
            c.headers['X-Stock-Request-Actor']=str(people[role].id)
            actor['user']=people[role];before=len(calls);assert c.get('/api/stock-requests/access').json()=={'enabled':False};assert c.get('/api/stock-requests/catalog').status_code==403;assert c.post('/api/stock-requests',json=body).status_code==403;assert len(calls)==before
        people['cleaner'].is_active=False;db.commit();assert c.post(f'/api/integrations/stock-request-staff/{people["cleaner"].id}/verify',headers=roster).status_code==403
    engine.dispose()
