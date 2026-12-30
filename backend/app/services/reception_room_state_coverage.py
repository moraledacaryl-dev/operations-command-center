"""Validate the optional Reception room-state coverage extension.

This adapter never estimates available/occupied rooms or a complete block
manifest, and never changes the existing booking list. Parent readers do not
request the extension.
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ZONE = ZoneInfo('Asia/Manila')
COVERAGE = 'partial_room_state_guard'


def _time(value, now):
    if not isinstance(value, str) or len(value) > 48 or 'T' not in value or value.strip() != value:
        raise ValueError('Invalid source time')
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None or stamp > now:
        raise ValueError('Invalid source time')
    return stamp.astimezone(timezone.utc)


def _quantity(metric, coverage, *, maximum, now, reference, ttl, day=None):
    if not isinstance(metric, dict) or metric.keys() != {'coverage', 'count', 'observed_at'}:
        raise ValueError('Invalid quantity')
    if metric['coverage'] == 'unknown':
        if metric['count'] is not None or metric['observed_at'] is not None:
            raise ValueError('Unknown quantity cannot carry a value')
        return metric
    if (metric['coverage'] != coverage or type(metric['count']) is not int
            or not 0 < metric['count'] <= maximum):
        raise ValueError('Invalid bounded count')
    stamp = _time(metric['observed_at'], now)
    if (stamp > reference or not timedelta(0) <= now - stamp < ttl
            or day and stamp.astimezone(ZONE).date().isoformat() != day):
        raise ValueError('Stale source')
    return {'coverage': coverage, 'count': metric['count'], 'observed_at': stamp.isoformat()}


def project_room_state(data, *, property_id, business_date, retrieved_at, now):
    try:
        fields = {'coverage', 'property_id', 'business_date', 'observed_at', 'physical_registry',
                  'black_status_subset', 'complete_block_manifest', 'availability', 'physical_occupancy'}
        if (not isinstance(data, dict) or data.keys() != fields
                or data['coverage'] != COVERAGE or data['property_id'] != property_id
                or business_date != now.astimezone(ZONE).date().isoformat()
                or data['business_date'] != business_date
                or data['complete_block_manifest'] is not False):
            return None
        source_time = _time(data['observed_at'], now)
        if source_time != retrieved_at or not timedelta(0) <= now - source_time <= timedelta(seconds=60):
            return None
        unavailable = {'state': 'unavailable', 'count': None}
        free = unavailable | {'reason': 'provider_availability_and_complete_blocks_missing'}
        occupied = unavailable | {'reason': 'authoritative_physical_occupancy_missing'}
        if data['availability'] != free or data['physical_occupancy'] != occupied:
            return None
        registry = _quantity(data['physical_registry'], 'complete_verified_room_registry',
                             maximum=512, now=now, reference=source_time, ttl=timedelta(hours=24))
        black = _quantity(data['black_status_subset'], 'positive_mirrored_provider_black_rooms',
                          maximum=100, now=now, reference=source_time, ttl=timedelta(minutes=10),
                          day=business_date)
        if black['count'] is not None and (registry['count'] is None or black['count'] > registry['count']):
            return None
        return {'coverage': COVERAGE, 'property_id': property_id, 'business_date': business_date,
                'observed_at': source_time.isoformat(), 'physical_registry': registry,
                'black_status_subset': black, 'complete_block_manifest': False,
                'availability': free, 'physical_occupancy': occupied}
    except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, OverflowError):
        return None
