"""S03: owner-controlled ANEX site bridge. No operator requests or booking.

Internal Jamaica contract, NOT an ANEX API specification. A trusted, reviewed
live producer must write the private file; offline A01-A06 outputs do not qualify.
"""
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone, date

SCHEMA = "jamaica.anex-site-private.v1"
PUBLIC_SCHEMA = "jamaica.anex-reference-catalog.v1"
FLAGS = ("flight_filter_verified", "no_stop_sale_filter_verified",
         "cheapest_eligible_selected", "outbound_transfer_confirmed",
         "return_transfer_confirmed", "recalculated_total_observed",
         "mandatory_fees_included", "same_itinerary_verified")
LABELS = ("origin", "country", "hotel", "room", "resort")
MAX_ROWS = 5000
MAX_BYTES = 8_000_000

def empty(now):
    return {"schema": PUBLIC_SCHEMA, "refreshed_at_utc": now.astimezone(timezone.utc).isoformat(),
            "source_verified": False, "publication_approved": False,
            "bookable": False, "quote_verified": False, "previews": []}

def stamp(value):
    if not isinstance(value, str):
        return None
    try:
        t = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return t if t.tzinfo is not None else None
    except ValueError:
        return None

def clean(value):
    return (isinstance(value, str) and 1 <= len(value) <= 200 and value == value.strip()
            and not any(ord(c) < 32 or c in "<>{}" for c in value))

def row_projection(row, now):
    if not isinstance(row, dict) or row.get("provider") != "ANEX":
        return None
    if row.get("evidence_type") != "AUTHORIZED_LIVE_OPERATOR_RESPONSE" or row.get("synthetic") is not False:
        return None
    if row.get("party") != {"adults": 2, "children": 0, "child_ages": []}:
        return None
    if any(row.get(k) is not False for k in ("booked", "reserved", "payment_required")):
        return None
    if not all(clean(row.get(k)) for k in LABELS):
        return None
    key = row.get("offer_key")
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,200}", key):
        return None
    n, p = row.get("nights"), row.get("final_total_rub")
    if type(n) is not int or not 3 <= n <= 180 or type(p) is not int or not 0 < p <= 10_000_000:
        return None
    if row.get("currency") != "RUB" or (row["country"] == "Вьетнам" and n in (45, 60)):
        return None
    try:
        depart = date.fromisoformat(row["depart_date"])
        if depart.isoformat() != row["depart_date"] or depart <= now.astimezone(timezone.utc).date():
            return None
    except (KeyError, ValueError, TypeError):
        return None
    t = stamp(row.get("observed_at_utc"))
    if t is None or not -30 <= (now-t).total_seconds() <= 900:
        return None
    evidence = row.get("evidence")
    if not isinstance(evidence, dict) or not all(evidence.get(k) is True for k in FLAGS):
        return None
    observed = t.astimezone(timezone.utc).isoformat()
    identity = [key, row["origin"], row["country"], row["hotel"], row["room"], row["resort"], row["depart_date"], n]
    pid = "an_" + hashlib.sha256(json.dumps(identity, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:24]
    return {"id": pid, **{k: row[k] for k in LABELS}, "depart_date": row["depart_date"], "nights": n,
            "status": "ANEX_RECALCULATED_PRICE_REFERENCE_ONLY", "price_source": "ANEX_AGENT_RECALCULATION",
            "price_reference_party": "TWO_ADULTS", "price_reference_rub": p, "price_observed_at_utc": observed,
            "evidence": {**{k: True for k in FLAGS}, "evidence_type": "AUTHORIZED_LIVE_OPERATOR_RESPONSE",
                         "synthetic": False, "observed_at_utc": observed},
            "bookable": False, "quote_verified": False, "availability_verified": False, "flight_verified": False}

def project(payload, *, now, approved=False):
    if now.tzinfo is None:
        raise ValueError("CLOCK_REQUIRED")
    result = empty(now)
    if not approved or not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        return result
    if payload.get("source_verified") is not True or payload.get("publication_approved") is not True:
        return result
    rows = payload.get("rows")
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        return result
    unique, conflicts = {}, set()
    for row in rows:
        item = row_projection(row, now)
        if item is None:
            continue
        pid = item["id"]
        if pid in conflicts:
            continue
        if pid in unique and item != unique[pid]:
            unique.pop(pid)
            conflicts.add(pid)
        else:
            unique[pid] = item
    if unique:
        result.update(source_verified=True, publication_approved=True,
                      previews=sorted(unique.values(), key=lambda r: (r["price_reference_rub"], r["depart_date"], r["id"])))
    return result

def inspect_file(path, *, now, approved=False):
    """Read-only private handoff audit. Return only bounded status and public feed.

    A valid file is not itself proof that an adapter is authorized or live.
    Do not read any private file when the production gate is off.
    """
    result=empty(now)
    if not approved:
        return "PUBLICATION_DISABLED",result
    try:
        parent=path.parent
        st=parent.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:
            return "UNSAFE_DIRECTORY",result
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as stream:
            st=os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077 or st.st_nlink!=1 or not 2<=st.st_size<=MAX_BYTES:
                return "UNSAFE_FILE",result
            raw=stream.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            return "UNSAFE_FILE",result
        payload=json.loads(raw)
        if not isinstance(payload,dict) or payload.get("schema")!=SCHEMA:
            return "INVALID_SCHEMA",result
        if payload.get("source_verified") is not True or payload.get("publication_approved") is not True:
            return "SOURCE_OR_PUBLICATION_UNVERIFIED",result
        rows=payload.get("rows")
        if not isinstance(rows,list) or len(rows)>MAX_ROWS:
            return "INVALID_ROWS",result
        if not rows:
            return "NO_ROWS",result
        result=project(payload,now=now,approved=True)
        if result["previews"]:
            return "FRESH_ADMITTED_ROWS",result
        # Do not infer that all missing rows are expired: check the exact
        # timestamp independently, leaving other validation failures distinct.
        stamps=[stamp(row.get("observed_at_utc")) if isinstance(row,dict) else None for row in rows]
        if all(t is not None and (now-t).total_seconds()>900 for t in stamps):
            return "ALL_TIMESTAMPS_EXPIRED",result
        return "NO_ELIGIBLE_ROWS",result
    except FileNotFoundError:
        return "PRIVATE_HANDOFF_MISSING",empty(now)
    except (OSError,ValueError,TypeError,UnicodeError,OverflowError,RecursionError):
        return "PRIVATE_HANDOFF_INVALID",empty(now)

def project_file(path, *, now, approved=False):
    return inspect_file(path,now=now,approved=approved)[1]
