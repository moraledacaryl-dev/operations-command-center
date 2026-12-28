"""Named worker confirmation, with legacy draft support, independent of cleaning."""
import json
import os
from uuid import UUID
from typing import Annotated, Literal
from decimal import Decimal
import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .. import models
from ..database import get_db
from .api import require_user
from .housekeeping import _house, _inspector, _row, _require

router=APIRouter(prefix="/api/housekeeping",tags=["room-usage"])

class Line(BaseModel):
    model_config=ConfigDict(extra="forbid")
    item_id:str
    lot_id:str|None=None
    quantity:Annotated[Decimal, Field(gt=0,max_digits=18,decimal_places=4,allow_inf_nan=False)]
class Actual(BaseModel):
    model_config=ConfigDict(extra="forbid")
    lines:Annotated[list[Line],Field(min_length=1,max_length=40)]
class Supplement(Actual):
    mode:Literal["additional","return"]
    expected_previous_revision:Annotated[int,Field(ge=1)]
    reason:Annotated[str,StringConstraints(strip_whitespace=True,min_length=5,max_length=300)]

def active(user,db):
    _require(user.is_active and not user.must_change_password and _house(db,user))

def upstream(path,payload=None):
    base=os.getenv("ROOM_USAGE_INVENTORY_URL","").rstrip("/")
    secret=os.getenv("ROOM_USAGE_COMMAND_KEY","")
    if not base or len(secret)<32:
        raise HTTPException(503,"Room supplies are not configured")
    try:
        with httpx.Client(timeout=10,trust_env=False) as client:
            response=client.post(base+"/api/v1/integrations/room-usage/"+path,
                                 headers={"X-Integration-API-Key":secret},json=payload)
        if response.status_code==409:
            detail=response.json().get("detail","")
            if detail.startswith("Lot-tracked supplies require the verified lot"):
                raise HTTPException(409,"Lot-tracked supplies require the verified lot. Ask your manager to reconcile. No stock was deducted.")
            raise HTTPException(409,"Supplies require manager reconciliation; do not submit again.")
        if response.status_code==422:
            raise HTTPException(409,"Check the unit and lot with a manager before retrying this report.")
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503,"Room supplies are unavailable. Retry the same record; never enter it twice.")

def finish_issue(db, record, payload):
    """Keep the committed Posting request retryable until Inventory returns a stock document."""
    receipt = upstream("issue", payload)
    reference = receipt.get("record_id") if isinstance(receipt, dict) else None
    try:
        document = UUID(reference) if isinstance(reference, str) else None
    except ValueError:
        document = None
    if (not document or document.version != 4 or str(document) != reference
            or receipt.get("status") != "recorded"):
        raise HTTPException(503, "Inventory receipt unavailable. Retry the same report.")

    for model in (models.RoomUsageDraft, models.RoomUsageRevision):
        linked = db.query(model).filter_by(inventory_record_id=reference).first()
        if linked is not None and linked is not record:
            raise HTTPException(409, "Inventory receipt already linked. Ask a manager to check this report.")
    record.inventory_record_id = reference
    record.status = "Posted"
    db.commit()
    return view(record)


def view(draft):
    if not draft:
        return {"status":"Not recorded","lines":[]}
    return {"configuration_revision":draft.configuration_revision,"worker_confirmed":draft.approved_by_role=="housekeeper","status":draft.status,"lines":json.loads(draft.lines_json),"revision":getattr(draft,"revision",1),"mode":getattr(draft,"mode","initial"),"reason":getattr(draft,"reason",""),"submitted_by_id":draft.submitted_by_id,
            "submitted_by_name":draft.submitted_by_name,"approved_by_name":draft.approved_by_name}

