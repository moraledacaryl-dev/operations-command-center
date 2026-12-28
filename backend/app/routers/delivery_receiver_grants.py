"""Foundation only: grant, revoke and verify named Reception identity; no stock command."""
import hmac
import os

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models
from ..clock import utc_now
from ..database import get_db
from .api import require_user
from .housekeeping import _belongs

router = APIRouter(prefix="/api", tags=["delivery-receiver-grants"])


class GrantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


def require_owner(user: models.User = Depends(require_user)):
    if user.must_change_password or not user.is_active or user.role != "owner":
        raise HTTPException(403, "Owner access required")
    return user


def _eligible(db: Session, user: models.User) -> bool:
    return bool(user.is_active and _belongs(db, user, "Front Desk"))


def current_receiver(db: Session, user: models.User):
    grant = db.get(models.DeliveryReceiverGrant, user.id)
    if not grant or not grant.enabled or not _eligible(db, user) or user.must_change_password:
        raise HTTPException(403, "Receive deliveries is not authorized for this account")
    return {"operations_user_id": user.id, "display_name": user.name, "grant_revision": grant.revision}


@router.get("/delivery-receiver-settings")
def list_for_owner(user=Depends(require_owner), db: Session = Depends(get_db)):
    output = []
    for target in db.query(models.User).order_by(models.User.id).all():
        grant = db.get(models.DeliveryReceiverGrant, target.id)
        if _eligible(db, target) or grant:
            output.append({"operations_user_id": target.id, "display_name": target.name,
                           "eligible": _eligible(db, target), "enabled": bool(grant and grant.enabled),
                           "ready": bool(grant and grant.enabled and _eligible(db, target) and not target.must_change_password)})
    return output


@router.put("/delivery-receiver-settings/{target_id}")
def set_grant(target_id: int, payload: GrantRequest, user=Depends(require_owner), db: Session = Depends(get_db)):
    target = db.query(models.User).filter_by(id=target_id).with_for_update().first()
    if not target:
        raise HTTPException(404, "Account not found")
    if payload.enabled and not _eligible(db, target):
        raise HTTPException(422, "Choose an active Front Desk account")
    row = db.query(models.DeliveryReceiverGrant).filter_by(user_id=target_id).with_for_update().first()
    if row and row.enabled == payload.enabled:
        return {"operations_user_id": target_id, "enabled": row.enabled, "grant_revision": row.revision}
    if row is None:
        row = models.DeliveryReceiverGrant(user_id=target_id, revision=0)
        db.add(row)
    row.enabled = payload.enabled
    row.revision += 1
    row.updated_by_id = user.id
    row.updated_at = utc_now()
    db.add(models.DeliveryReceiverGrantAudit(user_id=target_id, revision=row.revision, enabled=row.enabled,
                                            updated_by_id=user.id, updated_at=row.updated_at))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Permission changed concurrently; refresh and retry")
    return {"operations_user_id": target_id, "enabled": row.enabled, "grant_revision": row.revision}


