"""Read-only bridge from the pinned Oracle BG replay to the website frontier.

Never runs a dispatcher, claims a batch, makes a provider request, or publishes.
The private plan returned on stdout is NOT executable and contains no prices.
Run in an isolated Python process; the audit hook remains active until exit.
"""
import argparse
from contextlib import contextmanager, ExitStack
import fcntl
import threading
import time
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
_READ_LOCK = threading.local()

class ReplayHold(ValueError):
    def __init__(self, reason, diagnostic=None):
        super().__init__(reason)
        self.diagnostic = diagnostic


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
    elif event == "fcntl.flock":
        need(args == (getattr(_READ_LOCK, "fd", None), fcntl.LOCK_SH | fcntl.LOCK_NB),
             "READ_ONLY_BRIDGE_LOCK")
    elif event.startswith(("socket.", "subprocess.", "ctypes.", "os.exec", "os.spawn",
                            "os.posix_spawn", "os.fork")) or event in {
            "os.system", "os.remove", "os.rename", "os.mkdir", "os.rmdir",
            "os.chmod", "os.chown", "os.link", "os.symlink", "os.truncate",
            "os.utime", "os.setxattr", "os.removexattr", "os.kill",
            "os.killpg", "os.chflags", "os.fchmod", "os.fchown",
            "os.ftruncate", "fcntl.lockf", "fcntl.fcntl"}:
        raise RuntimeError("READ_ONLY_BRIDGE")


def _shared(fd):
    # Permit only this thread's precise nonblocking shared flock during the
    # syscall. No LOCK_EX, arbitrary fd, unlock syscall or writable file open.
    need(getattr(_READ_LOCK, "fd", None) is None, "READ_LOCK_REENTRANT")
    _READ_LOCK.fd = fd
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise ReplayHold("REPLAY_WRITER_ACTIVE") from exc
    finally:
        _READ_LOCK.fd = None


def _identity(path, fd, directory):
    s = os.fstat(fd)
    before = path.lstat()
    need(path.resolve() == path.absolute() and
         (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode)) and
         (s.st_dev,s.st_ino)==(before.st_dev,before.st_ino) and
         s.st_uid==os.getuid() and not s.st_mode&0o022 and
         (directory or s.st_nlink==1), "CONTROLLER_READ_LOCK_PATH")


