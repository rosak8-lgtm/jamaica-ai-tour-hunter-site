"""Read-only bridge from the pinned Oracle BG replay to the website frontier.

Never runs a dispatcher, claims a batch, makes a provider request, or publishes.
The private plan returned on stdout is NOT executable and contains no prices.
Run in an isolated Python process; the audit hook remains active until exit.
"""
import argparse
import hashlib
import importlib
import importlib.util
import json
import os
import re
import stat
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SOURCE_PIN = "7f2e607043fc17be8f2aceedc387411048e15db1decc86da4e2e6bd60dd4dbfb"
ROWS_191 = "a1028c2d95fc33c22c0dd1d6e6747a5e42f1ebf56bec07d21e04230c31d1c4f6"
ROWS_196 = "caed1e18d16855788d495ca76cf3bd866dc8c3e72f768b2690c64ee4eb190f64"
CHAIN_51 = "4b93569420725173fc9235e1f89a56d1d40d1756d90a7429a3d496a5cb7ccbab"
QUARANTINE = ("100410419078", "121110244039", "2027-01-11")
SAFE = dict(provider_requests=0, dispatch_allowed=False, publication_allowed=False,
            bookable=False, executable=False)
IDENTICAL_IMPORTS = ("scripts/bg_origin_scope.py", "scripts/bg_registry_health.py",
                     "website_bg/fltx_reference.py")
MAX_RECEIPT_BYTES = 16_000_000
MAX_TOTAL_BYTES = 64_000_000


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canon(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":"), allow_nan=False)+"\n").encode()


def private_dir(path):
    s = path.lstat()
    need(path.resolve() == path.absolute() and stat.S_ISDIR(s.st_mode)
         and s.st_uid == os.getuid() and not s.st_mode & 0o077, "PRIVATE_DIRECTORY")


def read(path, cap=MAX_RECEIPT_BYTES):
    need(path.resolve() == path.absolute(), "PRIVATE_PATH")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        start = os.fstat(f.fileno())
        need(stat.S_ISREG(start.st_mode) and start.st_uid == os.getuid()
             and start.st_nlink == 1 and not start.st_mode & 0o077
             and 0 < start.st_size <= cap, "PRIVATE_FILE")
        raw = f.read(cap+1)
        end = os.fstat(f.fileno())
        need(len(raw) == start.st_size and
             (start.st_size, start.st_mtime_ns, start.st_ctime_ns) ==
             (end.st_size, end.st_mtime_ns, end.st_ctime_ns), "FILE_CHANGED")
    return raw


def readonly_guard(event, args):
    if event == "open":
        flags = args[2]
        need(type(flags) is int and not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT |
             os.O_TRUNC | os.O_APPEND), "READ_ONLY_BRIDGE")
    elif event.startswith(("socket.", "subprocess.", "ctypes.", "os.exec", "os.spawn",
                            "os.posix_spawn", "os.fork")) or event in {
            "os.system", "os.remove", "os.rename", "os.mkdir", "os.rmdir",
            "os.chmod", "os.chown", "os.link", "os.symlink", "os.truncate",
            "os.utime", "os.setxattr", "os.removexattr", "os.kill",
            "os.killpg", "os.chflags", "os.fchmod", "os.fchown",
            "os.ftruncate", "fcntl.flock", "fcntl.lockf", "fcntl.fcntl"}:
        raise RuntimeError("READ_ONLY_BRIDGE")


def verify_sources(dest, package_root, *, pin=SOURCE_PIN):
    """Verify the entire reviewed controller source set before importing it."""
    private_dir(dest)
    src = dest/"src"
    private_dir(src)
    raw = read(dest/"source-manifest.json", 200000)
    need(sha(raw) == pin, "CONTROLLER_SOURCE_PIN")
    manifest = json.loads(raw)
    need(type(manifest) is dict and 1 <= len(manifest) <= 200, "MANIFEST_SHAPE")
    for name, digest in manifest.items():
        need(type(name) is str and re.fullmatch(r"(?:[A-Za-z0-9_-]+/)?[A-Za-z0-9_-]+\.py", name)
             and type(digest) is str and re.fullmatch("[a-f0-9]{64}", digest), "SOURCE_NAME")
    expected_dirs = {str(Path(n).parent) for n in manifest if "/" in n}
    actual = set()
    dirs = set()
    for p in src.rglob("*"):
        rel = str(p.relative_to(src))
        need(not p.is_symlink(), "SOURCE_SYMLINK")
        if p.is_dir():
            private_dir(p)
            dirs.add(rel)
        else:
            actual.add(rel)
            need(rel in manifest and sha(read(p)) == manifest[rel], "SOURCE_HASH")
    need(actual == set(manifest) and dirs == expected_dirs, "SOURCE_SET")
    for name in IDENTICAL_IMPORTS:
        need(sha((package_root/name).read_bytes()) == manifest.get(name), "IMPORT_VERSION_MISMATCH")
    return src


