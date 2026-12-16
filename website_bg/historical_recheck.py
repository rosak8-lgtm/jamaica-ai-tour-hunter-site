"""Budget-independent, non-executable recheck intents for a verified historical coverage report.

This projection is not a source of offers, current routes, request specifications
or operator permission. The caller must obtain the report from trusted replay.
Never submit its output to an HTTP client or a production dispatcher.
"""
from collections import Counter, defaultdict, deque
from datetime import date, datetime, timezone
import re
from zoneinfo import ZoneInfo

ID = re.compile(r"[0-9]{7,25}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
STATES = {"REFERENCE_ROWS_OBSERVED", "NO_POSITIVE_REFERENCE_IN_RESPONSE",
          "METRICS_NOT_RECORDED", "NOT_REQUESTED"}
PRIORITY = {"Вьетнам": 0, "Таиланд": 1, "Китай": 2}
FLAGS = dict(executable=False, dispatch_allowed=False, publication_allowed=False,
             bookable=False, provider_requests=0)

def need(condition, reason):
    if not condition:
        raise ValueError(reason)

def identity(row, date_key):
    cid, pid, day = row["country_id"], row["id_price"], row[date_key]
    need(type(cid) is str and ID.fullmatch(cid) and type(pid) is str and ID.fullmatch(pid)
         and type(day) is str and date.fromisoformat(day).isoformat() == day, "IDENTITY")
    name = row["country"]
    need(type(name) is str and 0 < len(name) <= 100, "COUNTRY")
    return cid, pid, day

def build_intents(coverage, *, now):
    need(isinstance(now, datetime) and now.tzinfo is not None, "CLOCK")
    need(coverage.get("schema") == "jamaica.website-bg.incident-prefix-coverage.v1"
         and coverage.get("classification") == "HISTORICAL_COVERAGE_NOT_OFFERS"
         and coverage.get("origin_scope") == "IRKUTSK_CONTROLLER_ONLY"
         and coverage.get("runtime_latch") == "UNCERTAIN"
         and all(coverage.get(k) is False for k in ("bookable", "publication_allowed",
                 "dispatch_allowed", "network_admission", "completeness_proven",
                 "production_changed"))
         and type(coverage.get("provider_requests")) is int
         and coverage["provider_requests"] == 0, "COVERAGE_SCOPE")
    for field in ("rows_sha256", "history_chain_sha256"):
        need(type(coverage.get(field)) is str and HEX.fullmatch(coverage[field]), "HISTORY_LINK")
    generated = datetime.fromisoformat(coverage["generated_at_utc"])
    need(generated.tzinfo is not None and generated <= now, "COVERAGE_CLOCK")
    today = now.astimezone(ZoneInfo("Asia/Irkutsk")).date()
    rows = coverage["duration_keys"]
    need(type(rows) is list and len(rows) <= 100000
         and len(rows) == coverage["unique_duration_keys"], "COVERAGE_SIZE")
    failed = coverage["failed_route"]
    bad = identity(failed, "date")
    pending = coverage["unattempted_routes"]
    need(type(pending) is list and len(pending) <= 16, "PENDING_SIZE")
    groups, seen, names = {}, set(), {}
    def group(row, date_key):
        key = identity(row, date_key)
        cid, pid, day = key
        name = row["country"]
        need(names.setdefault(cid, name) == name, "COUNTRY_CONFLICT")
        if key not in groups:
            groups[key] = dict(country_id=cid, country=name, id_price=pid,
                               depart_date=day, historical_nights={},
                               interrupted_batch_nights=[], **FLAGS)
        return key, groups[key]
    def add_route(row):
        key, g = group(row, "date")
        ns = row["advertised_nights"]
        need(type(ns) is list and 0 < len(ns) <= 180
             and all(type(n) is int and 1 <= n <= 180 for n in ns)
             and len(set(ns)) == len(ns), "ROUTE_NIGHTS")
        g["interrupted_batch_nights"] = sorted(ns)
        return key
    for row in rows:
        key, g = group(row, "depart_date")
        n, state = row["nights"], row["status"]
        need(type(n) is int and 3 <= n <= 180 and (*key, n) not in seen
             and state in STATES and row.get("dispatch_allowed") is False
             and row.get("completeness_proven") is False
             and row.get("requires_new_verification") is True, "DURATION_SCOPE")
        seen.add((*key, n))
        g["historical_nights"][n] = state
    need(add_route(failed) == bad, "INCIDENT_SCOPE")
    pending_keys = set()
    for row in pending:
        key = add_route(row)
        need(key != bad and key not in pending_keys, "PENDING_DUPLICATE")
        pending_keys.add(key)
    queues = defaultdict(list)
    quarantine, expired = [], 0
    for key, g in groups.items():
        g["historical_nights"] = [dict(nights=n, state=s)
                                   for n,s in sorted(g["historical_nights"].items())]
        g["state_counts"] = dict(Counter(n["state"] for n in g["historical_nights"]))
        if key == bad:
            g["reason"] = "INCIDENT_QUARANTINED_NO_AUTOMATIC_RETRY"
            quarantine.append(g)
        elif date.fromisoformat(g["depart_date"]) <= today:
            expired += 1
        else:
            g["reason"] = ("INTERRUPTED_BATCH_NOT_ATTEMPTED" if key in pending_keys else
                           "HISTORICAL_REFERENCE" if g["state_counts"].get("REFERENCE_ROWS_OBSERVED") else
                           "HISTORICAL_COVERAGE_GAP" if any(g["state_counts"].get(s)
                           for s in ("METRICS_NOT_RECORDED", "NOT_REQUESTED")) else
                           "HISTORICAL_NO_POSITIVE_RESPONSE")
            queues[key[0]].append(g)
    def rank(g):
        order = {"HISTORICAL_REFERENCE":0, "INTERRUPTED_BATCH_NOT_ATTEMPTED":1,
                 "HISTORICAL_COVERAGE_GAP":2, "HISTORICAL_NO_POSITIVE_RESPONSE":3}
        return order[g["reason"]], g["depart_date"], g["id_price"]
    country_order = sorted(queues, key=lambda c: (PRIORITY.get(names[c],3), c))
    fair = deque(deque(sorted(queues[c], key=rank)) for c in country_order)
    intents = []
    while fair:
        q = fair.popleft()
        intents.append(q.popleft())
        if q:
            fair.append(q)
    return dict(schema="jamaica.website-bg.historical-recheck-intents.v1",
                classification="NON_EXECUTABLE_HISTORY_ONLY",
                origin_scope=coverage["origin_scope"],
                history_chain_sha256=coverage["history_chain_sha256"],
                rows_sha256=coverage["rows_sha256"],
                requires_current_registry=True, requires_fresh_catalog=True,
                requires_operator_admission=True, requires_current_visual_proof=True,
                reasons=dict(Counter(g["reason"] for g in intents)),
                expired_groups=expired, quarantine=quarantine, intents=intents, **FLAGS)
