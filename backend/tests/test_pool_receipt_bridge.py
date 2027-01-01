from datetime import date,datetime,timedelta,timezone
import copy
from uuid import uuid4
import pytest
from app.services import pool_admissions as domain
from app.services import pool_receipts_bridge as bridge
from test_pool_admission_http import pilot,login,write,payload,owner,current,START,CLOSE,KEY,PATH,workspace,ORIGIN

MAPPING='a'*64
WINDOW=domain.Window(KEY,date(2026,11,3),START,CLOSE,CLOSE+timedelta(hours=1))

def source():
    rid='accounting:pool-receipt:41'
    return {'source':'accounting_admission_receipts','window_key':KEY,'starts_at':START.isoformat(),
            'ends_at':CLOSE.isoformat(),'fetched_at':CLOSE.isoformat(),'mapping_revision':MAPPING,'complete':True,
            'receipts':[{'receipt_id':rid,'lines':[{'line_id':rid+':adult','category':'chargeable_adult','quantity':3,'unused_refunded':0}],
                         'gross_centavos':45000,'discount_centavos':0,'cash_received':45000,'online_received':0,
                         'cash_refunded':0,'online_refunded':0,'status':'settled'}]}

def configure(monkeypatch):
    env={'RECEPTION_ACCOUNTING_POOL_RECEIPTS_ENABLED':'true','RECEPTION_ACCOUNTING_POOL_RECEIPTS_OWNER_IDS':'6',
         'RECEPTION_ACCOUNTING_POOL_RECEIPTS_URL':bridge.PATH,'RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY':'fixture-pool-credential-example-1234567890',
         'RECEPTION_ACCOUNTING_POOL_MAPPING_REVISION':MAPPING,'RECEPTION_ACCOUNTING_POOL_RECEIPTS_WINDOW_SLUG':'day'}
    for k,v in env.items():monkeypatch.setenv(k,v)
    monkeypatch.setattr(bridge,'utc_now',lambda:CLOSE)


def test_exact_protected_source_only_after_independent_owner_review(pilot,monkeypatch):
    client,_,now=pilot;configure(monkeypatch)
    calls=[]
    def fake(url,key):
        calls.append((url,key));return source()
    monkeypatch.setattr(bridge,'_fetch',fake)
    login(client,5);assert write(client,payload(5,0,delta=5)).status_code==200
    login(client,1);assert write(client,payload(1,0,delta=3)).status_code==200
    now[0]=CLOSE
    assert write(client,payload(1,1,'submit',None,0)).status_code==200
    login(client,6);assert owner(client).json()['windows'][0]['payment_evidence'] is None;assert not calls
    login(client,5);assert write(client,payload(5,1,'submit',None,0)).status_code==200
    assert 'payment_evidence' not in current(client,5).text and not calls
    login(client,6);r=owner(client);assert r.status_code==200,r.text
    shown=r.json()['windows'][0]
    assert shown['register_link_allowed'] is True
    assert shown['payment_evidence']['quantities']['chargeable_adult']==3
    assert shown['security_minus_paid']['chargeable_adult']==2
    assert shown['payment_evidence']['net_cash_centavos']==45000
    assert len(calls)==1 and calls[0][0]==bridge.PATH+'/2026-11-03'
    assert shown['status'] == 'difference'
    correction = {'expected_account_id': 6, 'expected_revision': 2, 'request_id': str(uuid4()),
                  'category': 'chargeable_adult', 'delta': -2, 'reason': 'Two fictional duplicate entries verified'}
    for _ in range(2):
        result = client.post(f'{PATH}/review/{KEY}/security/corrections', headers={'Origin': ORIGIN}, json=correction)
        assert result.status_code == 200, result.text
        reviewed = result.json()
        assert reviewed['status'] == 'matched' and reviewed['security_revision'] == 3
        assert reviewed['security_original']['chargeable_adult'] == 5
        assert reviewed['security_corrected']['chargeable_adult'] == 3
        assert reviewed['payment_evidence']['net_cash_centavos'] == 45000
    monkeypatch.setenv('RECEPTION_ACCOUNTING_POOL_MAPPING_REVISION','b'*64)
    assert owner(client).json()['windows'][0]['payment_evidence'] is None
    monkeypatch.setenv('RECEPTION_ACCOUNTING_POOL_RECEIPTS_OWNER_IDS','7')
    assert owner(client).json()['windows'][0]['register_link_allowed'] is False


