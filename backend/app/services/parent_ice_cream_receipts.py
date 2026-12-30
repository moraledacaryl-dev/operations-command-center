"""Private aggregate of independently reviewed manual Ice Cream cash receipts."""
import json
import os
import re
import time

import httpx

from ..security import _is_placeholder
from .parent_resort_overview import PROPERTY

URL = 'http://127.0.0.1:8000/api/integrations/reception/parent-ice-cream-receipts'
COVERAGE = 'reviewed_ice_cream_manual_cash_receipts'
KEY_NAME = 'PARENT_RESORT_OVERVIEW_ICE_CREAM_KEY'


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Duplicate source field')
    return result


def _fetch(key):
    deadline = time.monotonic() + 2
    with httpx.Client(timeout=2, follow_redirects=False, trust_env=False) as client:
        with client.stream('GET', URL, headers={'X-Parent-Ice-Cream-Key': key}) as response:
            response.raise_for_status()
            if (response.headers.get('Content-Type', '').split(';', 1)[0].strip().lower() != 'application/json'
                    or 'no-store' not in response.headers.get('Cache-Control', '').lower()):
                raise ValueError('Wrong source response')
            body = bytearray()
            for chunk in response.iter_bytes(chunk_size=4096):
                body.extend(chunk)
                if len(body) > 4096 or time.monotonic() > deadline:
                    raise ValueError('Source response exceeded limits')
            return json.loads(body, object_pairs_hook=_unique)


def _projection(data, scope, prior):
    fields = {'property_id', 'business_date', 'observed_at', 'currency', 'coverage', 'source', 'complete',
              'scope_sha256', 'receipt_set_sha256', 'receipt_count', 'recorded_cash_centavos'}
    if (not isinstance(data, dict) or data.keys() != fields or data['property_id'] != PROPERTY
            or data['coverage'] != COVERAGE or data['source'] != 'daily_cash_staff'
            or data['complete'] is not False or data['currency'] != 'PHP' or data['scope_sha256'] != scope
            or not isinstance(data['receipt_set_sha256'], str)
            or not re.fullmatch(r'[0-9a-f]{64}', data['receipt_set_sha256'])
            or prior is not None and data['receipt_set_sha256'] != prior
            or type(data['receipt_count']) is not int or not 0 < data['receipt_count'] <= 1000
            or type(data['recorded_cash_centavos']) is not int
            or not data['receipt_count'] <= data['recorded_cash_centavos'] <= 10_000_000_000):
        return None
    # The scope and receipt-set identity are validated on the server, never
    # returned to the parent. Only current positive aggregate evidence.
    return {k: data[k] for k in ('property_id', 'business_date', 'observed_at',
                                 'currency', 'coverage', 'receipt_count', 'recorded_cash_centavos')}


def parent_ice_cream_receipts():
    scope = os.getenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_SCOPE_SHA256', '')
    prior = os.getenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_RECEIPT_SET_SHA256', '') or None
    if (os.getenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_SOURCE_ENABLED') != 'true'
            or os.getenv('PARENT_RESORT_OVERVIEW_ICE_CREAM_PROPERTY_ID') != PROPERTY
            or not re.fullmatch(r'[0-9a-f]{64}', scope)
            or prior is not None and not re.fullmatch(r'[0-9a-f]{64}', prior)):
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
        return _projection(_fetch(key), scope, prior)
    except (httpx.HTTPError, ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        return None