def baseline(replay):
    rows, chain = replay["rows"], replay["chain"]
    need(len(rows) >= 198 and len(chain) >= 52, "HISTORY_TOO_SHORT")
    need(sha(canon(rows[:191])) == ROWS_191 and sha(canon(rows[:196])) == ROWS_196
         and sha(canon(chain[:51])) == CHAIN_51, "HISTORY_PREFIX")
    need(replay["gate"][1:] == (rows[-1][1], None, None)
         and rows[190][4] == "UNCERTAIN" and QUARANTINE in replay["active_country_seen"],
         "GATE_OR_INCIDENT")


def price_references(replay, read_fn=read):
    """Use only metrics from exact replay-linked country receipts.

    Legacy receipts without duration metrics cannot improve duration-level
    ranking. Do not infer them from a list-wide minimum.
    """
    result, seen, total, ignored = [], set(), 0, 0
    for i, entry in enumerate(replay["chain"]):
        directory = replay["target"] if i == 0 else replay["target"]/f"continuation-{i:04d}"
        for j, digest in enumerate(entry.get("receipt_sha256", []), 1):
            raw = read_fn(directory/f"price-{j:02d}.json")
            need(sha(raw) == digest and digest not in seen, "PRICE_RECEIPT_LINK")
            seen.add(digest)
            obj = json.loads(raw)
            route = obj["route"]
            if (obj["price_result"].get("duration_price_metrics_v1") is None
                    or not all(k in route for k in ("country_id", "country", "advertised_nights"))):
                ignored += 1
                continue
            total += len(raw)
            need(total <= MAX_TOTAL_BYTES, "PRICE_REFERENCE_SIZE")
            result.append(raw)
    return result, ignored


def snapshot(replay_fn, ledger_fn, registry_fn, *, now, check=baseline):
    """Replay once; reject a moving ledger or registry before emitting a plan."""
    from website_bg.controller_frontier import make_plan
    initial = registry_fn()
    replay = replay_fn()
    check(replay)
    price_bytes, ignored = price_references(replay)
    plan = make_plan(json.loads(initial), replay, now=now, price_receipts=price_bytes)
    need(ledger_fn(replay["target"]) == (replay["gate"], replay["rows"]), "HISTORY_ADVANCED")
    need(registry_fn() == initial, "REGISTRY_CHANGED")
    plan.update(SAFE, schema="jamaica.website-bg.oracle-frontier.v1",
                generated_at_utc=now.isoformat(),
                valid_until_utc=(now+timedelta(minutes=5)).isoformat(),
                ledger_rows=len(replay["rows"]),
                replay_chain_sha256=sha(canon(replay["chain"])),
                rows_sha256=sha(canon(replay["rows"])),
                registry_sha256=sha(initial),
                duration_metric_receipts=len(price_bytes),
                unrankable_legacy_receipts=ignored)
    return plan


def run(home, package_root):
    dest = home/".local/share/jamaica-bg-resume-191"
    registry = home/".local/state/jamaica-multi-city-preflight/registry.json"
    private_dir(registry.parent)
    src = verify_sources(dest, package_root)
    sys.path.insert(0, str(src))
    spec = importlib.util.find_spec("continue_batch")
    need(spec is not None and spec.origin == str(src/"continue_batch.py"), "CONTROLLER_IMPORT_SCOPE")
    c = importlib.import_module("continue_batch")
    need(Path(c.__file__).resolve() == src/"continue_batch.py", "CONTROLLER_IMPORT_SCOPE")
    root = home/c.b.ROOT
    now = datetime.now(timezone.utc)
    plan = snapshot(lambda: c.verify(root, int(now.timestamp())), c.ledger_state,
                    lambda: read(registry, 8_000_000), now=now)
    verify_sources(dest, package_root)
    need(datetime.now(timezone.utc) < now+timedelta(minutes=5), "REPLAY_TOO_SLOW")
    return plan


def summary(plan):
    return {**{k: v for k,v in plan.items() if k not in ("price_tasks","discovery_tasks")},
            "price_tasks": len(plan["price_tasks"]),
            "discovery_tasks": len(plan["discovery_tasks"]),
            "duration_memberships": sum(len(x["advertised_nights"]) for x in plan["price_tasks"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-plan", action="store_true")
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.addaudithook(readonly_guard)
    try:
        plan = run(Path.home(), Path(__file__).resolve().parent.parent)
        print(json.dumps(plan if args.private_plan else summary(plan), ensure_ascii=False,
                         allow_nan=False))
    except Exception as exc:
        reason = str(exc)
        print(json.dumps(dict(status="HOLD_REPLAY_BRIDGE",
                              reason=reason if re.fullmatch("[A-Z][A-Z0-9_]{1,80}",reason)
                              else type(exc).__name__, **SAFE)))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
