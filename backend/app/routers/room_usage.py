"""Optional room consumables draft: explicit different lead review, independent of cleaning."""
import json
import os
from typing import Annotated
from decimal import Decimal
import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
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
    quantity:Annotated[Decimal, Field(gt=0,max_digits=18,decimal_places=4,allow_inf_nan=False)]
class Actual(BaseModel):
    model_config=ConfigDict(extra="forbid")
    lines:Annotated[list[Line],Field(min_length=1,max_length=40)]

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
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503,"Room supplies are unavailable. Retry the same record; never enter it twice.")

def view(draft):
    if not draft:
        return {"status":"Not recorded","lines":[]}
    return {"status":draft.status,"lines":json.loads(draft.lines_json),"submitted_by_id":draft.submitted_by_id,
            "submitted_by_name":draft.submitted_by_name,"approved_by_name":draft.approved_by_name}

@router.get("/turnovers/{turnover_id}/supplies")
def status(turnover_id:int,user=Depends(require_user),db:Session=Depends(get_db)):
    active(user,db);turnover=_row(db,turnover_id)
    d=db.get(models.RoomUsageDraft,turnover.id)
    data=upstream("catalog")
    return {**view(d),"catalog":data,"can_record":turnover.started_by_id==user.id and turnover.status in ("Cleaning","For inspection","Cleared","Needs rework") and (not d or d.status=="Draft"),
            "can_approve":bool(d and d.submitted_by_id!=user.id and _inspector(db,user) and d.status in ("Draft","Posting"))}

@router.put("/turnovers/{turnover_id}/supplies")
def draft(turnover_id:int,p:Actual,user=Depends(require_user),db:Session=Depends(get_db)):
    active(user,db)
    t=db.query(models.RoomTurnover).filter_by(id=turnover_id).with_for_update().first()
    _require(bool(t and t.started_by_id==user.id and t.status in ("Cleaning","For inspection","Cleared","Needs rework")))
    ids={i["id"] for i in upstream("catalog")["items"]}
    if len({i.item_id for i in p.lines})!=len(p.lines) or any(i.item_id not in ids for i in p.lines):
        raise HTTPException(422,"Choose unique approved consumables")
    d=db.get(models.RoomUsageDraft,t.id)
    if d and (d.status!="Draft" or d.submitted_by_id!=user.id):
        raise HTTPException(409,"Usage is already under review or posted; ask your lead to reconcile")
    if not d:
        d=models.RoomUsageDraft(turnover_id=t.id,submitted_by_id=user.id,submitted_by_name=user.name,status="Draft")
        db.add(d)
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
    _require(d.submitted_by_id!=user.id)
    if d.status=="Posted":return view(d)
    # Freeze quantity, named submitter and approving lead before contacting Inventory.
    # A lost response is retried with the exact immutable original approval.
    if d.status=="Draft":
        d.status="Posting";d.approved_by_id=user.id;d.approved_by_name=user.name
        db.commit()
    if d.status!="Posting":raise HTTPException(409,"Supplies require reconciliation")
    payload={"turnover_id":t.id,"room_id":t.room_area_id,"service_date":t.service_date,"cycle":t.cycle,
             "operations_user_id":d.submitted_by_id,"operations_user_name":d.submitted_by_name,
             "approved_by_id":d.approved_by_id,"approved_by_name":d.approved_by_name,
             "lines":json.loads(d.lines_json)}
    result=upstream("issue",payload)
    if result.get("status")!="recorded" or not isinstance(result.get("record_id"),str):
        raise HTTPException(503,"Inventory receipt unavailable; retry the same approval")
    d.status="Posted";d.inventory_record_id=result["record_id"];db.commit()
    return view(d)
