"""Owner-only direct protected Accounting Pool receipt projection.

Default off, exact local source URL, dedicated key, pinned mapping digest. No
credentials, receipt details, or source requests exposed to either count side.
"""
import json,os,re
from datetime import datetime,timedelta,timezone

import httpx

from ..clock import utc_now
from ..security import _is_placeholder
from . import pool_admissions as domain

PATH='http://127.0.0.1:8000/api/integrations/reception/pool-receipts'
MAX_BYTES=524288

def _pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('Duplicate JSON key')
        result[key]=value
    return result


def _source(actor):
    if not actor.owner or actor.side is not None or os.getenv('RECEPTION_ACCOUNTING_POOL_RECEIPTS_ENABLED')!='true':return None
    ids=os.getenv('RECEPTION_ACCOUNTING_POOL_RECEIPTS_OWNER_IDS','').split(',')
    if not ids or len(ids)>20 or len(ids)!=len(set(ids)) or any(not re.fullmatch(r'[1-9][0-9]{0,9}',x) or int(x)>2147483647 for x in ids) or actor.account_id not in ids:return None
    url=os.getenv('RECEPTION_ACCOUNTING_POOL_RECEIPTS_URL','').strip()
    key=os.getenv('RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY','').strip()
    mapping=os.getenv('RECEPTION_ACCOUNTING_POOL_MAPPING_REVISION','').strip()
    others={os.getenv(name,'').strip() for name in ('SESSION_SECRET','INTEGRATION_API_KEY','ACCOUNTING_STAFF_PURCHASE_KEY',
        'INVENTORY_STOCK_REQUEST_ROSTER_KEY','OPERATIONS_STOCK_REQUEST_COMMAND_KEY','ROOM_USAGE_COMMAND_KEY',
        'OPERATIONS_DELIVERY_COMMAND_KEY','INVENTORY_DELIVERY_ROSTER_KEY','INVENTORY_STAFF_PURCHASE_REVIEW_KEY',
        'RECEPTION_POS_SUMMARY_KEY','RECEPTION_STAFFING_KEY','RECEPTION_ACCOUNTING_CASH_KEY',
        'RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY','RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_KEY','ACCOUNTING_POOL_RECEIPTS_KEY',
        'PARENT_RESORT_OVERVIEW_POOL_PAYMENT_KEY')}
    others.update(value.strip() for name, value in os.environ.items()
                  if name != 'RECEPTION_ACCOUNTING_POOL_RECEIPTS_KEY'
                  and name.endswith(('_KEY', '_SECRET', '_TOKEN', '_PASSWORD')))
    try:
        raw_keys=os.getenv('INTEGRATION_API_KEYS_JSON','') or '{}'
        if len(raw_keys)>32768:return None
        source_keys=json.loads(raw_keys,object_pairs_hook=_pairs)
        if not isinstance(source_keys,dict) or any(not isinstance(v,str) for v in source_keys.values()):return None
        others.update(v.strip() for v in source_keys.values())
    except (ValueError,TypeError,RecursionError):return None
    if not (url==PATH and re.fullmatch(r'[!-~]{32,256}',key) and len(set(key))>=12 and not _is_placeholder(key)
            and key not in others and re.fullmatch(r'[0-9a-f]{64}',mapping)):return None
    return url,key,mapping


def _fetch(url,key):
    with httpx.Client(timeout=3.0,follow_redirects=False,trust_env=False) as client:
        with client.stream('GET',url,headers={'X-Pool-Receipts-Key':key,'Accept':'application/json'}) as response:
            response.raise_for_status()
            if response.headers.get('Content-Type','').split(';',1)[0].strip().lower()!='application/json':raise ValueError('Wrong source content type')
            body=bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body)>MAX_BYTES:raise ValueError('Pool evidence too large')
            return json.loads(body,object_pairs_hook=_pairs)


def _time(value):
    if not isinstance(value,str) or len(value)>80 or not value.isascii():raise ValueError('Invalid source timestamp')
    t=datetime.fromisoformat(value)
    if t.utcoffset() is None:raise ValueError('Invalid source timestamp')
    return t.astimezone(timezone.utc)


