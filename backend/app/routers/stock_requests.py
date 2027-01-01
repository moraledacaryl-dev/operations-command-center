"""Price-free stock requests from named Operations staff; no general SSO."""
import hmac, os
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import UUID
import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from .. import models
from ..database import get_db
from .api import require_user
from .housekeeping import _belongs
router = APIRouter(prefix='/api', tags=['stock-requests'])

KEYS=('INVENTORY_STOCK_REQUEST_ROSTER_KEY','OPERATIONS_STOCK_REQUEST_COMMAND_KEY','ROOM_USAGE_COMMAND_KEY','OPERATIONS_DELIVERY_COMMAND_KEY','INVENTORY_DELIVERY_ROSTER_KEY','INVENTORY_STAFF_PURCHASE_REVIEW_KEY','ACCOUNTING_STAFF_PURCHASE_KEY','INTEGRATION_API_KEY','SESSION_SECRET','PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY')
def secret(name):
    value=os.getenv(name,'').strip()
    if len(value)<32 or any(value==os.getenv(k,'').strip() for k in KEYS if k!=name):
        raise HTTPException(503,'Stock requests are not configured')
    return value

def eligible(db,user):
    if not user or not user.is_active or user.must_change_password or str(user.role).lower() not in {'staff','lead','supervisor'}: return None
    departments=[name for name in ('Front Desk','Housekeeping') if _belongs(db,user,name)]
    if not departments:return None
    return {'operations_user_id':user.id,'display_name':user.name,'departments':departments}

def require_staff(user=Depends(require_user), db:Session=Depends(get_db),
                  x_stock_request_actor:int|None=Header(default=None)):
    # Inventory keys retries by actor + reference. Check before eligibility so
    # a switched account cannot cause a stale tab to discard its pending key.
    if x_stock_request_actor != user.id:
        raise HTTPException(409,'Sign-in changed. Reload stock requests before continuing.')
    actor=eligible(db,user)
    if not actor:raise HTTPException(403,'Stock requests require an eligible personal staff account')
    return actor

def roster_auth(x_integration_api_key:str|None=Header(default=None)):
    if not hmac.compare_digest(secret('INVENTORY_STOCK_REQUEST_ROSTER_KEY'),x_integration_api_key or ''):raise HTTPException(401,'Invalid stock request roster credential')

@router.post('/integrations/stock-request-staff/roster')
def roster(_=Depends(roster_auth),db:Session=Depends(get_db)):
    return [x for user in db.query(models.User).filter_by(is_active=True).order_by(models.User.id) if (x:=eligible(db,user))]

@router.post('/integrations/stock-request-staff/{actor_id}/verify')
def verify(actor_id:int,_=Depends(roster_auth),db:Session=Depends(get_db)):
    actor=eligible(db,db.get(models.User,actor_id))
    if not actor:raise HTTPException(403,'Staff account no longer eligible')
    return actor

class RequestInput(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    location_id:UUID
    item_id:UUID
    quantity:Decimal=Field(gt=0,max_digits=18,decimal_places=4,allow_inf_nan=False)
    note:str=Field(default='',max_length=300)
    client_reference:UUID
    grant_revision:int=Field(gt=0)

def inventory_call(path,payload):
    base=os.getenv('INVENTORY_STOCK_REQUEST_URL','').rstrip('/')
    try:u=urlsplit(base);port=u.port
    except ValueError:raise HTTPException(503,'Stock requests are not configured')
    if u.scheme!='http' or u.hostname not in {'127.0.0.1','::1','localhost'} or not port or u.username or u.password or u.path or u.query or u.fragment:raise HTTPException(503,'Stock requests are not configured')
    try:
        with httpx.Client(timeout=8,trust_env=False,follow_redirects=False) as c:
            r=c.post(base+'/api/v1/integrations/stock-requests/'+path,json=payload,headers={'X-Integration-Token':secret('OPERATIONS_STOCK_REQUEST_COMMAND_KEY')})
        if r.status_code in (401,403,404):raise HTTPException(403,'Ask your manager to assign your supply store')
        if r.status_code in (409,422):raise HTTPException(r.status_code,'Check your request and store; never submit the same request twice')
        r.raise_for_status();return r.json()
    except (httpx.HTTPError, ValueError):raise HTTPException(503,'Stock requests unavailable; retry the same request')

def catalog_view(data):
    return {'locations':[{k:x[k] for k in ('id','name','grant_revision')} for x in data['locations']], 'location_id':data['location_id'], 'items':[{k:x[k] for k in ('id','name','unit','precision')} for x in data['items']]}
def request_view(data):
    return {**{k:data[k] for k in ('id','reference','status','location_id','location_name','note')},'lines':[{k:x[k] for k in ('item_id','item_name','unit','quantity')} for x in data['lines']]}
@router.get('/stock-requests/access')
def access(user=Depends(require_user),db:Session=Depends(get_db)):
    # Navigation-only capability probe. Default-disabled or unassigned is ordinary;
    # actual catalog/submit routes still reject missing config/auth and transport errors.
    actor=eligible(db,user)
    if not actor:return {'enabled':False}
    try:
        data=inventory_call('catalog',{'operations_user_id':actor['operations_user_id'],'location_id':None})
        return {'enabled':bool(catalog_view(data)['locations'])}
    except (HTTPException,KeyError,TypeError):return {'enabled':False}
@router.get('/stock-requests/catalog')
def catalog(location_id:UUID|None=None,actor=Depends(require_staff)):
    data=inventory_call('catalog',{'operations_user_id':actor['operations_user_id'],'location_id':str(location_id) if location_id else None})
    try:return catalog_view(data)
    except (TypeError,KeyError):raise HTTPException(503,'Stock request details unavailable')
@router.get('/stock-requests')
def history(actor=Depends(require_staff)):
    try:return [request_view(x) for x in inventory_call('history',{'operations_user_id':actor['operations_user_id']})]
    except (TypeError,KeyError):raise HTTPException(503,'Stock request history unavailable')
@router.post('/stock-requests',status_code=201)
def submit(p:RequestInput,actor=Depends(require_staff)):
    try:return request_view(inventory_call('submit',{'operations_user_id':actor['operations_user_id'],**p.model_dump(mode='json')}))
    except (TypeError,KeyError):raise HTTPException(503,'Request confirmation unavailable; retry unchanged')
