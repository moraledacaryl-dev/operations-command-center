from fastapi import HTTPException, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import pytest
from app import models
from app import foundation_models  # register outbox table
from app.database import get_db
from app.routers.api import require_user
from app.routers.delivery_receiver_grants import router


@pytest.fixture
def setup():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    front = models.Department(name='Front Desk')
    house = models.Department(name='Housekeeping')
    db.add_all([front, house]); db.flush()
    owner = models.User(name='Owner', role='owner', department_id=front.id)
    alice = models.User(name='Alice', role='staff', department_id=front.id, email='alice@example.invalid', password_hash='unchanged')
    bob = models.User(name='Bob', role='staff', department_id=front.id)
    unrelated = models.User(name='House staff', role='staff', department_id=house.id)
    temp = models.User(name='Password change', role='staff', department_id=front.id, must_change_password=True)
    db.add_all([owner,alice,bob,unrelated,temp]); db.commit()
    actor = {'id':owner.id}
    app = FastAPI(); app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_user] = lambda: db.get(models.User, actor['id'])
    yield TestClient(app),db,actor,owner,alice,bob,unrelated,temp
    db.close()


def test_grant_revoke_and_named_identity(setup, monkeypatch):
    c,db,actor,owner,a,b,other,temp=setup
    root='/api/delivery-receiver-settings'
    assert c.put(f'{root}/{other.id}',json={'enabled':True}).status_code==422
    assert c.put(f'{root}/{a.id}',json={'enabled':True,'actor_id':b.id}).status_code==422
    assert c.put(f'{root}/{a.id}',json={'enabled':'false'}).status_code==422
    assert c.put(f'{root}/{a.id}',json={'enabled':True}).json()['grant_revision']==1
    assert c.put(f'{root}/{a.id}',json={'enabled':True}).json()['grant_revision']==1
    assert db.get(models.User,a.id).password_hash=='unchanged'
    actor['id']=a.id
    assert c.get('/api/delivery-receiver-me').json()['operations_user_id']==a.id
    assert c.get(root).status_code==403
    assert c.put(f'{root}/{b.id}',json={'enabled':True}).status_code==403
    actor['id']=b.id
    assert c.get('/api/delivery-receiver-me').status_code==403
    monkeypatch.setenv('INVENTORY_DELIVERY_ROSTER_KEY','A'*32)
    roster='/api/integrations/delivery-receivers/roster'
    assert c.post(roster).status_code==401
    assert c.post(roster,headers={'X-Integration-Api-Key':'wrong'}).status_code==401
    header={'X-Integration-Api-Key':'A'*32}
    assert [x['operations_user_id'] for x in c.post(roster,headers=header).json()]==[a.id]
    actor['id']=owner.id
    assert c.put(f'{root}/{a.id}',json={'enabled':False}).json()['grant_revision']==2
    assert c.post(roster,headers=header).json()==[]
    assert c.post(f'/api/integrations/delivery-receivers/{a.id}/verify',headers=header).status_code==403
    actor['id']=a.id
    assert c.get('/api/delivery-receiver-me').status_code==403
    assert db.query(models.DeliveryReceiverGrantAudit).filter_by(user_id=a.id).count()==2


def test_first_login_deactivation_and_missing_key(setup,monkeypatch):
    c,db,actor,owner,a,b,other,temp=setup
    root='/api/delivery-receiver-settings'; roster='/api/integrations/delivery-receivers/roster'
    monkeypatch.delenv('INVENTORY_DELIVERY_ROSTER_KEY',raising=False)
    assert c.post(roster).status_code==503
    monkeypatch.setenv('INVENTORY_DELIVERY_ROSTER_KEY','A'*32)
    header={'X-Integration-Api-Key':'A'*32}
    assert c.put(f'{root}/{temp.id}',json={'enabled':True}).status_code==200
    assert c.post(roster,headers=header).json()==[]
    actor['id']=temp.id
    assert c.get('/api/delivery-receiver-me').status_code==403
    temp.must_change_password=False; db.commit()
    assert c.get('/api/delivery-receiver-me').status_code==200
    temp.is_active=False; db.commit()
    assert c.get('/api/delivery-receiver-me').status_code==403
    assert c.post(roster,headers=header).json()==[]