@router.get("/turnovers/{turnover_id}/supplies")
def status(turnover_id:int,user=Depends(require_user),db:Session=Depends(get_db)):
    active(user,db);turnover=_row(db,turnover_id)
    d=db.get(models.RoomUsageDraft,turnover.id)
    data=upstream("catalog")
    revisions=db.query(models.RoomUsageRevision).filter_by(turnover_id=turnover.id).order_by(models.RoomUsageRevision.revision).all()
    last=revisions[-1] if revisions else None
    pending=last or d
    retry=bool(pending and pending.status=="Posting" and pending.approved_by_role=="housekeeper" and pending.submitted_by_id==user.id)
    return {"can_retry":retry,**view(d),"catalog":data,"revisions":[view(r) for r in revisions],"can_supplement":bool(d and d.status=="Posted" and (not last or last.status=="Posted") and turnover.started_by_id==user.id),"supplement_can_approve":bool(last and last.approved_by_role!="housekeeper" and last.status in ("Draft","Posting") and last.submitted_by_id!=user.id and _inspector(db,user) and (last.mode!="return" or user.role=="owner")),"can_record":turnover.started_by_id==user.id and turnover.status in ("Cleaning","For inspection","Cleared","Needs rework") and (not d or d.status=="Draft"),
            "can_approve":bool(d and d.approved_by_role!="housekeeper" and d.submitted_by_id!=user.id and _inspector(db,user) and d.status in ("Draft","Posting"))}

@router.put("/turnovers/{turnover_id}/supplies")
def draft(turnover_id:int,p:Actual,user=Depends(require_user),db:Session=Depends(get_db)):
    active(user,db)
    t=db.query(models.RoomTurnover).filter_by(id=turnover_id).with_for_update().first()
    _require(bool(t and t.started_by_id==user.id and t.status in ("Cleaning","For inspection","Cleared","Needs rework")))
    catalog=upstream("catalog")
    ids={i["id"] for i in catalog["items"]}
    if len({i.item_id for i in p.lines})!=len(p.lines) or any(i.item_id not in ids for i in p.lines):
        raise HTTPException(422,"Choose unique approved consumables")
    d=db.get(models.RoomUsageDraft,t.id)
    if d and (d.status!="Draft" or d.submitted_by_id!=user.id):
        raise HTTPException(409,"Usage is already under review or posted; ask your lead to reconcile")
    if not d:
        d=models.RoomUsageDraft(turnover_id=t.id,submitted_by_id=user.id,submitted_by_name=user.name,status="Draft")
        db.add(d)
    d.configuration_revision=catalog["configuration_revision"]
    d.lines_json=json.dumps([i.model_dump(mode="json") for i in p.lines],separators=(",",":"))
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,"Room supply record changed; refresh.")
    return view(d)

@router.post("/turnovers/{turnover_id}/supplies/approve")
def approve(turnover_id:int,user=Depends(require_user),db:Session=Depends(get_db)):
    active(user,db);_require(_inspector(db,user))
    t=db.query(models.RoomTurnover).filter_by(id=turnover_id).with_for_update().first()
    d=db.get(models.RoomUsageDraft,turnover_id)
    if not t or not d:raise HTTPException(404,"Room supply record not found")
    _require(d.approved_by_role!="housekeeper" and d.submitted_by_id!=user.id)
    if d.status=="Posted":return view(d)
    # Freeze quantity, named submitter and approving lead before contacting Inventory.
    # A lost response is retried with the exact immutable original approval.
    if d.status=="Draft":
        if d.configuration_revision!=upstream("catalog")["configuration_revision"]:
            raise HTTPException(409,"Owner updated supplies. Cleaner must review and save again before approval.")
        d.status="Posting";d.approved_by_id=user.id;d.approved_by_name=user.name;d.approved_by_role=user.role
        db.commit()
    if d.status!="Posting":raise HTTPException(409,"Supplies require reconciliation")
    payload={"turnover_id":t.id,"room_id":t.room_area_id,"service_date":t.service_date,"cycle":t.cycle,
             "operations_user_id":d.submitted_by_id,"operations_user_name":d.submitted_by_name,
             "approved_by_id":d.approved_by_id,"approved_by_name":d.approved_by_name,"approved_by_role":d.approved_by_role,
             "configuration_revision":d.configuration_revision,
             "lines":json.loads(d.lines_json)}
    return finish_issue(db, d, payload)

