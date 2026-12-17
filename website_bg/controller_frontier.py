"""Website-only planning from an in-process verified BG controller replay.

No disk reads, credentials, network, dispatch or offer publication. The caller
must obtain replay from the real pinned continue_batch.verify(), not untrusted
JSON. A valid shape is not proof of authenticity. Catalog freshness is not price
or availability freshness. The current controller provides Irkutsk only.
"""
from collections import Counter, defaultdict, deque
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import re
from zoneinfo import ZoneInfo
from scripts.bg_origin_scope import IRKUTSK_ID
from scripts.bg_registry_health import registry_health, stamp
from website_bg.plan import PRIORITY

TTL = timedelta(hours=24)
MARGIN = timedelta(seconds=1200)
MAX_LISTS = 100000
MAX_MEMBERSHIPS = 2000000
HEX = re.compile(r"[0-9a-f]{64}\Z")
ID = re.compile(r"[0-9]{7,25}\Z")
from website_bg.safety import INCIDENT_QUARANTINE
from website_bg.duration_coverage import summarize
from website_bg.minprice_reference import hints as minprice_hints

def need(condition, reason):
    if not condition:
        raise ValueError(reason)

def fair(groups):
    """Round-robin cities, then countries, prioritizing VN/TH/CN initially."""
    cities = deque(deque(q for _, _, q in sorted(groups[o], key=lambda x: x[:2]))
                   for o in sorted(groups))
    result = []
    while cities:
        city = cities.popleft()
        q = city.popleft()
        result.append(q.popleft())
        if q:
            city.append(q)
        if city:
            cities.append(city)
    return result

def history_priorities(history, replay):
    """Incident-191 history is a rank hint only, tied to the verified prefix.

    It is never a source of catalog tasks. A later verified controller replay
    must contain the unchanged history before this function can use it.
    """
    if history is None:
        return {}, INCIDENT_QUARANTINE
    need(type(history) is dict
         and history.get("schema") == "jamaica.website-bg.historical-recheck-intents.v1"
         and history.get("classification") == "NON_EXECUTABLE_HISTORY_ONLY"
         and history.get("origin_scope") == "IRKUTSK_CONTROLLER_ONLY"
         and all(history.get(k) is False for k in
                 ("executable", "dispatch_allowed", "publication_allowed", "bookable"))
         and all(history.get(k) is True for k in
                 ("requires_current_registry", "requires_fresh_catalog",
                  "requires_operator_admission", "requires_current_visual_proof"))
         and type(history.get("provider_requests")) is int
         and history["provider_requests"] == 0, "HISTORY_SCOPE")
    def digest(value):
        raw = (json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False) + "\n").encode()
        return hashlib.sha256(raw).hexdigest()
    # This version of the history contract is specific to incident 191.
    need(len(replay["rows"]) >= 191 and len(replay["chain"]) >= 48
         and digest(replay["rows"][:191]) == history.get("rows_sha256")
         and digest(replay["chain"][:48]) == history.get("history_chain_sha256"),
         "HISTORY_PREFIX_CHANGED")
    priorities = {"HISTORICAL_REFERENCE": 0,
                  "INTERRUPTED_BATCH_NOT_ATTEMPTED": 1,
                  "HISTORICAL_COVERAGE_GAP": 2,
                  "HISTORICAL_NO_POSITIVE_RESPONSE": 4}
    hints, quarantine = {}, set()
    def identity(row):
        cid, sid, day = row["country_id"], row["id_price"], row["depart_date"]
        need(type(cid) is str and ID.fullmatch(cid) and type(sid) is str and ID.fullmatch(sid)
             and type(day) is str and date.fromisoformat(day).isoformat() == day
             and all(row.get(k) is False for k in
                     ("executable", "dispatch_allowed", "publication_allowed", "bookable"))
             and type(row.get("provider_requests")) is int and row["provider_requests"] == 0,
             "HISTORY_ITEM")
        return IRKUTSK_ID, cid, sid, day
    rows, blocked = history["intents"], history["quarantine"]
    need(type(rows) is list and len(rows) <= MAX_LISTS
         and type(blocked) is list and len(blocked) == 1, "HISTORY_SIZE")
    for row in rows:
        key = identity(row)
        reason = row["reason"]
        need(key not in hints and reason in priorities, "HISTORY_DUPLICATE_OR_REASON")
        hints[key] = priorities[reason], reason
    for row in blocked:
        key = identity(row)
        need(key not in hints and row["reason"] == "INCIDENT_QUARANTINED_NO_AUTOMATIC_RETRY",
             "HISTORY_QUARANTINE")
        quarantine.add(key)
    # Incident identity cannot be changed by an edited local history file.
    need(quarantine == INCIDENT_QUARANTINE,
         "HISTORY_INCIDENT_IDENTITY")
    return hints, quarantine