def test_staff_purchase_review_outbox(setup):
    import json
    from app.foundation_models import IntegrationEventOutbox
    c,db,actor,owner,a,b,other,temp=setup
    path='/api/staff-supply-purchases'
    p={'item_description':'Synthetic purchase','actual_amount':'109.00','paid':True,'receipt_reference':'private evidence','payment_reference':'private original reference','client_reference':'test-1'}
    actor['id']=a.id
    r=c.post(path,json=p);assert r.status_code==201,r.text;row=r.json()
    assert c.post(path,json=p).json()==row
    actor['id']=b.id;assert c.get(path).json()==[]
    assert c.post(path+'/'+str(row['id'])+'/review',json={'decision':'approved_for_followup','note':'test'}).status_code==403
    actor['id']=owner.id
    assert c.post(path+'/'+str(row['id'])+'/review',json={'decision':'approved_for_followup','note':'test'}).status_code==200
    assert c.post(path+'/'+str(row['id'])+'/review',json={'decision':'approved_for_followup','note':'test'}).status_code==409
    out=db.query(IntegrationEventOutbox).all();assert len(out)==1
    envelope=json.loads(out[0].payload_json);assert envelope['financial_effect']=='reference_only' and envelope['amount']==0
    assert envelope['payload']['data']['reconciliation_status']=='pending_staff_reimbursement_review'
    actor['id']=a.id
    assert c.post(path,json={**p,'paid':False,'payment_reference':None,'client_reference':'test-2'}).status_code==422


def test_private_approved_staff_source_distinct_key(setup,monkeypatch):
    c,db,actor,owner,a,b,other,temp=setup
    path='/api/staff-supply-purchases';p={'item_description':'Synthetic soap','actual_amount':'25.00','paid':True,'receipt_reference':'PRIVATE receipt','supplier_name':'Synthetic vendor','client_reference':'source-review-1'}
    actor['id']=a.id;row=c.post(path,json=p).json()
    route=f'/api/integrations/staff-supply-purchase-review/{row["id"]}/verify'
    monkeypatch.setenv('INVENTORY_DELIVERY_ROSTER_KEY','A'*32);monkeypatch.setenv('INVENTORY_STAFF_PURCHASE_REVIEW_KEY','B'*32)
    assert c.post(route,headers={'X-Integration-Api-Key':'A'*32}).status_code==401
    assert c.post(route,headers={'X-Integration-Api-Key':'B'*32}).status_code==409
    actor['id']=owner.id;assert c.post(path+'/'+str(row['id'])+'/review',json={'decision':'approved_for_followup','note':'Owner reviewed actual invoice'}).status_code==200
    source=c.post(route,headers={'X-Integration-Api-Key':'B'*32});assert source.status_code==200,source.text
    data=source.json();assert data['source_event_id']==f'staff-supply-purchase:{row["id"]}:owner-approved' and data['receipt_reference']=='PRIVATE receipt' and data['paid'] is True
    assert c.post(route).status_code==401


def test_staff_purchase_worker_uses_only_dedicated_ingress(setup,monkeypatch):
    import json,httpx
    from scripts import publish_staff_purchase_reviews as publisher
    from app.foundation_models import IntegrationEventOutbox
    c,db,actor,owner,a,b,other,temp=setup
    path='/api/staff-supply-purchases'
    actor['id']=a.id
    row=c.post(path,json={'item_description':'Synthetic purchase','actual_amount':'109.00','paid':True,'receipt_reference':'private evidence','payment_reference':'private original reference','client_reference':'scope-test'}).json()
    actor['id']=owner.id
    assert c.post(path+'/'+str(row['id'])+'/review',json={'decision':'approved_for_followup','note':'test'}).status_code==200
    key='synthetic-scoped-accounting-key-not-production'
    monkeypatch.setenv('ACCOUNTING_STAFF_PURCHASE_URL','http://accounting.example.invalid/')
    monkeypatch.setenv('ACCOUNTING_STAFF_PURCHASE_KEY',key)
    monkeypatch.setattr(publisher,'SessionLocal',sessionmaker(bind=db.get_bind()))
    captured=[]
    def post(url,**kwargs):
        captured.append((url,kwargs))
        return httpx.Response(200,json={'id':1,'status':'ready_for_review'},request=httpx.Request('POST',url))
    monkeypatch.setattr(publisher.httpx,'post',post)
    assert publisher.publish_once()
    assert not publisher.publish_once()
    url,kwargs=captured[0]
    assert url=='http://accounting.example.invalid/api/integration-review/service-intake/staff-purchases'
    assert kwargs['headers']['X-Staff-Purchase-Api-Key']==key
    assert 'X-Integration-Api-Key' not in kwargs['headers']
    assert kwargs['json']['source_app']=='operations' and kwargs['json']['financial_effect']=='reference_only' and kwargs['json']['amount']==0
    assert kwargs['follow_redirects'] is False
    db.expire_all()
    event=db.query(IntegrationEventOutbox).one()
    assert event.published_at and event.attempts==1
    # Source-envelope tampering stays local and cannot transmit broader data.
    event.published_at=None
    envelope=json.loads(event.payload_json)
    envelope['source_entity_type']='staff_purchase_stock_posting'
    event.payload_json=json.dumps(envelope);db.commit()
    assert not publisher.publish_once()
    assert len(captured)==1
    db.expire_all()
    assert event.published_at is None and 'private evidence' not in event.last_error
