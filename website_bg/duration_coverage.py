"""Private BG duration coverage from bytes of already replay-verified receipts.

The caller must supply the chain of a trusted controller replay, not a
client-provided chain. A receipt digest is a linkage check, not authentication.
No I/O, credentials, network admission, pricing claims or publication.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re

MAX_RECEIPTS = 10000
MAX_BYTES = 16_000_000
MAX_TOTAL_BYTES = 64_000_000
HEX = re.compile(r"[a-f0-9]{64}\Z")

def need(condition, reason):
    if not condition:
        raise ValueError(reason)

def integer(x, low, high):
    return type(x) is int and low <= x <= high

def stamp(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    need(t.tzinfo is not None and t.utcoffset() == timedelta(0), "RECEIPT_CLOCK")
    return t

def key(route):
    return route["country_id"], route["id_price"], route["date"]

def summarize(chain, receipt_bytes, *, now):
    """All advertised nights remain visible, including unsampled nights.

    A zero count is never a claim of no availability: even a full received
    page does not establish completeness. References are not live quotes.
    """
    need(isinstance(now, datetime) and now.tzinfo is not None, "CLOCK")
    now = now.astimezone(timezone.utc)
    need(type(chain) is list and len(chain) <= 1000 and type(receipt_bytes) is list
         and len(receipt_bytes) <= MAX_RECEIPTS, "INPUT_LIMIT")
    links = Counter()
    for group in chain:
        hashes = group.get("receipt_sha256", [])
        need(type(hashes) is list and len(hashes) <= 3
             and all(type(h) is str and HEX.fullmatch(h) for h in hashes), "CHAIN")
        links.update(hashes)
    seen, results = set(), []
    total = 0
    for raw in receipt_bytes:
        need(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, "RECEIPT_SIZE")
        total += len(raw)
        need(total <= MAX_TOTAL_BYTES, "TOTAL_SIZE")
        digest = hashlib.sha256(raw).hexdigest()
        need(links[digest] == 1 and digest not in seen, "RECEIPT_LINK")
        seen.add(digest)
        obj = json.loads(raw)
        route, p = obj["route"], obj["price_result"]
        need(obj.get("session_reuse_confirmed") is True and obj.get("session_hold") is None
             and obj.get("publication_allowed") is False and type(obj.get("verified_offers")) is int
             and obj["verified_offers"] == 0 and p.get("status") == "PRICE_LIST_DETAIL_READ"
             and p.get("publishable") is False
             and p.get("requires_current_badge_and_two_green_flights") is True, "RECEIPT_SCOPE")
        t = stamp(obj["observed_at_utc"])
        need(t <= now, "FUTURE_RECEIPT")
        advertised = route["advertised_nights"]
        requested = obj.get("requested_nights", [])
        need(type(advertised) is list and 0 < len(advertised) <= 180
             and all(integer(n,1,180) for n in advertised) and len(set(advertised)) == len(advertised),
             "ADVERTISED_NIGHTS")
        need(type(requested) is list and all(integer(n,1,180) and n in advertised for n in requested)
             and len(set(requested)) == len(requested), "REQUESTED_NIGHTS")
        eligible = sorted(n for n in advertised if n >= 3)
        queried = set(requested or advertised)
        rows = p.get("duration_price_metrics_v1")
        metrics, budget_rows = {}, {}
        # Only the full controller budget contract can supply a rank signal.
        # Older receipt variants may carry individual budget-like fields but
        # lack the aggregate linkage. Never infer a budget hit from a price.
        budget_keys = {"budget_hint_rows", "lowest_budget_api_rub",
                       "nights_with_approved_budget_reference"}
        budget_present = budget_keys.intersection(p)
        if rows is not None:
            need(type(rows) is list and len(rows) <= 178, "METRICS")
            for row in rows:
                n, count, low = row["nights"], row["two_adult_price_rows"], row["lowest_2adult_api_rub"]
                need(integer(n,3,180) and n in eligible and n in queried and n not in metrics
                     and integer(count,1,100_000_000) and integer(low,1000,20_000_000), "METRIC_SCOPE")
                metrics[n] = (count, low)
                if budget_present:
                    need(budget_present == budget_keys, "BUDGET_METRIC_FIELDS")
                    b, blo = row.get("budget_hint_rows"), row.get("lowest_budget_api_rub")
                    need(integer(b, 0, count) and
                         ((b == 0 and blo is None) or
                          (b > 0 and type(blo) is int and blo == low)),
                         "BUDGET_METRIC_SCOPE")
                    need("lowest_budget_api_rub" in row, "BUDGET_METRIC_FIELDS")
                    budget_rows[n] = b
            need(type(p.get("two_adult_price_rows")) is int
                 and sum(x[0] for x in metrics.values()) == p["two_adult_price_rows"]
                 and sorted(metrics) == p.get("nights_in_actual_two_adult_reference_rows")
                 and min((x[1] for x in metrics.values()), default=None) == p.get("lowest_2adult_api_rub"),
                 "METRIC_TOTALS")
            if budget_present:
                total_budget = p.get("budget_hint_rows")
                hits = sorted(n for n, b in budget_rows.items() if b)
                min_budget = min((metrics[n][1] for n in hits), default=None)
                need(budget_present == budget_keys and
                     integer(total_budget, 0, p["two_adult_price_rows"]) and
                     total_budget == sum(budget_rows.values()) and
                     p["nights_with_approved_budget_reference"] == hits and
                     p["lowest_budget_api_rub"] == min_budget and
                     (min_budget is None or type(p["lowest_budget_api_rub"]) is int),
                     "BUDGET_METRIC_TOTALS")
        need(type(p.get("pagination_may_be_incomplete")) is bool, "PAGINATION")
        durations = []
        for n in eligible:
            status = ("NOT_REQUESTED" if n not in queried else
                      "REFERENCE_ROWS_OBSERVED" if n in metrics else
                      "METRICS_NOT_RECORDED" if rows is None else
                      "NO_POSITIVE_REFERENCE_IN_RESPONSE")
            durations.append(dict(nights=n, status=status,
                                  reference_rows=metrics[n][0] if n in metrics else None,
                                  historical_minimum_2adult_rub=metrics[n][1] if n in metrics else None,
                                  historical_budget_reference_rows=(
                                      budget_rows.get(n, 0) if rows is not None and
                                      budget_present == budget_keys and n in queried else None)))
        results.append(dict(country_id=route["country_id"], country=route["country"],
                            id_price=route["id_price"], depart_date=route["date"],
                            observed_at_utc=t.isoformat(), receipt_sha256=digest,
                            stale=now-t>timedelta(minutes=15),
                            pagination_may_be_incomplete=p["pagination_may_be_incomplete"],
                            completeness_proven=False, durations=durations))
    results.sort(key=lambda x:(x["country_id"],x["depart_date"],x["id_price"],x["observed_at_utc"],x["receipt_sha256"]))
    counts = Counter(x["status"] for r in results for x in r["durations"])
    return dict(classification="PRIVATE_DURATION_COVERAGE_NOT_OFFERS", receipts=len(results),
                status_counts=dict(counts), observations=results,
                provider_requests=0, dispatch_allowed=False, publication_allowed=False,
                bookable=False)