def reference_priorities(chain, price_receipts, now):
    """Latest measured route/duration reference from trusted Irkutsk replay only."""
    if price_receipts is None:
        return {}
    latest = {}
    for obs in summarize(chain, price_receipts, now=now)["observations"]:
        cid, sid, day = (obs[k] for k in ("country_id", "id_price", "depart_date"))
        need(type(cid) is str and ID.fullmatch(cid) and type(sid) is str and ID.fullmatch(sid)
             and type(day) is str and date.fromisoformat(day).isoformat() == day, "REFERENCE_IDENTITY")
        t = stamp(obs["observed_at_utc"])
        for m in obs["durations"]:
            if m["status"] not in ("REFERENCE_ROWS_OBSERVED", "NO_POSITIVE_REFERENCE_IN_RESPONSE"):
                continue
            key = IRKUTSK_ID, cid, sid, day, m["nights"]
            value = (t, m["historical_minimum_2adult_rub"],
                     m["historical_budget_reference_rows"],
                     obs["pagination_may_be_incomplete"])
            prior = latest.get(key)
            if prior is not None and prior[0] == t:
                need(prior == value, "REFERENCE_TIME_CONFLICT")
            if prior is None or prior[0] < t:
                latest[key] = value
    return latest


def interleave_reference_tasks(tasks, hints, references, special=frozenset()):
    """Interleave evidence, exploration, and sampled over-budget routes.

    All lanes are private, non-executable intent ordering, not live offers.
    A negative sample never excludes a task or proves exhaustion.
    """
    def identity(x):
        return x["origin_id"], x["country_id"], x["id_price"], x["depart_date"]
    def baseline(x):
        return hints.get(identity(x), (3, ""))[0], x["depart_date"], x["id_price"]
    positive, exploration, sampled = [], [], []
    for task in tasks:
        observations = [references.get((*identity(task), n)) for n in task["advertised_nights"]]
        values = [r[1] for r in observations if r is not None and r[1] is not None]
        known_budget = [r for r in observations if r is not None and r[2] is not None]
        budget_hits = [r[1] for r in known_budget if r[2] > 0]
        has_special = any((*identity(task), n) in special for n in task["advertised_nights"])
        if has_special:
            task["special_priority_reason"] = "MINPRICE_EXACT_REFERENCE_ONLY"
        if values:
            task["reference_priority_reason"] = "HISTORICAL_POSITIVE_PRICE_RECHECK_ONLY"
        fully_sampled = (len(known_budget) == len(observations) and
                         all(not r[3] for r in known_budget))
        if budget_hits:
            task["commercial_priority_reason"] = "HISTORICAL_BUDGET_REFERENCE_RECHECK_ONLY"
        elif known_budget:
            task["commercial_priority_reason"] = (
                "SAMPLED_NO_BUDGET_REFERENCE_ONLY" if fully_sampled
                else "INCOMPLETE_BUDGET_EVIDENCE_EXPLORE")
        if budget_hits:
            positive.append(((0, min(budget_hits)), task))
        elif has_special:
            # The current exact minprice hint is still a rank signal only.
            positive.append(((1, min(values, default=float("inf"))), task))
        elif known_budget:
            (sampled if fully_sampled else exploration).append(task)
        elif values:
            # Preserve legacy priority when budget evidence was not recorded;
            # never treat a legacy price as a budget hit.
            positive.append(((2, min(values)), task))
        else:
            exploration.append(task)
    ranked = deque(t for _, t in sorted(positive, key=lambda item: (item[0], baseline(item[1]))))
    other = deque(sorted(exploration, key=baseline))
    measured = deque(sorted(sampled, key=baseline))
    result = deque()
    while ranked or other or measured:
        for lane in (ranked, other, measured):
            if lane:
                result.append(lane.popleft())
    return result


