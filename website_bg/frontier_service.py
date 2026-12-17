"""Private website-owned BG planning service; never executes a search intent.

The worker uses the read-only replay bridge in a separate process. Only the
website's own frontier file is replaced. Shared nonblocking read locks only; no provider requests,
scheduling of provider calls, publication or booking.
"""
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import resource
import stat
import subprocess
import sys
import tempfile

from website_bg.oracle_frontier import SAFE, summary

SCHEMA = "jamaica.website-bg.oracle-frontier.v1"
MAX_BYTES = 48_000_000
TTL = dt.timedelta(minutes=5)
TIMEOUT = 90
UTC = dt.timezone.utc


def utcnow():
    return dt.datetime.now(UTC)


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def private_dir(p):
    s = p.lstat()
    need(p.is_dir() and not p.is_symlink() and p.resolve() == p.absolute()
         and s.st_uid == os.getuid() and stat.S_IMODE(s.st_mode) == 0o700,
         "PRIVATE_FRONTIER_DIRECTORY")


def validate(plan, now):
    need(type(plan) is dict and plan.get("schema") == SCHEMA
         and plan.get("status") in ("PLANNED", "REGISTRY_NOT_CURRENT")
         and all(type(plan.get(k)) is type(v) and plan.get(k) == v
                 for k, v in SAFE.items()), "PLAN_CONTRACT")
    start = dt.datetime.fromisoformat(plan["generated_at_utc"])
    end = dt.datetime.fromisoformat(plan["valid_until_utc"])
    need(start.utcoffset() == dt.timedelta(0) and end.utcoffset() == dt.timedelta(0)
         and start <= now < end and end - start == TTL, "PLAN_EXPIRED_OR_CLOCK")
    for k, cap in (("price_tasks", 100000), ("discovery_tasks", 10000)):
        need(type(plan.get(k)) is list and len(plan[k]) <= cap, "PLAN_TASKS")
    need(plan["status"] != "REGISTRY_NOT_CURRENT" or not
         (plan["price_tasks"] or plan["discovery_tasks"]), "REGISTRY_EXPIRED_TASKS")
    return plan


def hold(reason, now):
    return dict(status="HOLD_LOCAL_FRONTIER", reason=reason, **SAFE,
                checked_at_utc=now.isoformat(), price_tasks=[], discovery_tasks=[])


def _child_limits():
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_BYTES, MAX_BYTES))
    resource.setrlimit(resource.RLIMIT_AS, (768*1024*1024, 768*1024*1024))


def replay_worker(package, stream):
    # New interpreter: the child installs its own permanent read-only audit hook.
    return subprocess.run(
        [sys.executable, "-B", "-I", "-c",
         "import sys;sys.path.insert(0,sys.argv.pop(1));"
         "from website_bg.oracle_frontier import main;sys.exit(main())",
         str(package), "--private-plan"],
        stdout=stream, stderr=subprocess.DEVNULL, timeout=TIMEOUT,
        check=False, preexec_fn=_child_limits).returncode


def _parse(stream, rc, now):
    stream.seek(0)
    raw = stream.read(MAX_BYTES+1)
    need(0 < len(raw) <= MAX_BYTES, "PLAN_SIZE")
    obj = json.loads(raw)
    if rc == 2 and type(obj) is dict and obj.get("status") == "HOLD_REPLAY_BRIDGE":
        reason = obj.get("reason")
        if not isinstance(reason, str) or not re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,80}", reason):
            reason = "REPLAY_HELD"
        return hold(reason, now)
    need(rc == 0, "REPLAY_EXIT")
    return validate(obj, now)


def _write(root, obj):
    data = (json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)+"\n").encode()
    need(len(data) <= MAX_BYTES, "PLAN_SIZE")
    fd, path = tempfile.mkstemp(prefix=".frontier-", dir=root)
    try:
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(path, root/"frontier.json")
        path = None
    finally:
        if path is not None:
            os.unlink(path)


def tick(root, package, *, worker=replay_worker, clock=utcnow):
    need(root.parent.resolve() == root.parent.absolute(), "STATE_PARENT")
    root.mkdir(mode=0o700, exist_ok=True)
    private_dir(root)
    lock = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            # An existing local snapshot may still be valid, but this tick did
            # not refresh it. Never overwrite the other website process's work.
            return summary(hold("WEBSITE_FRONTIER_BUSY", clock()))
        with tempfile.TemporaryFile(dir=root) as stream:
            try:
                rc = worker(package, stream)
                obj = _parse(stream, rc, clock())
            except subprocess.TimeoutExpired:
                obj = hold("REPLAY_TIMEOUT", clock())
            except Exception:
                obj = hold("REPLAY_INVALID_OR_UNREADABLE", clock())
        try:
            _write(root, obj)
        except (OSError, ValueError):
            # Do not claim a replacement happened; consumers must check expiry.
            return summary(hold("FRONTIER_WRITE_FAILED", clock()))
        return summary(obj)
    finally:
        os.close(lock)


def current(root, *, now=None):
    """Only fresh snapshots are exposed to a future private caller."""
    now = now or utcnow()
    try:
        private_dir(root)
        with os.fdopen(os.open(root/"frontier.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            s = os.fstat(f.fileno())
            need(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid()
                 and stat.S_IMODE(s.st_mode) == 0o600 and s.st_nlink == 1
                 and 0 < s.st_size <= MAX_BYTES, "PRIVATE_SNAPSHOT")
            raw = f.read(MAX_BYTES+1)
            need(len(raw) == s.st_size, "SNAPSHOT_SIZE")
        obj = json.loads(raw)
        if obj.get("status") == "HOLD_LOCAL_FRONTIER":
            return hold("SNAPSHOT_HELD", now)
        return validate(obj, now)
    except Exception:
        return hold("SNAPSHOT_UNAVAILABLE_OR_EXPIRED", now)


def main():
    root = Path.home()/".local/state/jamaica-website-bg-frontier"
    package = Path(__file__).resolve().parent.parent
    try:
        if sys.argv[1:] == ["--current"]:
            result = summary(current(root))
        elif not sys.argv[1:]:
            result = tick(root, package)
        else:
            return 2
    except Exception:
        result = summary(hold("FRONTIER_PREFLIGHT", utcnow()))
    print(json.dumps(result, ensure_ascii=False))
    return 2 if result["status"] == "HOLD_LOCAL_FRONTIER" else 0


if __name__ == "__main__":
    raise SystemExit(main())
