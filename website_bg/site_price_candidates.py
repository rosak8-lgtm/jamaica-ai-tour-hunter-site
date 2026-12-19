"""Private website BG verification queue, independent of Telegram's budget.
Consumes already validated price receipts; never turns a price into an offer.
Callers must bind an origin/country using the authenticated replay and current
registry. This module has no transport, storage, publication or booking.
"""
from datetime import date, datetime, timedelta, timezone
import re

SAFE = dict(network_admission=False, dispatch_allowed=False, publication_allowed=False,
            bookable=False, executable=False, provider_requests=0)
SCHEMA = 'jamaica.site-bg.price-independent-proof-queue.v1'
MAX_ROUTES = 32
MAX_RECEIPTS = 64

def integral(x, lo, hi):
    return type(x) is int and lo <= x <= hi

def numeric_id(x):
    return type(x) is str and re.fullmatch(r'[0-9]{1,20}', x) is not None

def timepoint(s):
    if type(s) is not str:
        return None
    try:
        dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return dt if dt.tzinfo is not None and dt.utcoffset() is not None else None
    except ValueError:
        return None

def _entries(origin_id, countries, item, now):
    if type(item) is not dict or item.get('source') != 'BG_PRICE' or item.get('origin_id') != origin_id:
        return []
    receipt = item.get('receipt')
    digest = item.get('verified_receipt_sha256')
    if type(receipt) is not dict or type(digest) is not str or not re.fullmatch(r'[a-f0-9]{64}', digest):
        return []
    observed = timepoint(receipt.get('observed_at_utc'))
    if observed is None or not timedelta(0) <= now-observed < timedelta(minutes=15):
        return []
    route, result = receipt.get('route'), receipt.get('price_result')
    if not isinstance(route, dict) or not isinstance(result, dict):
        return []
    embedded_origin = route.get('origin_id', origin_id)
    country, price_id, depart = (route.get(k) for k in ('country_id','id_price','date'))
    if (embedded_origin != origin_id or not numeric_id(country)
            or country not in countries or not numeric_id(price_id) or type(depart) is not str):
        return []
    try:
        departure = date.fromisoformat(depart)
    except ValueError:
        return []
    if depart != departure.isoformat() or departure < now.date():
        return []
    advertised = route.get('advertised_nights')
    metrics = result.get('duration_price_metrics_v1')
    if (not isinstance(advertised, list) or not 1 <= len(advertised) <= 178
        or not all(integral(n,3,180) for n in advertised)
        or not isinstance(metrics,list) or not 1 <= len(metrics) <= 178):
        return []
    advertised = set(advertised)
    candidates = []
    seen = set()
    for metric in metrics:
        if not isinstance(metric,dict):
            return []
        n=metric.get('nights')
        count=metric.get('two_adult_price_rows')
        low=metric.get('lowest_2adult_api_rub')
        if not integral(n,3,180) or n not in advertised or n in seen or not integral(count,1,2**31-1):
            return []
        if type(low) is not int or low<=0:
            return []
        seen.add(n)
        candidates.append(dict(origin_id=origin_id,country_id=country,price_list_id=price_id,
                               departure=depart,nights=n,observed_at_utc=observed.astimezone(timezone.utc).isoformat(),
                               valid_until_utc=(observed+timedelta(minutes=15)).astimezone(timezone.utc).isoformat(),
                               verified_receipt_sha256=digest,requires_best_price_badge=True,
                               requires_both_green_flight_indicators=True,
                               requires_exact_current_price_and_availability=True,**SAFE))
    if not integral(result.get('two_adult_price_rows'),1,2**31-1) or sum(m['two_adult_price_rows'] for m in metrics)!=result['two_adult_price_rows']:
        return []
    return candidates

def build(origin_id, approved_country_ids, verified_receipts, *, now, max_routes=MAX_ROUTES):
    """The upstream reader validates the receipt digest, route and registry first.
    Return hints, not permissions. A consumer must obtain visual evidence separately.
    """
    if (not numeric_id(origin_id) or type(now) is not datetime or now.tzinfo is None or now.utcoffset() is None
        or not isinstance(approved_country_ids,(set,frozenset)) or not 1<=len(approved_country_ids)<=120
        or not all(numeric_id(x) for x in approved_country_ids)
        or not isinstance(verified_receipts,(tuple,list)) or len(verified_receipts)>MAX_RECEIPTS
        or not integral(max_routes,1,MAX_ROUTES)):
        raise ValueError('SITE_PRICE_QUEUE_SCOPE')
    now=now.astimezone(timezone.utc)
    unique={}
    for item in verified_receipts:
        for row in _entries(origin_id,approved_country_ids,item,now):
            key=tuple(row[k] for k in ('origin_id','country_id','price_list_id','departure','nights'))
            old=unique.get(key)
            if old is None or (row['observed_at_utc'],row['verified_receipt_sha256'])>(old['observed_at_utc'],old['verified_receipt_sha256']):
                unique[key]=row
    rows=sorted(unique.values(),key=lambda r:(r['departure'],r['country_id'],r['nights'],r['price_list_id']))
    return dict(schema=SCHEMA,classification='PRIVATE_VERIFY_ONLY_NOT_OFFERS',
                budget_ceiling=False,candidates=rows[:max_routes],truncated=len(rows)>max_routes,**SAFE)
