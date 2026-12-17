"""Multi-origin discovery review + strict append-only batch replay (LAB ONLY).
The existing verified frontier is an input, not authority to send requests.
No live transport, policy rotation, production writes or publication.
"""
from dataclasses import asdict
from datetime import date, timedelta
from collections import deque
from hashlib import sha256
import json
import math
import re

from scripts.bg_origin_scope import IRKUTSK_ID
from scripts.bg_registry_health import registry_health, stamp
from website_bg.frontier_service import validate
from website_bg.oracle_frontier import SAFE, canon
from website_bg.scoped_search225 import BoundScope, canonical, clock, require

HEX = re.compile(r"[0-9a-f]{64}\Z")
GAP, WINDOW, LIMIT, REVIEW_TTL = 120, 900, 4, 1200
LONG = ((10800, 16), (86400, 64))
REVIEW_SCHEMA = "jamaica.bg.scoped-discovery-review.lab.v2"
RECEIPT_SCHEMA = "jamaica.bg.scoped-discovery-receipt.lab.v2"
BATCH_SCHEMA = "jamaica.bg.scoped-discovery-replay.lab.v2"

def digest(value):
    return sha256(canon(value)).hexdigest()

def review(frontier, registry_raw, now):
    """Select up to 3 actual missing non-Irkutsk pairs. No transport."""
    validate(frontier, clock(now))
    require(frontier["status"] == "PLANNED", "FRONTIER_NOT_PLANNED")
    require(type(registry_raw) is bytes and 0 < len(registry_raw) <= 8_000_000
            and sha256(registry_raw).hexdigest() == frontier["registry_sha256"], "REGISTRY_CHANGED")
    registry = json.loads(registry_raw)
    require(registry_health(registry,clock(now))["status"]=="CURRENT"
            and stamp(registry["observed_at_utc"])<=clock(now), "REGISTRY_NOT_CURRENT")
    for key in ("rows_sha256", "replay_chain_sha256", "registry_sha256"):
        require(type(frontier[key]) is str and HEX.fullmatch(frontier[key]), "FRONTIER_DIGEST")
    count = frontier["ledger_rows"]
    require(type(count) is int and count >= 0 and frontier["known_reservations"] == count,
            "FRONTIER_HISTORY")
    pairs, origins, first, rest = set(), set(), [], []
    directory = {(x["origin_id"], x["country_id"]):x for x in registry["pairs"]}
    # Validate every task, not just the chosen three. Preserve frontier rank.
    for task in frontier["discovery_tasks"]:
        key = task["origin_id"], task["country_id"]
        require(key not in pairs and key in directory, "DUPLICATE_OR_UNKNOWN_SCOPE")
        p = directory[key]
        require(task["origin"] == p["origin"] and task["country"] == p["country"]
                and task["reason"] in ("NO_VERIFIED_CATALOG", "STALE_CATALOG"), "DISCOVERY_TASK_SCOPE")
        pairs.add(key)
        if key[0] == IRKUTSK_ID:
            continue
        if key[0] in origins:
            rest.append(key)
        else:
            origins.add(key[0])
            first.append(key)
    keys = (first + rest)[:3]
    scoped = []
    for a,b in keys:
        scope = BoundScope.from_registry(registry,a,b,now)
        require(now + REVIEW_TTL < scope.expires, "REGISTRY_REVIEW_MARGIN")
        scoped.append(asdict(scope.scope))
    return dict(schema=REVIEW_SCHEMA, classification="NON_EXECUTABLE_REVIEW_CANDIDATE",
                issued_epoch=now, deadline_epoch=now+REVIEW_TTL, previous_rows=count,
                previous_rows_sha256=frontier["rows_sha256"],
                previous_chain_sha256=frontier["replay_chain_sha256"],
                registry_sha256=frontier["registry_sha256"], frontier_sha256=digest(frontier),
                scopes=scoped, request_cap=(1+len(scoped) if scoped else 0),
                policy={"min_gap_seconds":GAP, "window_seconds":WINDOW,"max_requests":LIMIT,
                        "long_windows":[list(x) for x in LONG]}, **SAFE)

def policy_fields(plan):
    return dict(evidence_sha256=digest(plan),valid_from=plan["issued_epoch"],
                valid_until=plan["deadline_epoch"],max_requests=LIMIT,
                window_seconds=WINDOW,min_gap_seconds=GAP)

def policy_pin(plan):
    return sha256(json.dumps(policy_fields(plan),sort_keys=True,separators=(",",":")).encode()).hexdigest()

