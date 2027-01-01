"""Service-only canonical Reception identity proof for stock request continuation."""
import os
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from .. import models
from ..database import get_db
from ..services.reception_source_identity import SCOPE_ENV, canonical_staff_id, verified_employee_scope
from .stock_requests import eligible, roster_auth, require_staff, inventory_call, request_view

router = APIRouter(prefix='/api', tags=['stock-requests'])


@router.post('/integrations/stock-request-staff/{actor_id}/canonical-verify')
def canonical_verify(actor_id: int, _=Depends(roster_auth), db: Session=Depends(get_db)):
    """Only expose an already-reviewed identity over the existing scoped roster channel.

    Do not fall back to a legacy external identity, a display name, or an account ID.
    Existing roster and verify contracts are unchanged.
    """
    actor = eligible(db, db.get(models.User, actor_id))
    if not actor or 'Front Desk' not in actor['departments']:
        raise HTTPException(403, 'Staff account no longer eligible')
    pinned = verified_employee_scope(os.getenv(SCOPE_ENV)).get(str(actor_id))
    if not pinned or canonical_staff_id(db, actor_id) != pinned:
        raise HTTPException(403, 'Reviewed Staff identity required')
    return {**actor, 'source_staff_id': int(pinned)}

@router.get('/stock-requests/resume-link')
def resume_link(client_reference: UUID, actor=Depends(require_staff), db: Session=Depends(get_db)):
    """A private continuation link, never a new request or a sign-in credential."""
    if os.getenv('OPERATIONS_STOCK_REQUEST_RESUME_LINK_ENABLED') != 'true':
        raise HTTPException(404, 'Stock request continuation is not enabled')
    actor_id = actor['operations_user_id']
    pinned = verified_employee_scope(os.getenv(SCOPE_ENV)).get(str(actor_id))
    if 'Front Desk' not in actor['departments'] or not pinned or canonical_staff_id(db, actor_id) != pinned:
        raise HTTPException(403, 'Reviewed Staff identity required')
    # Use the fixed deployed Inventory origin, not a caller-supplied URL.
    return {'url': f'https://inventory.hiddenoasis.app/stock-requests/resume?ref={client_reference}'}


@router.get('/stock-requests/resume-native')
def resume_native(request_id: UUID, actor=Depends(require_staff), db: Session=Depends(get_db)):
    if os.getenv('OPERATIONS_NATIVE_STOCK_REQUEST_RESUME_ENABLED') != 'true':
        raise HTTPException(404, 'Stock request continuation is not enabled')
    actor_id = actor['operations_user_id']
    pinned = verified_employee_scope(os.getenv(SCOPE_ENV)).get(str(actor_id))
    if 'Front Desk' not in actor['departments'] or not pinned or canonical_staff_id(db, actor_id) != pinned:
        raise HTTPException(403, 'Reviewed Staff identity required')
    try:
        data = inventory_call('resume-native', {'operations_user_id': actor_id, 'request_id': str(request_id)})
        result = request_view(data)
        if result['id'] != str(request_id) or result['reference'] != f'PR-SR-{request_id}':
            raise ValueError('Invalid original receipt')
        return result
    except (TypeError, KeyError, ValueError):
        raise HTTPException(503, 'Original request details unavailable. Do not create another request.')