@router.get("/delivery-receiver-me")
def my_grant(user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    return current_receiver(db, user)


def require_inventory_roster_credential(x_integration_api_key: str | None = Header(default=None)):
    expected = os.getenv("INVENTORY_DELIVERY_ROSTER_KEY", "").strip()
    if len(expected) < 32:
        raise HTTPException(503, "Inventory delivery roster credential not configured")
    if not x_integration_api_key or not hmac.compare_digest(expected, x_integration_api_key):
        raise HTTPException(401, "Invalid inventory delivery roster credential")


@router.post("/integrations/delivery-receivers/roster")
def inventory_roster(_=Depends(require_inventory_roster_credential), db: Session = Depends(get_db)):
    # POST read command because existing API GET sessions are browser-authenticated.
    # The dedicated inbound key is restricted to these narrow service endpoints.
    eligible = []
    for row in db.query(models.DeliveryReceiverGrant).filter_by(enabled=True).all():
        user = db.get(models.User, row.user_id)
        if user is not None and _eligible(db, user) and not user.must_change_password:
            eligible.append(current_receiver(db, user))
    return eligible


@router.post("/integrations/delivery-receivers/{target_id}/verify")
def verify_receiver(target_id: int, _=Depends(require_inventory_roster_credential), db: Session=Depends(get_db)):
    target = db.get(models.User, target_id)
    if not target:
        raise HTTPException(403, "Receive deliveries is not authorized for this account")
    return current_receiver(db, target)

# Native Front Desk delivery commands. Server credential never reaches browser.
from decimal import Decimal
from typing import Annotated
import httpx
from pydantic import Field, StringConstraints, model_validator

Quantity=Annotated[Decimal,Field(ge=0,max_digits=18,decimal_places=4,allow_inf_nan=False)]
class ReceiveLine(BaseModel):
    model_config=ConfigDict(extra='forbid')
    line_id:str
    accepted:Quantity
    rejected:Quantity
    rejection_reason:Annotated[str,StringConstraints(strip_whitespace=True,max_length=240)]=''
    @model_validator(mode='after')
    def validate(self):
        if self.accepted+self.rejected<=0:raise ValueError('Record positive received quantity')
        if self.rejected and not self.rejection_reason:raise ValueError('Rejection reason required')
        return self
class ReceivePayload(BaseModel):
    model_config=ConfigDict(extra='forbid')
    revision:int=Field(gt=0)
    parcel_reference:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=120)]
    idempotency_key:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=70)]
    lines:list[ReceiveLine]=Field(min_length=1,max_length=100)

def inventory_call(path,payload):
    base=os.getenv('INVENTORY_EXPECTED_DELIVERY_URL','').strip().rstrip('/')
    key=os.getenv('OPERATIONS_DELIVERY_COMMAND_KEY','').strip()
    if not base or len(key)<32:raise HTTPException(503,'Expected deliveries unavailable')
    try:
        r=httpx.post(f'{base}/api/v1/integrations/expected-deliveries/{path}',json=payload,headers={'X-Integration-Token':key},timeout=10,follow_redirects=False,trust_env=False)
        if r.status_code in (401,403,404):raise HTTPException(404,'Assigned delivery or permission no longer available')
        if r.status_code in (409,422):raise HTTPException(r.status_code,'Receipt not posted; check quantities and reference, then refresh if needed')
        r.raise_for_status();return r.json()
    except (httpx.HTTPError,ValueError):raise HTTPException(503,'Confirmation unavailable; retry the same receipt without changing its reference')

def receiver_context(db, user):
    grant = current_receiver(db, user)
    return f"{user.id}:{grant['grant_revision']}"


def require_delivery_actor(actor: str = Header(alias="X-Delivery-Actor"),
                           user: models.User = Depends(require_user), db: Session = Depends(get_db)):
    # Only a precondition. Inventory always receives the authenticated identity.
    if actor != receiver_context(db, user):
        raise HTTPException(409, "Receiver or permission changed. Reopen Expected deliveries.")
    return user


@router.get('/expected-deliveries')
def my_deliveries(user:models.User=Depends(require_user),db:Session=Depends(get_db)):
    actor = receiver_context(db, user)
    rows=inventory_call('list',{'receiver_id':user.id})
    # Defense in depth: allowlist even the trusted Inventory service response.
    try:
        return [{'receiver_context':actor, **({'cod_amount_due':d['cod_amount_due'],'cod_payment_reported':d['cod_payment_reported']} if 'cod_amount_due' in d else {}),'id':d['id'],'revision':d['revision'],'destination':d['destination'],'status':d['status'],'lines':[{k:l[k] for k in ('id','item_name','unit','expected_quantity','remaining_quantity')} for l in d['lines']]} for d in rows]
    except (KeyError,TypeError):raise HTTPException(503,'Invalid expected delivery response')

@router.post('/expected-deliveries/{delivery_id}/receipt',status_code=201)
def confirm_delivery(delivery_id:str,p:ReceivePayload,user:models.User=Depends(require_delivery_actor)):
    import uuid
    try: uuid.UUID(delivery_id)
    except ValueError:raise HTTPException(404,'Assigned delivery not found')
    r=inventory_call(f'{delivery_id}/receipt',{'receiver_id':user.id,**p.model_dump(mode='json')})
    try:return {k:r[k] for k in ('receipt_id','status','parcel_reference')}
    except (KeyError,TypeError):raise HTTPException(503,'Receipt confirmation unavailable; retry same receipt')