@contextmanager
def controller_read_lock(root):
    """Take both existing writer locks in writer order. Never create a lock."""
    outer = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_NONBLOCK)
    inner = None
    try:
        _identity(root, outer, True)
        _shared(outer)
        lock = root/"lock"
        inner = os.open(lock, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        _identity(lock, inner, False)
        _shared(inner)
        # Detect replacement of lock path after acquiring it.
        _identity(root,outer,True)
        _identity(lock,inner,False)
        yield
    finally:
        if inner is not None: os.close(inner)
        os.close(outer)

@contextmanager
def controller_read_lock_wait(root, wait_seconds, *, monotonic=time.monotonic,
                              sleep=time.sleep, lock=controller_read_lock):
    """Retry acquisition only. Never retry replay, repair, or supplier calls."""
    need(type(wait_seconds) is int and 0<=wait_seconds<=480,"READ_WAIT_LIMIT")
    deadline=monotonic()+wait_seconds
    with ExitStack() as stack:
        while True:
            try:
                stack.enter_context(lock(root))
                break
            except ReplayHold as exc:
                if str(exc)!="REPLAY_WRITER_ACTIVE" or monotonic()>=deadline:raise
                sleep(min(5,max(0,deadline-monotonic())))
        yield



TAIL_ERRORS = frozenset(("COUNTRY_PRICE_BATCH_INCOMPLETE","COUNTRY_PRICE_RECEIPTS_INCOMPLETE",
                         "RUNTIME_ACTIVE_OR_LATCHED","RUNTIME_UNMATCHED_ATTEMPTS_OR_PIN"))
PRICE_SCHEMAS = frozenset(("jamaica.bg.shared-runtime.country-price.v1",
                           "jamaica.bg.shared-runtime.country-price.v2-duration-lab",
                           "jamaica.bg.shared-runtime.country-price.v3-wide-lab",
                           "jamaica.bg.shared-runtime.country-price.v4-wide-one-batch"))


def terminal_price_diagnostic(target, gate, rows, *, now, policy_fn, read_fn=read):
    """Aggregate terminal review evidence. NOT a completed replay or recovery."""
    diagnostic = dict(classification="TERMINAL_DIAGNOSTIC_ONLY", history_rows=len(rows),
                      gate_active=gate[2] is not None, gate_latched=gate[3] is not None,
                      state="NON_PRICE_OR_UNLINKED_TERMINAL_REVIEW", **SAFE)
    private_dir(target)
    directories = []
    for p in target.iterdir():
        if p.name.startswith("continuation-"):
            need(re.fullmatch(r"continuation-[0-9]{4}",p.name) is not None, "CONTINUATION_NAME")
            private_dir(p)
            directories.append(p)
    if not directories:
        return diagnostic
    p = max(directories)
    diagnostic["terminal_batch"] = int(p.name.split("-")[1])
    raw = read_fn(p/"review.json",32768)
    dec = json.loads(raw)
    if dec.get("schema") not in PRICE_SCHEMAS:
        return diagnostic
    routes = dec.get("routes")
    need(type(routes) is list and 1<=len(routes)<=3 and
         dec.get("local_new_request_cap")==len(routes)+1 and
         dec.get("batch")==diagnostic["terminal_batch"], "TERMINAL_REVIEW_SHAPE")
    expected = 1+len(routes)
    diagnostic.update(expected_operations=expected, review_sha256=sha(raw))
    prefix = [n for n in range(max(0,len(rows)-expected),len(rows)+1)
              if sha(canon(rows[:n]))==dec.get("previous_rows_sha256")]
    if len(prefix)!=1:
        return diagnostic
    index=prefix[0];tail=rows[index:]
    policy=policy_fn(dec,raw)
    names=sorted(q.name for q in p.iterdir() if q.name.startswith("price-"))
    expected_names=[f"price-{i:02d}.json" for i in range(1,len(routes)+1)]
    require_names=names==expected_names[:len(names)] and len(names)<=len(expected_names)
    for name in names[:len(expected_names)]:
        try: read_fn(p/name)
        except Exception:
            require_names=False
    planned=[("V148","auth","AUTH_COOKIE_302")]+[("V148","price","OK")]*len(routes)
    actual=[tuple(r[2:]) for r in tail]
    outcomes_match=actual==planned[:len(actual)]
    time_match=all(policy.valid_from<=r[1]<policy.valid_until for r in tail)
    gate_pin_match=gate[0]==policy.fingerprint
    receipt_count_matches=len(names)==max(0,len(tail)-1)
    operations={"auth","price","files","countries","hot_feed","browser_get","minprice","fltx_reference"}
    outcomes={"AUTH_COOKIE_302","OK","UNCERTAIN","REDIRECT","HTTP_401","HTTP_403","HTTP_429",
              "HTTP_503","CONTEXT_CLOSE_UNCERTAIN","CLOCK_ROLLBACK","WEBSOCKET_DENIED"}
    diagnostic["terminal_operations"]=[dict(id=r[0],epoch=r[1],operation=r[3] if r[3] in operations else "OTHER",
         outcome=r[4] if r[4] in outcomes else ("PENDING" if r[4] is None else "OTHER")) for r in tail]
    diagnostic["gate_latch_class"]=gate[3] if gate[3] in outcomes else (None if gate[3] is None else "OTHER")
    diagnostic.update(prefix_hash_matches_declared_review=True, declared_prefix_rows=index,
                      actual_operations=len(tail), price_receipts=len(names),
                      receipt_names_and_readability_match=require_names,
                      operation_prefix_matches=outcomes_match, policy_times_match=time_match,
                      gate_pin_matches_review=gate_pin_match,
                      policy_expired=now>=policy.valid_until,
                      review_deadline_epoch=policy.valid_until,
                      review_age_seconds=max(0,now-policy.valid_from))
    if gate[2] is not None or gate[3] is not None:
        state="TERMINAL_GATE_ACTIVE_OR_LATCHED"
    elif not outcomes_match or not time_match or not require_names:
        state="TERMINAL_OPERATION_OR_RECEIPT_MISMATCH"
    elif not tail and not gate_pin_match:
        state="REVIEW_CREATED_POLICY_NOT_ROTATED"
    elif not gate_pin_match:
        state="TERMINAL_POLICY_MISMATCH"
    elif not tail and receipt_count_matches:
        state="REVIEW_ROTATED_NO_REQUEST"
    elif not receipt_count_matches:
        state="RECEIPT_COUNT_MISMATCH"
    elif len(tail)<expected:
        state="TERMINAL_PARTIAL_SUCCESS_PREFIX"
    else:
        state="TERMINAL_BATCH_COMPLETE_NEEDS_FULL_REPLAY"
    diagnostic["state"]=state
    return diagnostic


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


def run(home, package_root, *, wait_seconds=0):
    need(type(wait_seconds) is int and 0<=wait_seconds<=480, "READ_WAIT_LIMIT")
    dest = home/".local/share/jamaica-bg-resume-191"
    registry = home/".local/state/jamaica-multi-city-preflight/registry.json"
    private_dir(registry.parent)
    src = verify_sources(dest, package_root)
    if str(src) not in sys.path: sys.path.insert(0, str(src))
    spec = importlib.util.find_spec("continue_batch")
    need(spec is not None and spec.origin == str(src/"continue_batch.py"), "CONTROLLER_IMPORT_SCOPE")
    c = importlib.import_module("continue_batch")
    need(Path(c.__file__).resolve() == src/"continue_batch.py", "CONTROLLER_IMPORT_SCOPE")
    root = home/c.b.ROOT
    with controller_read_lock_wait(root,wait_seconds):
        now = datetime.now(timezone.utc)
        try:
            plan = snapshot(lambda: c.verify(root, int(now.timestamp())), c.ledger_state,
                            lambda: read(registry, 8_000_000), now=now)
        except Exception as exc:
            reason=str(exc)
            if reason not in TAIL_ERRORS:raise
            try:
                target=root/c.b.RUNTIME
                gate,rows=c.ledger_state(target)
                evidence=terminal_price_diagnostic(target,gate,rows,now=int(now.timestamp()),
                                                   policy_fn=c.reconstruct_policy)
            except Exception:
                evidence=dict(state="TERMINAL_DIAGNOSTIC_UNAVAILABLE",**SAFE)
            raise ReplayHold(reason,evidence) from exc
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
                              else type(exc).__name__, diagnostic=exc.diagnostic if isinstance(exc,ReplayHold) else None, **SAFE)))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