def decode(data,window,mapping,now):
    if not isinstance(data,dict) or set(data)!={'source','window_key','starts_at','ends_at','fetched_at','mapping_revision','complete','receipts'}:
        raise ValueError('Invalid source evidence')
    if data['source']!='accounting_admission_receipts' or data['complete'] is not True or data['mapping_revision']!=mapping or data['window_key']!=window.key:
        raise ValueError('Pool source scope unavailable')
    start,end,fetched=map(_time,(data['starts_at'],data['ends_at'],data['fetched_at']))
    n=domain.utc(now)
    if start!=domain.utc(window.starts_at) or end!=domain.utc(window.ends_at) or not end<=fetched<=n or n-fetched>timedelta(minutes=10):
        raise ValueError('Wrong or stale Pool source window')
    rows=data['receipts']
    if not isinstance(rows,list) or len(rows)>1000:raise ValueError('Invalid canonical receipt set')
    receipts=[];ids=set();all_lines=set()
    for r in rows:
        if not isinstance(r,dict) or set(r)!={'receipt_id','lines','gross_centavos','discount_centavos','cash_received','online_received','cash_refunded','online_refunded','status'}:raise ValueError('Unexpected receipt fields')
        ident=r['receipt_id']
        if not isinstance(ident,str) or not re.fullmatch(r'accounting:pool-receipt:[1-9][0-9]{0,18}',ident) or ident in ids:raise ValueError('Invalid receipt identity')
        ids.add(ident)
        amounts=[r[k] for k in ('gross_centavos','discount_centavos','cash_received','online_received','cash_refunded','online_refunded')]
        if any(type(x) is not int or not 0<=x<=domain.MAX_AMOUNT for x in amounts):raise ValueError('Invalid receipt amount')
        gross,discount,cash,online,cash_refund,online_refund=amounts
        if r['status']!='settled' or discount or cash_refund or online_refund or gross!=cash+online or (cash>0)==(online>0):raise ValueError('Unreviewed mixed/adjusted receipt')
        lines=r['lines']
        if not isinstance(lines,list) or not 1<=len(lines)<=2:raise ValueError('Invalid admission lines')
        result=[];categories=set()
        for line in lines:
            if not isinstance(line,dict) or set(line)!={'line_id','category','quantity','unused_refunded'}:raise ValueError('Unexpected line fields')
            category=line['category']
            if category not in ('chargeable_adult','chargeable_child') or category in categories:raise ValueError('Invalid or duplicate admission type')
            categories.add(category)
            if line['line_id']!=ident+':'+category.removeprefix('chargeable_') or line['line_id'] in all_lines:raise ValueError('Invalid receipt line identity')
            all_lines.add(line['line_id'])
            if type(line['quantity']) is not int or not 1<=line['quantity']<=1000 or type(line['unused_refunded']) is not int or line['unused_refunded']!=0:raise ValueError('Invalid paid admission quantity')
            result.append(domain.AdmissionLine(line['line_id'],domain.Category(category),line['quantity'],0))
        receipts.append(domain.PoolReceipt(ident,tuple(result),gross,discount,cash,online,cash_refund,online_refund,r['status']))
    if sum(line.quantity for r in receipts for line in r.lines)>domain.MAX_COUNT or sum(r.cash_received+r.online_received for r in receipts)>domain.MAX_AMOUNT:
        raise ValueError('Receipt source exceeds reviewed limits')
    return domain.ReceiptSnapshot('accounting_admission_receipts',window.key,start,end,fetched,mapping,True,tuple(receipts))


def _window_source(actor, window):
    source=_source(actor)
    slug=os.getenv('RECEPTION_ACCOUNTING_POOL_RECEIPTS_WINDOW_SLUG','').strip()
    if (not source or not re.fullmatch(r'[a-z][a-z0-9-]{0,24}',slug)
            or window.key!=window.business_date.isoformat()+':'+slug):return None
    return source


def register_available(actor, window):
    return _window_source(actor, window) is not None


def fetch_snapshot(actor,window,now):
    source = _window_source(actor, window)
    if not source or domain.utc(now)<domain.utc(window.ends_at):return None
    url,key,mapping=source
    try:
        payload=_fetch(url+'/'+window.business_date.isoformat(),key)
        return decode(payload,window,mapping,utc_now())
    except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError,UnicodeError,ArithmeticError,domain.RuleError):
        return None