class CODPaymentPayload(BaseModel):
    model_config=ConfigDict(extra='forbid')
    revision:int=Field(gt=0)
    idempotency_key:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=70)]
    actual_amount:Annotated[Decimal,Field(gt=0,max_digits=18,decimal_places=4,allow_inf_nan=False)]
    evidence:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=1000)]
    payment_reference:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=180)]|None=None
    discrepancy:Annotated[str,StringConstraints(strip_whitespace=True,max_length=240)]=''

@router.post('/expected-deliveries/{delivery_id}/cod-payment',status_code=201)
def report_cod(delivery_id:str,p:CODPaymentPayload,user:models.User=Depends(require_delivery_actor)):
    import uuid
    try:uuid.UUID(delivery_id)
    except ValueError:raise HTTPException(404,'Assigned delivery not found')
    r=inventory_call(f'{delivery_id}/cod-payment',{'receiver_id':user.id,**p.model_dump(mode='json')})
    try:return {k:r[k] for k in ('status','payment_report_id')}
    except (KeyError,TypeError):raise HTTPException(503,'Payment report confirmation unavailable; retry same report')

from typing import Literal
class StaffPurchasePayload(BaseModel):
    model_config=ConfigDict(extra='forbid')
    item_description:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=1000)]
    actual_amount:Annotated[Decimal,Field(gt=0,max_digits=18,decimal_places=2,allow_inf_nan=False)]
    paid:StrictBool
    receipt_reference:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=1000)]
    supplier_name:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=180)]|None=None
    payment_reference:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=180)]|None=None
    client_reference:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=80)]
    @model_validator(mode='after')
    def unpaid_supplier(self):
        if not self.paid and not self.supplier_name:raise ValueError('Supplier name required for unpaid purchase')
        if not self.paid and self.payment_reference:raise ValueError('Unpaid purchase cannot have payment reference')
        return self
class StaffPurchaseReview(BaseModel):
    model_config=ConfigDict(extra='forbid')
    decision:Literal['approved_for_followup','rejected']
    note:Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=1000)]

def purchase_view(row):
    return {k:getattr(row,k) for k in ('id','submitted_by_id','item_description','actual_amount','paid','receipt_reference','supplier_name','payment_reference','status','review_note','created_at','reviewed_at')}

def staff_account(user:models.User=Depends(require_user)):
    if not user.is_active or user.must_change_password:raise HTTPException(403,'Active personal account required')
    return user

@router.get('/staff-supply-purchases')
def purchases(user=Depends(staff_account),db:Session=Depends(get_db)):
    query=db.query(models.StaffSupplyPurchase)
    if user.role!='owner':query=query.filter_by(submitted_by_id=user.id)
    return [purchase_view(r) for r in query.order_by(models.StaffSupplyPurchase.id.desc()).all()]

@router.post('/staff-supply-purchases',status_code=201)
def submit_purchase(p:StaffPurchasePayload,user=Depends(staff_account),db:Session=Depends(get_db)):
    existing=db.query(models.StaffSupplyPurchase).filter_by(submitted_by_id=user.id,client_reference=p.client_reference).first()
    if existing:
        if (existing.item_description,Decimal(existing.actual_amount),existing.paid,existing.receipt_reference,existing.supplier_name,existing.payment_reference)!=(p.item_description,p.actual_amount,p.paid,p.receipt_reference,p.supplier_name,p.payment_reference):raise HTTPException(409,'Submission reference already used')
        return purchase_view(existing)
    try:
        row=models.StaffSupplyPurchase(submitted_by_id=user.id,item_description=p.item_description,actual_amount=str(p.actual_amount),paid=p.paid,receipt_reference=p.receipt_reference,supplier_name=p.supplier_name,payment_reference=p.payment_reference,client_reference=p.client_reference,status='pending_review');db.add(row);db.commit();return purchase_view(row)
    except IntegrityError:db.rollback();raise HTTPException(409,'Purchase submission changed; retry the same reference')

