"""Manual/scheduled dedicated private Accounting delivery worker. Does not make payments.
Configure ACCOUNTING_STAFF_PURCHASE_URL and ACCOUNTING_STAFF_PURCHASE_KEY server-side.
Accounting acceptance is transport confirmation only. Retry with identical envelope/key.
"""
import json, os
import httpx
from app.database import SessionLocal
from app.foundation_models import IntegrationEventOutbox
from app.clock import utc_now


def publish_once():
    base=os.getenv('ACCOUNTING_STAFF_PURCHASE_URL','').rstrip('/')
    key=os.getenv('ACCOUNTING_STAFF_PURCHASE_KEY','').strip()
    if not base or len(key)<32:raise RuntimeError('Accounting staff-purchase credential unavailable')
    with SessionLocal() as db:
        event=db.query(IntegrationEventOutbox).filter_by(target_app='accounting',event_type='procurement.staff_purchase.owner_reviewed',published_at=None).order_by(IntegrationEventOutbox.id).with_for_update(skip_locked=True).first()
        if not event:return False
        event.attempts+=1
        try:
            envelope=json.loads(event.payload_json)
            if (envelope.get('source_app')!='operations' or envelope.get('source_entity_type')!='staff_supply_purchase'
                or (envelope.get('payload') or {}).get('event_type')!='procurement.staff_purchase.owner_reviewed'
                or envelope.get('financial_effect')!='reference_only' or envelope.get('amount')!=0
                or envelope.get('proposed_account_id') is not None or envelope.get('proposed_journal') is not None):raise ValueError('Unexpected envelope')
            r=httpx.post(f'{base}/api/integration-review/service-intake/staff-purchases',headers={'X-Staff-Purchase-Api-Key':key,'Idempotency-Key':envelope['idempotency_key']},json=envelope,timeout=15,follow_redirects=False,trust_env=False)
            r.raise_for_status();data=r.json()
            if data.get('status') not in ('ready_for_review','accepted','rejected'):raise ValueError('Intake did not accept review')
            event.published_at=utc_now();event.last_error=None
        except (httpx.HTTPError,ValueError,KeyError,AttributeError):
            # Do not log response/payload that could contain private financial evidence.
            event.last_error='Accounting intake unavailable or review not accepted'
        db.commit();return bool(event.published_at)

if __name__=='__main__':
    while publish_once():pass
