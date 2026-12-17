"""Private, expiring BG work queues. No partial snapshot enters the normal frontier."""
import json
from pathlib import Path
import re
import subprocess
import sys

from website_bg import frontier_service as service, partial228, oracle_frontier as bridge

ROWS = "0b2ea0dfa2a48d5660bcbf5988352fd78698f516f7c64846631e65f78584e37e"
PROJECTION = "ac6abcb835899203eb9681c7a98bf61b714b04232a9a634d5a62c69bc69c70de"
RECEIPTS = ["2d8e4a44a529f2efcd22e77a5b47c46cc3b2d59193d131e59de8472346f0ae46",
            "91dd1243810ca6d09203d054e94d55c92bc2a1df7bb62626921aa279644df4e1"]
SCHEMA = "jamaica.website-bg.private-queue.v229"
need = bridge.need


def prepare(plan, now):
    partial = plan.get("partial_77") is True
    if "reader_version" in plan:
        need(plan["reader_version"] == 231 and plan["historical_partial_77"] is True
             and not partial and plan["completed_prices_77"] == 2 and plan["missing_prices_77"] == 1
             and plan["held_route_count"] == 3 and plan["verified_history_batches"] >= 78
             and plan["rows_after_292"] == plan["ledger_rows"] - 292 >= 0
             and (plan["rows_after_292"] != 0 or plan["rows_sha256"] == ROWS), "READER_231_PROOF")
    if partial:
        need(plan["schema"] == "jamaica.website-bg.coverage-only.v228"
             and plan["classification"] == "PRIVATE_COVERAGE_ONLY"
             and plan["rows_sha256"] == ROWS and plan["ledger_rows"] == 292
             and plan["projection_sha256"] == PROJECTION and "replay_chain_sha256" not in plan
             and plan["receipt_hashes_77"] == RECEIPTS
             and plan["completed_prices_77"] == 2 and plan["missing_prices_77"] == 1
             and all(plan[k] is False for k in ("network_admission", "automatic_retry", "controller_repaired")),
             "INCIDENT_PROOF_CHANGED")
    else:
        need(plan["schema"] == service.SCHEMA and "partial_77" not in plan
             and "projection_sha256" not in plan and "replay_chain_sha256" in plan,
             "STRICT_REPLAY_REQUIRED")
    service.validate({**plan, "schema": service.SCHEMA}, now)
    need(plan["status"] == "PLANNED", "REGISTRY_NOT_CURRENT")
    scopes, prices = set(), set()
    for task in plan["discovery_tasks"]:
        key = task["origin_id"], task["country_id"]
        need(key not in scopes, "DUPLICATE_DISCOVERY")
        scopes.add(key)
    for task in plan["price_tasks"]:
        key = task["origin_id"], task["country_id"], task["id_price"], task["depart_date"]
        need(key[:2] not in scopes and key not in prices and key[1:] != bridge.QUARANTINE,
             "DUPLICATE_OR_HELD_PRICE")
        prices.add(key)
    need(len(scopes) + plan["fresh_scopes"] == plan["registered_scopes"], "COVERAGE_GAP")
    return dict(plan, schema=SCHEMA, partial_77=partial or "reader_version" in plan, classification="PRIVATE_QUEUE_ONLY",
                network_admission=False, automatic_retry=False, controller_repaired=False)


def child(*, reader=None):
    sys.addaudithook(bridge.readonly_guard)
    try:
        package = Path(__file__).resolve().parent.parent
        if reader is None:
            plan = partial228.run(Path.home(), package, full=True, wait_seconds=0)
        else:
            plan = reader(Path.home(), package)
        obj = prepare(plan, service.utcnow())
    except Exception as exc:
        reason = str(exc)
        obj = service.hold(reason if re.fullmatch("[A-Z][A-Z0-9_]{1,80}", reason)
                           else type(exc).__name__, service.utcnow())
    print(json.dumps(obj, ensure_ascii=False, allow_nan=False))
    return 0 if obj["status"] == "PLANNED" else 2


def validate_cache(obj, now):
    need(obj["schema"] == SCHEMA and obj["classification"] == "PRIVATE_QUEUE_ONLY"
         and type(obj["partial_77"]) is bool and obj["network_admission"] is False
         and obj["automatic_retry"] is False and obj["controller_repaired"] is False, "QUEUE_FORMAT")
    raw = dict(obj)
    if "reader_version" in raw:
        need(raw.pop("partial_77") is True, "INCIDENT_FLAG")
        raw["schema"] = service.SCHEMA
    elif raw["partial_77"]:
        raw.update(schema="jamaica.website-bg.coverage-only.v228", classification="PRIVATE_COVERAGE_ONLY")
    else:
        raw.pop("partial_77")
        raw["schema"] = service.SCHEMA
    return prepare(raw, now)


def refresh(root, worker=subprocess.run, *, history230=False):
    root.mkdir(mode=0o700, exist_ok=True)
    service.private_dir(root)
    with service.tempfile.TemporaryFile(dir=root) as f:
        try:
            entry = ("from website_bg.history230 import run;sys.exit(child(reader=run))"
                     if history230 else "sys.exit(child())")
            proc = worker([sys.executable, "-I", "-B", "-c",
                           "import sys;sys.path.insert(0,sys.argv[1]);from website_bg.coverage229 import child;" + entry,
                           str(Path(__file__).resolve().parent.parent)],
                          stdout=f, stderr=subprocess.DEVNULL, timeout=service.TIMEOUT,
                          preexec_fn=service._child_limits, check=False)
            f.seek(0)
            data = f.read(service.MAX_BYTES+1)
            need(len(data) <= service.MAX_BYTES, "QUEUE_SIZE")
            obj = json.loads(data)
            if proc.returncode == 2 and obj.get("status") == "HOLD_LOCAL_FRONTIER":
                reason = obj.get("reason")
                need(re.fullmatch("[A-Za-z0-9_]{1,80}", reason), "INVALID_REASON")
                obj = service.hold(reason, service.utcnow())
            else:
                need(proc.returncode == 0, "WORKER_EXIT")
                obj = validate_cache(obj, service.utcnow())
                if history230:
                    need(obj.get("reader_version") == 231, "WRONG_READER")
        except Exception:
            obj = service.hold("INVALID_WORKER_OUTPUT", service.utcnow())
    service._write(root, obj)
    return bridge.summary(obj)


def current_summary(root, *, history230):
    try:
        service.private_dir(root)
        obj = json.loads(bridge.read(root/"frontier.json", service.MAX_BYTES))
        if obj.get("status") == "HOLD_LOCAL_FRONTIER":
            reason = obj.get("reason")
            need(type(reason) is str and re.fullmatch("[A-Za-z0-9_]{1,80}",reason), "INVALID_REASON")
            return bridge.summary(service.hold(reason, service.utcnow()))
        if history230:
            need(obj.get("reader_version") == 231, "WRONG_READER")
        return bridge.summary(validate_cache(obj, service.utcnow()))
    except Exception as exc:
        reason = str(exc)
        if not re.fullmatch("[A-Z][A-Z0-9_]{1,80}",reason):
            reason = "QUEUE_UNAVAILABLE"
        return bridge.summary(service.hold(reason, service.utcnow()))


def main(*, history230=False):
    root = Path.home()/".local/state"/("jamaica-website-queue-231" if history230 else "jamaica-website-queue-229")
    if sys.argv[1:] == ["--current"]:
        out = current_summary(root, history230=history230)
    else:
        need(not sys.argv[1:], "ARGUMENTS")
        out = refresh(root, history230=history230)
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["status"] == "PLANNED" else 2