@router.post("/turnovers/{turnover_id}/supplies/supplement")
def supplement(turnover_id:int,p:Supplement,user=Depends(require_user),db:Session=Depends(get_db)):
    active(user,db)
    t=db.query(models.RoomTurnover).filter_by(id=turnover_id).with_for_update().first()
    original=db.get(models.RoomUsageDraft,turnover_id)
    _require(bool(t and original and original.status=="Posted" and t.started_by_id==user.id))
    previous=db.query(models.RoomUsageRevision).filter_by(turnover_id=turnover_id).order_by(models.RoomUsageRevision.revision.desc()).first()
    candidate_json=json.dumps([i.model_dump(mode="json") for i in sorted(p.lines,key=lambda l:l.item_id)])
    replay=db.get(models.RoomUsageRevision,(turnover_id,p.expected_previous_revision+1))
    if replay:
        if replay.submitted_by_id==user.id and replay.mode==p.mode and replay.reason==p.reason and replay.lines_json==candidate_json:return view(replay)
        raise HTTPException(409,"Supplement revision already used; refresh")
    if p.expected_previous_revision!=(previous.revision if previous else 1) or (previous and previous.status!="Posted"):raise HTTPException(409,"Previous supplement awaits review or changed; refresh")
    catalog=upstream("catalog");ids={i["id"] for i in catalog["items"]}
    if len({i.item_id for i in p.lines})!=len(p.lines) or any(i.item_id not in ids for i in p.lines):raise HTTPException(422,"Choose unique approved consumables")
    r=models.RoomUsageRevision(turnover_id=t.id,revision=(previous.revision+1 if previous else 2),mode=p.mode,reason=p.reason,configuration_revision=catalog["configuration_revision"],submitted_by_id=user.id,submitted_by_name=user.name,lines_json=candidate_json,status="Draft")
    db.add(r)
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,"Supplement changed; refresh")
    return view(r)

@router.post("/turnovers/{turnover_id}/supplies/supplement/{revision}/approve")
def approve_supplement(turnover_id:int,revision:int,user=Depends(require_user),db:Session=Depends(get_db)):
    active(user,db);_require(_inspector(db,user))
    t=db.query(models.RoomTurnover).filter_by(id=turnover_id).with_for_update().first()
    original=db.get(models.RoomUsageDraft,turnover_id);r=db.get(models.RoomUsageRevision,(turnover_id,revision))
    if not t or not original or not r:raise HTTPException(404,"Supplement not found")
    _require(r.approved_by_role!="housekeeper" and r.submitted_by_id!=user.id and (r.mode!="return" or user.role=="owner"))
    if r.status=="Posted":return view(r)
    if r.status=="Draft":
        if r.configuration_revision!=upstream("catalog")["configuration_revision"]:raise HTTPException(409,"Calibration changed; owner must reconcile supplement before posting")
        r.status="Posting";r.approved_by_id=user.id;r.approved_by_name=user.name;r.approved_by_role=user.role;db.commit()
    payload={"turnover_id":t.id,"room_id":t.room_area_id,"service_date":t.service_date,"cycle":t.cycle,"operations_user_id":r.submitted_by_id,"operations_user_name":r.submitted_by_name,"approved_by_id":r.approved_by_id,"approved_by_name":r.approved_by_name,"approved_by_role":r.approved_by_role,"configuration_revision":r.configuration_revision,"usage_revision":r.revision,"original_record_id":original.inventory_record_id,"mode":r.mode,"reason":r.reason,"lines":json.loads(r.lines_json)}
    return finish_issue(db, r, payload)

class ConfirmLine(Line):
    unit: Annotated[str, StringConstraints(min_length=1, max_length=80)]