def files_record(plan, index, receipt):
    """Serialize the parsed receipt; no cookie, URL, or raw supplier response."""
    require(type(index) is int and 0 <= index < len(plan["scopes"]), "RECEIPT_INDEX")
    result = receipt.result()
    require(asdict(receipt.bound.scope)==plan["scopes"][index], "RECEIPT_SCOPE")
    return dict(schema=RECEIPT_SCHEMA, scope=plan["scopes"][index],
                operation_id=plan["previous_rows"]+2+index, observed_epoch=receipt.observed,
                review_sha256=digest(plan), registry_sha256=plan["registry_sha256"],
                bound_registry_sha256=receipt.bound.registry_sha256,
                result=result, session_reuse_confirmed=True, **SAFE)

def validate_result(result, scope):
    require(type(result) is dict and set(result)=={"country_id","country","refs","source_sha256",
                "scope_rejected_entries","conflicting_lists","source_authenticity_verified",
                "network_admission","publication_allowed"}, "FILES_RESULT_FIELDS")
    require((result["country_id"],result["country"])==(scope["country_id"],scope["country"])
            and type(result["source_sha256"]) is str and HEX.fullmatch(result["source_sha256"])
            and all(result[k] is False for k in ("source_authenticity_verified","network_admission",
                                               "publication_allowed")), "FILES_RESULT_SCOPE")
    require(all(type(result[k]) is int and result[k]>=0 for k in ("scope_rejected_entries","conflicting_lists")),
            "FILES_RESULT_COUNTS")
    refs=result["refs"]
    require(type(refs) is list and len(refs)<=100000, "FILES_REFS")
    seen=set()
    for r in refs:
        require(type(r) is dict and set(r)=={"country_id","country","id_price","date","advertised_nights",
                                           "min_rub_per_person_hint","tid"}, "REFERENCE_FIELDS")
        sid,day,ns,hint,tid=(r[k] for k in ("id_price","date","advertised_nights","min_rub_per_person_hint","tid"))
        require((r["country_id"],r["country"])==(scope["country_id"],scope["country"])
                and type(sid) is str and re.fullmatch("[0-9]{7,22}",sid)
                and type(tid) is str and re.fullmatch("[0-9]{1,6}",tid)
                and type(day) is str and date.fromisoformat(day).isoformat()==day
                and (sid,day) not in seen, "REFERENCE_IDENTITY")
        require(type(ns) is list and bool(ns) and all(type(n) is int and 3<=n<=180 for n in ns)
                and ns==sorted(set(ns)), "REFERENCE_DURATION")
        require(hint is None or (type(hint) in (float,int) and math.isfinite(hint) and 100<hint<3_000_000),
                "REFERENCE_HINT")
        seen.add((sid,day))
    return len(refs)

def check_prefix(plan,before,now):
    rows,chain,gate=before["rows"],before["chain"],before["gate"]
    require(type(rows) is list and type(chain) is list and len(rows)==plan["previous_rows"]
            and digest(rows)==plan["previous_rows_sha256"] and digest(chain)==plan["previous_chain_sha256"],
            "BEFORE_PREFIX_CHANGED")
    require(len(gate)==4 and tuple(gate[2:])==(None,None)
            and gate[1]==(rows[-1][1] if rows else None), "BEFORE_NOT_QUIET")
    require(all(len(r)==5 and type(r[0]) is int and r[0]==i and type(r[1]) is int and r[1]<=now
                for i,r in enumerate(rows,1)) and all(b[1]>=a[1] for a,b in zip(rows,rows[1:])),
            "BEFORE_LEDGER_SHAPE")
    return rows

def local_schedule(plan,before,now):
    """Earliest conservative local schedule only; never grants permission."""
    rows=check_prefix(plan,before,now)
    require(plan["issued_epoch"]<=now<plan["deadline_epoch"] and 1<=plan["request_cap"]<=4,
            "LOCAL_PLAN_TIME")
    old=[r[1] for r in rows]
    times=[]
    for _ in range(plan["request_cap"]):
        at=max(now,old[-1]+GAP+1 if old else now)
        for span,cap in ((WINDOW,LIMIT),*LONG):
            if len(old)>=cap:
                at=max(at,old[-cap]+span+1)
        times.append(at)
        old.append(at)
    return times

