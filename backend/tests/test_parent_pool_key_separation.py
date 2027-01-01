"""The new aggregate credential cannot authorize existing private adapters."""
import json
import pytest
from fastapi import HTTPException
from app.services import parent_pool_payments as pool, parent_room_registry as room
from app.services import pool_receipts_bridge as bridge, reception_accounting as cash
from app.services import reception_status as status, reception_breakfast_pending as breakfast
from app.services.pool_admissions import Actor
from app.routers import stock_requests, integrations_v2

KEY="Fict-Parent-Key-Kd69BZ5rVLq7HwAT38"
PARENT="PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY"

@pytest.mark.parametrize("other", ["PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_KEY","ACCOUNTING_POOL_RECEIPTS_KEY",
    "RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY","RECEPTION_ACCOUNTING_CASH_KEY","RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY",
    "RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_KEY","RECEPTION_POS_SUMMARY_KEY","RECEPTION_STAFFING_KEY",
    "OPERATIONS_STOCK_REQUEST_COMMAND_KEY","ACCOUNTING_STAFF_PURCHASE_KEY",
    "PARENT_RESORT_OVERVIEW_CHILLER_KEY","PARENT_RESORT_OVERVIEW_ICE_CREAM_KEY","FUTURE_PRIVATE_SOURCE_KEY"])
def test_parent_adapter_never_fetches_reused_key(monkeypatch,other):
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_SOURCE_ENABLED","true")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_PROPERTY_ID","253718")
    monkeypatch.setenv(PARENT,KEY)
    monkeypatch.setenv(other," "+KEY+" ")
    monkeypatch.setattr(pool,"_fetch",lambda *_: pytest.fail("reused credential sent"))
    assert pool.parent_pool_payments() is None

def test_reciprocal_legacy_guard_collisions(monkeypatch):
    config={"PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_ENABLED":"true","PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_PROPERTY_ID":"253718",
            "PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_KEY":KEY,"RECEPTION_ACCOUNTING_POOL_RECEIPTS_ENABLED":"true",
            "RECEPTION_ACCOUNTING_POOL_RECEIPTS_OWNER_IDS":"1","RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY":KEY,
            "RECEPTION_ACCOUNTING_POOL_RECEIPTS_URL":bridge.PATH,"RECEPTION_ACCOUNTING_POOL_MAPPING_REVISION":"a"*64,
            "RECEPTION_ACCOUNTING_CASH_ENABLED":"true","RECEPTION_ACCOUNTING_CASH_USER_IDS":"1","RECEPTION_ACCOUNTING_CASH_KEY":KEY,
            "RECEPTION_ACCOUNTING_CASH_URL":"http://127.0.0.1:8000/api/integrations/reception/daily-cash",
            "RECEPTION_POS_SUMMARY_ENABLED":"true","RECEPTION_POS_SUMMARY_USER_IDS":"1","RECEPTION_POS_SUMMARY_KEY":KEY,
            "RECEPTION_POS_SUMMARY_URL":"http://127.0.0.1:8000"+breakfast.POS_SUMMARY_PATH,
            "RECEPTION_BREAKFAST_PLANS_ENABLED":"true","RECEPTION_BREAKFAST_PLANS_USER_IDS":"1",
            "OPERATIONS_STOCK_REQUEST_COMMAND_KEY":KEY}
    for n,v in config.items(): monkeypatch.setenv(n,v)
    monkeypatch.setenv(PARENT,KEY)
    monkeypatch.setattr(room,"_fetch",lambda *_: pytest.fail("legacy source received parent key"))
    assert room.parent_room_registry() is None
    assert bridge._source(Actor("1","1",None,True)) is None
    assert cash._authorized_source(1,"RECEPTION_ACCOUNTING_CASH","/api/integrations/reception/daily-cash") is None
    assert status._configured("RECEPTION_POS_SUMMARY",1,breakfast.POS_SUMMARY_PATH) is None
    assert breakfast._configured(1) is None
    with pytest.raises(HTTPException) as e: stock_requests.secret("OPERATIONS_STOCK_REQUEST_COMMAND_KEY")
    assert e.value.status_code==503
    source=next(iter(integrations_v2.SOURCE_EVENT_TYPES))
    monkeypatch.setenv("INTEGRATION_API_KEYS_JSON",json.dumps({source:KEY}))
    with pytest.raises(HTTPException) as e: integrations_v2._source_keys()
    assert e.value.status_code==503

def test_parent_adapter_rejects_source_specific_integration_key(monkeypatch):
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_SOURCE_ENABLED","true")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_PROPERTY_ID","253718")
    monkeypatch.setenv(PARENT,KEY)
    monkeypatch.setenv("INTEGRATION_API_KEYS_JSON",json.dumps({"hidden_oasis_staff_payroll":KEY}))
    monkeypatch.setattr(pool,"_fetch",lambda *_: pytest.fail("integration credential sent"))
    assert pool.parent_pool_payments() is None


@pytest.mark.parametrize('raw',['{"x":"a","x":"b"}','{"other":7}','[',' '*32769])
def test_parent_adapter_rejects_invalid_key_matrix(monkeypatch,raw):
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_SOURCE_ENABLED","true")
    monkeypatch.setenv("PARENT_RESORT_OVERVIEW_POOL_PAYMENT_PROPERTY_ID","253718")
    monkeypatch.setenv(PARENT,KEY)
    monkeypatch.setenv("INTEGRATION_API_KEYS_JSON",raw)
    monkeypatch.setattr(pool,"_fetch",lambda *_:pytest.fail('invalid credential matrix sent'))
    assert pool.parent_pool_payments() is None