def test_source_off_wrong_owner_wrong_destination_stale_or_malformed(monkeypatch):
    configure(monkeypatch)
    actor=domain.Actor('6','owner:6',None,True)
    calls=[]
    monkeypatch.setattr(bridge,'_fetch',lambda *_:(calls.append(True),source())[1])
    assert bridge.fetch_snapshot(domain.Actor('5','105',domain.Side.SECURITY),WINDOW,CLOSE) is None
    assert bridge.fetch_snapshot(domain.Actor('7','owner:7',None,True),WINDOW,CLOSE) is None
    monkeypatch.setenv('RECEPTION_ACCOUNTING_POOL_RECEIPTS_URL','https://example.invalid/api/integrations/reception/pool-receipts')
    assert bridge.fetch_snapshot(actor,WINDOW,CLOSE) is None and not calls
    good=source();assert len(bridge.decode(good,WINDOW,MAPPING,CLOSE).receipts)==1
    for data in ({**good,'complete':False},{**good,'mapping_revision':'b'*64},{**good,'fetched_at':(CLOSE-timedelta(minutes=11)).isoformat()},
                 {**good,'receipts':[good['receipts'][0],good['receipts'][0]]},{**good,'bank_account':123}):
        with pytest.raises(ValueError):bridge.decode(data,WINDOW,MAPPING,CLOSE)
    for overrides in ({'cash_received':True},{'cash_received':20000,'online_received':25000},{'discount_centavos':1},{'status':'unresolved'}):
        bad=copy.deepcopy(good);bad['receipts'][0].update(overrides)
        with pytest.raises(ValueError):bridge.decode(bad,WINDOW,MAPPING,CLOSE)
    assert not bridge.decode({**good,'receipts':[]},WINDOW,MAPPING,CLOSE).receipts
    # Missing proof and verified empty are distinct. Do not synthesize zero.
    assert bridge.fetch_snapshot(actor,WINDOW,CLOSE) is None


@pytest.mark.parametrize('other',['PARENT_RESORT_OVERVIEW_CHILLER_KEY','PARENT_RESORT_OVERVIEW_ICE_CREAM_KEY','PARENT_RESORT_OVERVIEW_ROOM_REGISTRY_KEY','FUTURE_PRIVATE_TOKEN','FUTURE_INTERNAL_PASSWORD'])
def test_receipt_source_never_sends_reused_sibling_key(monkeypatch,other):
    configure(monkeypatch)
    key='Fict-PoolReceipt-M7uW8j2b6F9qCd4A'
    monkeypatch.setenv('RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY',key)
    monkeypatch.setenv(other,' '+key+' ')
    monkeypatch.setattr(bridge,'_fetch',lambda *_:pytest.fail('reused credential sent'))
    actor=domain.Actor('6','owner:6',None,True)
    assert bridge.fetch_snapshot(actor,WINDOW,CLOSE) is None
    assert not bridge.register_available(actor,WINDOW)


@pytest.mark.parametrize('weak',['A'*32,'Fict-PoolReceipt- M7uW8j2b6F9qCd4A'])
def test_receipt_source_never_sends_weak_or_whitespace_key(monkeypatch,weak):
    configure(monkeypatch)
    monkeypatch.setenv('RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY',weak)
    monkeypatch.setattr(bridge,'_fetch',lambda *_:pytest.fail('weak credential sent'))
    assert bridge.fetch_snapshot(domain.Actor('6','owner:6',None,True),WINDOW,CLOSE) is None


@pytest.mark.parametrize('shape',['collision','duplicate','nonstr','broken','oversized'])
def test_receipt_source_does_not_send_ambiguous_key_map(monkeypatch,shape):
    configure(monkeypatch)
    key='Fict-PoolReceipt-M7uW8j2b6F9qCd4A'
    monkeypatch.setenv('RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY',key)
    cases={'collision':'{"other":"'+key+'"}','duplicate':'{"other":"safe","other":"'+key+'"}',
           'nonstr':'{"other":7}','broken':'[','oversized':' '*32769}
    monkeypatch.setenv('INTEGRATION_API_KEYS_JSON',cases[shape])
    monkeypatch.setattr(bridge,'_fetch',lambda *_:pytest.fail('invalid credential map sent'))
    assert bridge.fetch_snapshot(domain.Actor('6','owner:6',None,True),WINDOW,CLOSE) is None
