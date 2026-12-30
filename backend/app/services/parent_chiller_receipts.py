"""Private Accounting receipt-matched Chiller aggregate (not a complete day)."""
import json
import os
import re
import time

import httpx

from ..security import _is_placeholder
from .parent_resort_overview import PROPERTY

URL = 'http://127.0.0.1:8000/api/integrations/reception/parent-chiller-receipts'
COVERAGE = 'matched_chiller_ledger_receipts'
KEY_NAME = 'PARENT_RESORT_OVERVIEW_CHILLER_KEY'


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError('Duplicate aggregate field')
    return data


def _fetch(key):
    deadline = time.monotonic() + 2
    with httpx.Client(timeout=2, follow_redirects=False, trust_env=False) as client:
        with client.stream('GET', URL, headers={'X-Parent-Chiller-Key': key}) as response:
            response.raise_for_status()
            if (response.headers.get('Content-Type', '').split(';', 1)[0].strip().lower() != 'application/json'
                    or 'no-store' not in response.headers.get('Cache-Control', '').lower()):
                raise ValueError('Wrong aggregate response')
            body = bytearray()
            for chunk in response.iter_bytes(chunk_size=4096):
                body.extend(chunk)
                if len(body) > 4096 or time.monotonic() > deadline:
                    raise ValueError('Aggregate response exceeded limits')
            return json.loads(body, object_pairs_hook=_unique)


def _projection(data, pin):
    fields = {'property_id', 'business_date', 'observed_at', 'coverage', 'currency', 'scope_revision', 'tenders'}
    if (not isinstance(data, dict) or data.keys() != fields or data['scope_revision'] != pin
            or data['property_id'] != PROPERTY or data['currency'] != 'PHP' or data['coverage'] != COVERAGE):
        return None
    tenders = data['tenders']
    if not isinstance(tenders, dict) or tenders.keys() != {'cash', 'gcash'}:
        return None
    count, total = 0, 0
    for group in tenders.values():
        if group is None:
            continue
        if (not isinstance(group, dict) or group.keys() != {'receipt_count', 'ledger_net_centavos'}
                or type(group['receipt_count']) is not int or not 0 < group['receipt_count'] <= 1000
                or type(group['ledger_net_centavos']) is not int
                or not 0 <= group['ledger_net_centavos'] <= 100_000_000_000):
            return None
        count += group['receipt_count']
        total += group['ledger_net_centavos']
    if not 0 < count <= 1000 or total > 100_000_000_000:
        return None
    return {k: data[k] for k in ('property_id', 'business_date', 'observed_at', 'coverage', 'currency')} | {
        'matched_ledger_centavos': total, 'matched_receipt_count': count,
        'matched_tenders': tenders,
    }


def parent_chiller_receipts():
    pin = os.getenv('PARENT_RESORT_OVERVIEW_CHILLER_SCOPE_SHA256', '')
    if (os.getenv('PARENT_RESORT_OVERVIEW_CHILLER_SOURCE_ENABLED') != 'true'
            or os.getenv('PARENT_RESORT_OVERVIEW_CHILLER_PROPERTY_ID') != PROPERTY
            or not re.fullmatch(r'[0-9a-f]{64}', pin)):
        return None
    key = os.getenv(KEY_NAME, '').strip()
    other = {value.strip() for name, value in os.environ.items()
             if name != KEY_NAME and name.endswith(('_KEY', '_SECRET', '_TOKEN', '_PASSWORD'))}
    try:
        extra = json.loads(os.getenv('INTEGRATION_API_KEYS_JSON', '') or '{}', object_pairs_hook=_unique)
        if not isinstance(extra, dict):
            return None
        other.update(v.strip() for v in extra.values() if isinstance(v, str))
        if (not re.fullmatch(r'[!-~]{32,256}', key) or len(set(key)) < 12
                or _is_placeholder(key) or key in other):
            return None
        return _projection(_fetch(key), pin)
    except (httpx.HTTPError, ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        return None