@router.post('/staff-supply-purchases/{purchase_id}/review')
def review_purchase(purchase_id:int,p:StaffPurchaseReview,user=Depends(require_owner),db:Session=Depends(get_db)):
    row=db.query(models.StaffSupplyPurchase).filter_by(id=purchase_id).with_for_update().first()
    if not row:raise HTTPException(404,'Purchase not found')
    if row.status!='pending_review':raise HTTPException(409,'Purchase already reviewed')
    # Review does NOT post stock or issue a reimbursement/payment. Owner must follow up.
    row.status=p.decision;row.review_note=p.note;row.reviewer_id=user.id;row.reviewed_at=utc_now()
    if p.decision=='approved_for_followup':
        from ..foundation_models import IntegrationEventOutbox
        import json
        submitter=db.get(models.User,row.submitted_by_id)
        key=f'staff-supply-purchase:{row.id}:owner-approved'
        status='pending_staff_reimbursement_review' if row.paid else 'pending_supplier_outstanding_review'
        data={'staff_purchase_id':str(row.id),'submitted_by_operations_user_id':row.submitted_by_id,'submitted_by_name':submitter.name,'reviewed_by_owner_id':user.id,'reviewed_by_owner_name':user.name,'reviewed_at':row.reviewed_at.isoformat(),'paid':row.paid,'actual_amount':row.actual_amount,'supplier_name':row.supplier_name,'receipt_reference':row.receipt_reference,'item_description':row.item_description,'payment_reference':row.payment_reference,'owner_review_note':p.note,'currency':'PHP','reconciliation_status':status}
        envelope={'source_app':'operations','source_event_id':key,'source_entity_type':'staff_supply_purchase','source_entity_id':str(row.id),'source_revision':1,'financial_effect':'reference_only','amount':0,'currency':'PHP','proposed_account_id':None,'proposed_journal':None,'proposed_links':{'target_type':'staff_supply_purchase','target_id':str(row.id),'payment_review_status':status,'actual_amount':row.actual_amount},'payload':{'event_type':'procurement.staff_purchase.owner_reviewed','aggregate_type':'staff_supply_purchase','aggregate_id':str(row.id),'data':data},'idempotency_key':key,'correlation_id':key}
        db.add(IntegrationEventOutbox(target_app='accounting',event_type='procurement.staff_purchase.owner_reviewed',aggregate_type='staff_supply_purchase',aggregate_id=str(row.id),payload_json=json.dumps(envelope,separators=(',',':'))))
    db.commit();return purchase_view(row)

# Private server-to-server source records for owner stock reconciliation only.
# Separate key from Reception authorization; no purchaser details exposed to receiving.
def require_staff_purchase_review_key(x_integration_api_key:str|None=Header(default=None)):
    expected=os.getenv('INVENTORY_STAFF_PURCHASE_REVIEW_KEY','').strip()
    if len(expected)<32:raise HTTPException(503,'Staff purchase review service unavailable')
    if not x_integration_api_key or not hmac.compare_digest(expected,x_integration_api_key):raise HTTPException(401,'Invalid staff purchase review credential')

def approved_purchase_source(db,row):
    if row.status!='approved_for_followup' or not row.reviewed_at or not row.reviewer_id:raise HTTPException(409,'Staff purchase requires owner approval')
    submitter=db.get(models.User,row.submitted_by_id); reviewer=db.get(models.User,row.reviewer_id)
    if not submitter or not reviewer:raise HTTPException(409,'Staff purchase requires owner approval')
    return {**purchase_view(row),'submitted_by_name':submitter.name,'reviewed_by_owner_id':reviewer.id,'reviewed_by_owner_name':reviewer.name,'source_event_id':f'staff-supply-purchase:{row.id}:owner-approved','currency':'PHP'}

@router.post('/integrations/staff-supply-purchase-review/list')
def approved_staff_purchase_list(_=Depends(require_staff_purchase_review_key),db:Session=Depends(get_db)):
    rows=db.query(models.StaffSupplyPurchase).filter_by(status='approved_for_followup').order_by(models.StaffSupplyPurchase.id.desc()).limit(200).all()
    return [approved_purchase_source(db,r) for r in rows]

@router.post('/integrations/staff-supply-purchase-review/{purchase_id}/verify')
def verify_approved_staff_purchase(purchase_id:int,_=Depends(require_staff_purchase_review_key),db:Session=Depends(get_db)):
    row=db.get(models.StaffSupplyPurchase,purchase_id)
    if not row:raise HTTPException(404,'Purchase not found')
    return approved_purchase_source(db,row)
