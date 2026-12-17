"""Validate the compact PRICE wire contract against the pinned full review."""
import json
from website_bg.oracle_frontier import canon, need

WIRE = ("country_id", "date", "id_price", "advertised_nights")
FULL = set(WIRE) | {"country", "min_rub_per_person_hint", "tid"}


def unique(items):
    result = {}
    for k, v in items:
        need(k not in result, "DUPLICATE_CLAIM_KEY")
        result[k] = v
    return result


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique)


def match(plan, review):
    routes = review["routes"]
    need(type(routes) is list and len(routes) == 3 and
         all(type(r) is dict and set(r) == FULL for r in routes), "PARTIAL_REVIEW_SHAPE")
    expected = [{k: r[k] for k in WIRE} for r in routes]
    need(len({(r["country_id"], r["id_price"], r["date"]) for r in routes}) == 3,
         "PARTIAL_DUPLICATE_ROUTE")
    # Canonical bytes retain order and distinguish JSON booleans, floats and integers.
    need(canon(plan["route_intents"]) == canon(expected), "PARTIAL_CLAIM_ROUTES")
    filters = review["duration_filters"]
    need(type(filters) is list and len(filters) == 3 and
         all(type(f) is list and all(type(n) is int for n in f) for f in filters)
         and canon(plan["filters"]) == canon(filters), "PARTIAL_CLAIM_FILTERS")
