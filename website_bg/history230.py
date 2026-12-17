"""Locked BG history reader for the website only. Does not invoke a dispatcher."""
from datetime import datetime, timezone
import json
import sys
from types import ModuleType, SimpleNamespace
from website_bg import oracle_frontier as b, partial228

PINS = {
    "continue_batch.py": "011ec69f9a181e36fee98dc7ecd4ec300f0e2611ba3944c9aa8f3f3df2d6cbc2",
    "dispatcher.py": "b1ce7c08cff5f2f62916303c1f34babb3b333c9f53028d5ee52f042ea2c37e50",
    "source-manifest.json": "429dd49afa72081b218e05a27857cf86f24d9cab83e4c2606794238e147d169b",
}
MISSING = ("100410000051", "121110256642", "2027-03-14")


def verified_payload(old, directory):
    b.private_dir(directory)
    payload = {name: b.read(directory / name) for name in PINS}
    b.need(all(b.sha(data) == PINS[name] for name, data in payload.items()), "READER_PIN")
    expected = json.loads(b.read(old / "source-manifest.json"))
    expected["continue_batch.py"] = PINS["continue_batch.py"]
    b.need(expected == json.loads(payload["source-manifest.json"]), "READER_DELTA")
    return payload


def load_readers(payload):
    # Exact bytes only. Both CLI entrypoints remain disabled.
    modules = []
    for file, name in (("continue_batch.py", "continue_batch"), ("dispatcher.py", "_claims230")):
        raw = payload[file]
        b.need(b.sha(raw) == PINS[file] and name not in sys.modules, "READER_IMPORT")
        mod = ModuleType(name)
        sys.modules[name] = mod
        exec(compile(raw, file, "exec"), mod.__dict__)
        modules.append(mod)
    return modules


def check_claims(d, base, replay):
    b.private_dir(base)
    b.private_dir(base / d.PARTIAL_CLAIM)
    b.baseline(replay)
    d.baseline(replay)
    d.check_anchor_receipts(replay)
    d.prior_claims(SimpleNamespace(private=b.private_dir), base, replay)
    rows, chain = replay["rows"], replay["chain"]
    b.need(len(rows) >= 292 and len(chain) >= 78 and chain[77] == d.PARTIAL_ENTRY
           and b.sha(b.canon(rows[:292])) == d.PARTIAL_ROWS
           and b.sha(b.canon(chain[:77])) == d.PARTIAL_PREFIX, "HISTORY_292")
    b.need((len(rows) == 292) == (len(chain) == 78), "HISTORY_SUFFIX")
    if len(rows) == 292:
        b.need(MISSING not in replay["active_country_seen"], "UNRESERVED_AS_COMPLETED")


def held_keys(routes):
    keys = {(r["country_id"], r["id_price"], r["date"]) for r in routes}
    b.need(len(routes) == len(keys) == 3 and MISSING in keys, "HELD_SCOPE")
    return keys


def run(home, package):
    share = home / ".local/share"
    old = share / "jamaica-bg-resume-191"
    registry = home / ".local/state/jamaica-multi-city-preflight/registry.json"
    b.private_dir(registry.parent)
    src = b.verify_sources(old, package)
    payload = verified_payload(old, package / "reader292")
    sys.path.insert(0, str(src))
    c, d = load_readers(payload)
    root = home / c.b.ROOT
    with b.controller_read_lock_wait(root, 0):
        now = datetime.now(timezone.utc)
        replay = c.verify(root, int(now.timestamp()))
        claims = share / "jamaica-bg-dispatcher"
        check_claims(d, claims, replay)
        raw = b.read(replay["target"] / "continuation-0077/review.json", 32768)
        b.need(b.sha(raw) == partial228.REVIEW, "REVIEW_77_CHANGED")
        blocked = held_keys(json.loads(raw)["routes"])
        plan = b.snapshot(lambda: replay, c.ledger_state,
                          lambda: b.read(registry, 8000000), now=now)
        check_claims(d, claims, replay)
        partial228.exclude(plan, blocked)
        plan.update(historical_partial_77=True, completed_prices_77=2, missing_prices_77=1,
                    held_route_count=3, rows_after_292=len(replay["rows"])-292,
                    verified_history_batches=len(replay["chain"]), reader_version=231)
    b.verify_sources(old, package)
    return plan