def replay_batch(frontier, registry_raw, plan, before, after_rows, after_gate, receipts, now):
    """Check exact append to a caller-proven legacy prefix; return LAB catalog records.
    No authentication from hashes alone. Both snapshots must come from trusted
    local SQLite/replay reads. Not called by the production driver.
    """
    require(plan==review(frontier,registry_raw,plan["issued_epoch"]), "REVIEW_CHANGED")
    require(0 < len(plan["scopes"]) <= 3 and plan["issued_epoch"]<=now, "REVIEW_SCOPE")
    rows=check_prefix(plan,before,now)
    require(len(after_rows)==len(rows)+plan["request_cap"] and after_rows[:len(rows)]==rows,
            "AFTER_PREFIX_OR_COUNT")
    require(all(type(r[0]) is int and r[0]==i and type(r[1]) is int and r[1]<=now
                and len(r)==5 for i,r in enumerate(after_rows,1)), "LEDGER_SHAPE")
    require(all(b[1]>=a[1] for a,b in zip(after_rows,after_rows[1:])), "LEDGER_CLOCK")
    tail=after_rows[len(rows):]
    expected=[("V148","auth","AUTH_COOKIE_302")]+[("V148","files","OK")]*len(plan["scopes"])
    require([tuple(r[2:]) for r in tail]==expected, "LEDGER_OUTCOME")
    require(tuple(after_gate)==(policy_pin(plan),tail[-1][1],None,None), "AFTER_GATE")
    # Same local limits, never assert that these are operator-approved quotas.
    for i,r in enumerate(tail,len(rows)):
        at=r[1]
        require(plan["issued_epoch"]<=at<plan["deadline_epoch"], "POLICY_TIME")
        require(i==0 or at-after_rows[i-1][1]>=GAP, "MIN_GAP")
        for span,cap in ((WINDOW,LIMIT),*LONG):
            require(sum(x[1]>at-span for x in after_rows[:i+1])<=cap, "WINDOW_LIMIT")
    require(type(receipts) is list and len(receipts)==len(plan["scopes"]), "RECEIPT_COUNT")
    registry=json.loads(registry_raw)
    catalogs={}
    receipt_hashes=[]
    price_groups=[]
    total_refs=memberships=0
    today=(clock(now)+timedelta(hours=14)).date()
    for idx,(scope,obj,row) in enumerate(zip(plan["scopes"],receipts,tail[1:])):
        require(type(obj) is dict and set(obj)=={"schema","scope","operation_id","observed_epoch",
            "review_sha256","registry_sha256","bound_registry_sha256","result","session_reuse_confirmed",*SAFE},
            "RECEIPT_FIELDS")
        require(obj["schema"]==RECEIPT_SCHEMA and obj["scope"]==scope and obj["operation_id"]==row[0]
                and obj["review_sha256"]==digest(plan) and obj["registry_sha256"]==plan["registry_sha256"]
                and obj["session_reuse_confirmed"] is True
                and all(type(obj[k]) is type(v) and obj[k]==v for k,v in SAFE.items()), "RECEIPT_BINDING")
        t=obj["observed_epoch"]
        require(type(t) is int and row[1]<=t<=now and t<plan["deadline_epoch"]
                and (idx+2==len(tail) or t<tail[idx+2][1]), "RECEIPT_TIME")
        bound=BoundScope.from_registry(registry,scope["origin_id"],scope["country_id"],t)
        require(obj["bound_registry_sha256"]==bound.registry_sha256, "RECEIPT_REGISTRY")
        count=validate_result(obj["result"],scope)
        key=scope["origin_id"],scope["country_id"]
        h=digest(obj)
        require(key not in catalogs and h not in receipt_hashes, "RECEIPT_DUPLICATE")
        catalogs[key]=dict(scope=scope, receipt_sha256=h, refs=count, observed_epoch=t)
        receipt_hashes.append(h)
        total_refs+=count
        require(total_refs<=100000,"BATCH_REFERENCE_LIMIT")
        fresh=now+REVIEW_TTL<min(bound.expires,t+86400)
        catalogs[key]["catalog_current_for_planning"]=fresh
        tasks=deque()
        if fresh:
            for ref in obj["result"]["refs"]:
                if date.fromisoformat(ref["date"])<=today:continue
                memberships+=len(ref["advertised_nights"])
                require(memberships<=2000000,"BATCH_MEMBERSHIP_LIMIT")
                tasks.append(dict(**scope,id_price=ref["id_price"],depart_date=ref["date"],
                    advertised_nights=list(ref["advertised_nights"]),catalog_receipt_sha256=h,
                    catalog_observed_epoch=t,**SAFE))
        if tasks:price_groups.append(tasks)
    # Interleave origins; same ID/date across distinct cities is not a duplicate.
    queues=deque(price_groups);price_tasks=[]
    while queues:
        q=queues.popleft();price_tasks.append(q.popleft())
        if q:queues.append(q)
    return dict(schema=BATCH_SCHEMA, classification="LAB_REPLAY_ONLY_NOT_OFFERS",
                previous_rows=plan["previous_rows"], previous_rows_sha256=plan["previous_rows_sha256"],
                previous_chain_sha256=plan["previous_chain_sha256"], review_sha256=digest(plan),
                rows=len(after_rows),rows_sha256=digest(after_rows),request_count=len(tail),
                receipt_sha256=receipt_hashes,catalogs=list(catalogs.values()),
                price_tasks=price_tasks,duration_memberships=memberships, **SAFE)