def make_plan(registry, replay, *, now, historical_intents=None, price_receipts=None,
              minprice_snapshot=None):
    need(isinstance(now, datetime) and now.tzinfo is not None, "CLOCK")
    now = now.astimezone(timezone.utc)
    health = registry_health(registry, now)
    flags = dict(classification="CONTROLLER_CATALOG_PLAN_NOT_OFFERS",
                 provider_requests=0, dispatch_allowed=False,
                 publication_allowed=False, bookable=False)
    if health["status"] != "CURRENT":
        return dict(status="REGISTRY_NOT_CURRENT", registered_scopes=health["pairs"],
                    price_tasks=[], discovery_tasks=[], **flags)
    need(stamp(registry["observed_at_utc"]) <= now, "REGISTRY_FUTURE")
    gate, rows, chain = replay["gate"], replay["rows"], replay["chain"]
    need(isinstance(gate, tuple) and len(gate) == 4 and gate[2:] == (None, None)
         and isinstance(rows, list) and bool(rows) and gate[1] == rows[-1][1]
         and rows[-1][1] <= now.timestamp() and isinstance(chain, list)
         and 0 < len(chain) <= 1000, "REPLAY_NOT_QUIET")
    hints, quarantine = history_priorities(historical_intents, replay)
    references = reference_priorities(chain, price_receipts, now)
    special, special_status = set(), "NOT_SUPPLIED"
    if minprice_snapshot is not None:
        try:
            need(type(minprice_snapshot) is tuple and len(minprice_snapshot) == 2, "MINPRICE_INPUT")
            special, special_status = minprice_hints(*minprice_snapshot, now=now)
        except (ValueError, TypeError, OverflowError):
            # Optional ranking input must not suppress normal coverage.
            special_status = "INVALID_REFERENCE_IGNORED"
    matched, held = set(), 0
    sources = replay["country_sources"]
    seen = replay["active_country_seen"]
    need(isinstance(sources, dict) and len(sources) <= 400 and isinstance(seen, set)
         and len(seen) <= MAX_LISTS, "REPLAY_SHAPE")
    proof = Counter()
    for group in chain:
        hashes = group.get("discovery_receipt_sha256", [])
        need(isinstance(hashes, list) and len(hashes) <= 401
             and all(isinstance(h, str) and HEX.fullmatch(h) for h in hashes),
             "REPLAY_PROOF")
        proof.update(hashes)
    pairs = {(p["origin_id"], p["country_id"]): p for p in registry["pairs"]}
    fresh, stale, missing_scope = set(), set(), 0
    price_groups, discovery_groups = defaultdict(list), defaultdict(list)
    list_count = memberships = sampled = 0
    today = now.astimezone(ZoneInfo("Asia/Irkutsk")).date()
    for cid, source in sorted(sources.items()):
        receipt = source["receipt_sha256"]
        need(isinstance(receipt, str) and HEX.fullmatch(receipt)
             and proof[receipt] == 1, "UNLINKED_CATALOG")
        obj = source["record"]
        need(obj["operation"] == "files" and obj["origin_id"] == IRKUTSK_ID
             and obj["session_reuse_confirmed"] is True
             and obj["publication_allowed"] is False
             and type(obj["verified_offers"]) is int and obj["verified_offers"] == 0,
             "CONTROLLER_SCOPE")
        d = obj["result"]
        name = d["country"]
        need(obj["scope"] == {"country_id": cid, "country": name}
             and d["country_id"] == cid and isinstance(d["source_sha256"], str)
             and HEX.fullmatch(d["source_sha256"])
             and all(d[k] is False for k in ("source_authenticity_verified",
                     "network_admission", "publication_allowed")), "CATALOG_SCOPE")
        key = IRKUTSK_ID, cid
        if key not in pairs:
            missing_scope += 1
            continue
        p = pairs[key]
        need(name == p["country"], "REGISTRY_COUNTRY_MISMATCH")
        t = stamp(obj["observed_at_utc"])
        need(t <= now, "CATALOG_FUTURE")
        if now - t + MARGIN >= TTL:
            stale.add(key)
            continue
        fresh.add(key)
        refs = d["refs"]
        need(isinstance(refs, list) and len(refs) <= MAX_LISTS, "CATALOG_LISTS")
        list_count += len(refs)
        need(list_count <= MAX_LISTS, "LIST_LIMIT")
        tasks, identities = [], set()
        for row in refs:
            sid, day, ns = row["id_price"], row["date"], row["advertised_nights"]
            need(row["country_id"] == cid and row["country"] == name
                 and isinstance(sid, str) and ID.fullmatch(sid)
                 and isinstance(day, str) and re.fullmatch(r"20\d{2}-\d{2}-\d{2}", day)
                 and (day, sid) not in identities, "LIST_IDENTITY")
            identities.add((day, sid))
            need(isinstance(ns, list) and 1 <= len(ns) <= 180
                 and all(type(n) is int and 1 <= n <= 180 for n in ns)
                 and len(ns) == len(set(ns)), "NIGHTS")
            memberships += len(ns)
            need(memberships <= MAX_MEMBERSHIPS, "MEMBERSHIP_LIMIT")
            valid = sorted(n for n in ns if n >= 3)
            if date.fromisoformat(day) <= today or not valid:
                continue
            identity = key[0], cid, sid, day
            if identity in quarantine:
                held += 1
                continue
            prior = (cid, sid, day) in seen
            sampled += int(prior)
            tasks.append(dict(origin_id=key[0], origin=p["origin"], country_id=cid,
                              country=name, depart_date=day, id_price=sid,
                              advertised_nights=valid, catalog_observed_at_utc=t.isoformat(),
                              catalog_receipt_sha256=receipt, previously_sampled=prior))
            if identity in hints:
                matched.add(identity)
                tasks[-1]["historical_priority_reason"] = hints[identity][1]
        if tasks:
            price_groups[key[0]].append((PRIORITY.get(name, 3), cid,
                interleave_reference_tasks(tasks, hints, references, special)))
    for key, p in pairs.items():
        if key not in fresh:
            reason = "STALE_CATALOG" if key in stale else "NO_VERIFIED_CATALOG"
            task = dict(origin_id=key[0], origin=p["origin"], country_id=key[1],
                        country=p["country"], reason=reason)
            discovery_groups[key[0]].append((PRIORITY.get(p["country"], 3), key[1],
                                             deque([task])))
    prices, discovery = fair(price_groups), fair(discovery_groups)
    extra = dict(historical_incident_tasks_held=held)
    if minprice_snapshot is not None:
        extra.update(minprice_status=special_status,
                     minprice_unique_hints=len(special),
                     minprice_priority_tasks=sum("special_priority_reason" in t for t in prices))
    if price_receipts is not None:
        extra["reference_priority_tasks"] = sum("reference_priority_reason" in t for t in prices)
        extra["commercial_reference_counts"] = dict(Counter(
            t.get("commercial_priority_reason", "NO_COMPARABLE_BUDGET_EVIDENCE")
            for t in prices))
    if historical_intents is not None:
        extra.update(historical_intents_matched=len(matched),
                     historical_intents_unmatched=len(hints)-len(matched))
    return dict(status="PLANNED", registered_scopes=len(pairs), fresh_scopes=len(fresh),
                stale_scopes=len(stale), sources_not_in_registry=missing_scope,
                known_reservations=len(rows), previously_sampled_tasks=sampled,
                price_tasks=prices, discovery_tasks=discovery, **flags, **extra)