class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lines: Annotated[list[ConfirmLine], Field(min_length=1, max_length=40)]
    configuration_revision: Annotated[int, Field(ge=1)]
    revision: Annotated[int, Field(ge=1)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


@router.post("/turnovers/{turnover_id}/supplies/confirm")
def confirm(turnover_id:int, p:Confirmation, user=Depends(require_user), db:Session=Depends(get_db)):
    active(user,db)
    t=db.query(models.RoomTurnover).filter_by(id=turnover_id).with_for_update().first()
    _require(bool(t and t.started_by_id==user.id and t.status in ("Cleaning","For inspection","Cleared","Needs rework")))
    initial=p.revision==1
    original=db.get(models.RoomUsageDraft,t.id)
    record=original if initial else db.get(models.RoomUsageRevision,(t.id,p.revision))
    lines=[{**line.model_dump(mode="json"),"quantity":format(line.quantity.normalize(),"f")}
           for line in sorted(p.lines,key=lambda line:line.item_id)]
    serialized=json.dumps(lines,separators=(",",":"))
    if record and record.status!="Draft":
        if (record.approved_by_role!="housekeeper" or record.submitted_by_id!=user.id
                or record.configuration_revision!=p.configuration_revision or record.lines_json!=serialized
                or getattr(record,"reason","")!=p.reason):
            raise HTTPException(409,"This report changed. Reopen supplies and review its history.")
        if record.status=="Posted":
            return view(record)
        _require(record.status=="Posting")
    else:
        if record and (not initial or record.submitted_by_id!=user.id):
            raise HTTPException(409,"Review the existing amendment first.")
        if not initial:
            previous=original if p.revision==2 else db.get(models.RoomUsageRevision,(t.id,p.revision-1))
            if not original or original.status!="Posted" or not previous or previous.status!="Posted" or len(p.reason)<5:
                raise HTTPException(409,"Check the previous report and the reason for additional use.")
        elif p.reason:
            raise HTTPException(422,"Record additional usage separately.")
        catalog=upstream("catalog")
        items={item["id"]:item for item in catalog["items"]}
        if catalog["configuration_revision"]!=p.configuration_revision:
            raise HTTPException(409,"Supplies changed. Reopen and check units and quantities.")
        if len({line.item_id for line in p.lines})!=len(lines):
            raise HTTPException(422,"Enter one total per item.")
        for line in p.lines:
            item=items.get(line.item_id)
            if (not item or item["unit"]!=line.unit
                    or line.quantity.normalize().as_tuple().exponent < -item.get("precision",4)
                    or (line.lot_id not in {lot["id"] for lot in item["lots"]} if item["lot_required"] else line.lot_id is not None)):
                raise HTTPException(422,"Check the approved item, quantity, stock unit and lot.")
        if not record:
            record=(models.RoomUsageDraft(turnover_id=t.id) if initial else
                    models.RoomUsageRevision(turnover_id=t.id,revision=p.revision,mode="additional",reason=p.reason))
            db.add(record)
        record.submitted_by_id=record.approved_by_id=user.id
        record.submitted_by_name=record.approved_by_name=user.name
        record.approved_by_role="housekeeper"
        record.configuration_revision=p.configuration_revision
        record.lines_json=serialized
        record.status="Posting"
        # Persist the immutable request before crossing the service boundary.
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409,"Report already submitted. Reopen supplies.")
    payload=dict(turnover_id=t.id,room_id=t.room_area_id,service_date=t.service_date,cycle=t.cycle,
                 operations_user_id=record.submitted_by_id,operations_user_name=record.submitted_by_name,
                 approved_by_id=record.approved_by_id,approved_by_name=record.approved_by_name,
                 approved_by_role=record.approved_by_role,configuration_revision=record.configuration_revision,
                 lines=json.loads(record.lines_json))
    if not initial:
        payload.update(mode="additional",original_record_id=original.inventory_record_id,
                       usage_revision=p.revision,reason=record.reason)
    return finish_issue(db, record, payload)
