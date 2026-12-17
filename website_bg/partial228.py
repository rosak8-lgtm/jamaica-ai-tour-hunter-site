"""Private offline coverage for the expired 77 incident. Never a controller resume."""
import importlib
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import sys

from website_bg import oracle_frontier as bridge

PIN = "a210e27c721e25c8bf788b2a92fd940bd1768b67185a34706f51e7405828f596"
REVIEW = "792266ce29fdb18565b4e25cc7c3e99d31ef4316e332eed4e3f2b374305dc055"
TAIL = [(290, 1797537472, "V148", "auth", "AUTH_COOKIE_302"),
        (291, 1797537595, "V148", "price", "OK"),
        (292, 1797537718, "V148", "price", "OK")]
DEADLINE = 1797538655
need = bridge.need


def evidence(exc, verify):
    # Only the exact pinned verify frame after the original prefix and policy checks.
    tb = exc.__traceback__
    while tb:
        if (tb.tb_frame.f_code is verify.__code__ and tb.tb_lineno == 300
                and str(exc) == "COUNTRY_PRICE_BATCH_INCOMPLETE"):
            return dict(tb.tb_frame.f_locals)
        tb = tb.tb_next
    raise bridge.ReplayHold("UNEXPECTED_REPLAY_FAILURE")


def validate_tail(v, now):
    rows, chain, dec = v["rows"], v["chain"], v["dec"]
    policy, p = v["policy"], v["p"]
    need(v["i"] == len(v["dirs"]) == len(chain) == 77 and v["index"] == 289
         and len(rows) == 292 and rows[289:] == TAIL
         and [r[0] for r in rows] == list(range(1, 293)), "INCIDENT_POSITION")
    need(bridge.sha(v["raw"]) == REVIEW and dec["batch"] == 77
         and dec["previous_rows_sha256"] == bridge.sha(bridge.canon(rows[:289]))
         and dec["previous_chain_sha256"] == bridge.sha(bridge.canon(chain))
         and len(dec["routes"]) == 3 and dec["local_new_request_cap"] == 4,
         "INCIDENT_REVIEW")
    need(v["gate"] == (policy.fingerprint, TAIL[-1][1], None, None)
         and policy.valid_until == DEADLINE <= now
         and all(policy.valid_from <= r[1] < DEADLINE for r in TAIL), "INCIDENT_GATE")
    need(p == v["target"] / "continuation-0077" and
         {x.name for x in p.iterdir()} == {"review.json", "price-01.json", "price-02.json"}
         and bridge.read(p / "review.json", 32768) == v["raw"], "INCIDENT_FILES")


def projection(c, v, now):
    validate_tail(v, now)
    cp, sources, routes = v["cp"], v["country_sources"], v["dec"]["routes"]
    keys = [cp.key(r) for r in routes]
    need(len(set(keys)) == 3 and set(keys).isdisjoint(v["active_country_seen"]),
         "INCIDENT_DUPLICATE")
    hashes = []
    for j, route in enumerate(routes, 1):
        source = cp.validate(route, sources, v["dec"]["review_epoch"], max_days=v["horizon"])
        if j == 3:
            break
        at = TAIL[j][1]
        need(cp.validate(route, sources, at, max_days=v["horizon"]) == source, "SOURCE_DRIFT")
        obj, raw = c.load(v["p"], f"price-{j:02d}.json")
        c.duration.receipt_check(obj, v["filters"][j-1], filtered_schema=v["filtered"])
        _, _, count = c.receipt_check(obj, route, at, now, source)
        hint = obj["price_result"].get("budget_hint_rows", 0)
        need(type(hint) is int and 0 <= hint <= count, "INCIDENT_BUDGET")
        observed = datetime.fromisoformat(obj["observed_at_utc"]).timestamp()
        need(at <= observed < (TAIL[2][1] if j == 1 else DEADLINE), "INCIDENT_RECEIPT_TIME")
        hashes.append(bridge.sha(raw))
    partial = dict(partial_only=True, review_sha256=REVIEW, receipt_sha256=hashes,
                   planned_prices=3, completed_prices=2)
    return dict(rows=v["rows"], gate=v["gate"], target=v["target"],
                chain=v["chain"] + [partial], country_sources=sources,
                active_country_seen=v["active_country_seen"].union(keys[:2])), set(keys)


def exclude(plan, blocked):
    tasks = plan["price_tasks"]
    kept = [x for x in tasks if (x["country_id"], x["id_price"], x["depart_date"]) not in blocked]
    plan["incident_tasks_excluded"] = len(tasks) - len(kept)
    plan["price_tasks"] = kept
    for field, key in (("reference_priority_tasks", "reference_priority_reason"),
                       ("previously_sampled_tasks", "previously_sampled")):
        if field in plan:
            plan[field] = sum(bool(x.get(key)) for x in kept)
    return plan


def run(home, package, *, full=False, wait_seconds=480):
    dest = home / ".local/share/jamaica-bg-resume-191"
    registry = home / ".local/state/jamaica-multi-city-preflight/registry.json"
    bridge.private_dir(registry.parent)
    src = bridge.verify_sources(dest, package)
    path = src / "continue_batch.py"
    need(bridge.sha(bridge.read(path)) == PIN, "VERIFIER_VERSION")
    sys.path.insert(0, str(src))
    c = importlib.import_module("continue_batch")
    need(c.verify.__code__.co_filename == str(path), "VERIFIER_ORIGIN")
    root = home / c.b.ROOT
    with bridge.controller_read_lock_wait(root, wait_seconds):
        now = datetime.now(timezone.utc)
        epoch = int(now.timestamp())
        try:
            replay = c.verify(root, epoch)
            blocked = set()
        except c.GateHold as exc:
            if str(exc) != "COUNTRY_PRICE_BATCH_INCOMPLETE":
                raise
            replay, blocked = projection(c, evidence(exc, c.verify), epoch)
        plan = bridge.snapshot(lambda: replay, c.ledger_state,
                               lambda: bridge.read(registry, 8000000), now=now)
        if blocked:
            validate_tail_files = replay["target"] / "continuation-0077"
            need(bridge.sha(bridge.read(validate_tail_files / "review.json", 32768)) == REVIEW
                 and len(list(validate_tail_files.iterdir())) == 3, "INCIDENT_CHANGED")
            exclude(plan, blocked)
    bridge.verify_sources(dest, package)
    need(0 <= datetime.now(timezone.utc).timestamp() - epoch < 300, "PLAN_CLOCK")
    if full and not blocked:
        return plan
    out = plan if full else bridge.summary(plan)
    out.update(schema="jamaica.website-bg.coverage-only.v228",
               classification="PRIVATE_COVERAGE_ONLY", partial_77=bool(blocked),
               controller_repaired=False, automatic_retry=False, network_admission=False)
    if blocked:
        out["projection_sha256"] = out.pop("replay_chain_sha256")
        out.update(completed_prices_77=2, missing_prices_77=1,
                   receipt_hashes_77=replay["chain"][-1]["receipt_sha256"])
    return out


def main():
    sys.dont_write_bytecode = True
    sys.addaudithook(bridge.readonly_guard)
    try:
        out = run(Path.home(), Path(__file__).resolve().parent.parent)
    except Exception as exc:
        reason = str(exc)
        out = dict(status="COVERAGE_HOLD", reason=reason if re.fullmatch(
            "[A-Z][A-Z0-9_]{1,80}", reason) else type(exc).__name__, **bridge.SAFE)
    print(json.dumps(out, ensure_ascii=False, allow_nan=False))
    return 0 if out["status"] == "PLANNED" else 2


if __name__ == "__main__":
    sys.exit(main())
