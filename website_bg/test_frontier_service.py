import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from website_bg import frontier_service as s

NOW = dt.datetime(2026, 12, 17, 14, tzinfo=dt.timezone.utc)

def plan(**kw):
    return dict(schema=s.SCHEMA, status="PLANNED", **s.SAFE,
                generated_at_utc=NOW.isoformat(),
                valid_until_utc=(NOW+s.TTL).isoformat(), price_tasks=[
                    {"advertised_nights":[7,10]}], discovery_tasks=[{}], **kw)

def worker(obj, rc=0):
    def run(package, stream):
        stream.write(json.dumps(obj).encode())
        stream.flush()
        return rc
    return run

class FrontierServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)/"frontier"

    def tick(self, w):
        return s.tick(self.root, Path("."), worker=w, clock=lambda: NOW)

    def test_atomic_valid_snapshot(self):
        out = self.tick(worker(plan()))
        self.assertEqual(out["price_tasks"],1)
        self.assertEqual(out["duration_memberships"],2)
        self.assertEqual(s.current(self.root,now=NOW)["status"],"PLANNED")
        self.assertEqual((self.root/"frontier.json").stat().st_mode&0o777,0o600)
        self.assertEqual(list(self.root.glob(".frontier-*")),[])

    def test_expired_snapshot_not_read(self):
        self.tick(worker(plan()))
        out=s.current(self.root,now=NOW+s.TTL)
        self.assertEqual(out["price_tasks"],[])
        self.assertEqual(out["status"],"HOLD_LOCAL_FRONTIER")

    def test_timeout_replaces_live_plan(self):
        self.tick(worker(plan()))
        def timeout(*args):
            raise subprocess.TimeoutExpired("replay",90)
        out=self.tick(timeout)
        self.assertEqual(out["reason"],"REPLAY_TIMEOUT")
        self.assertEqual(s.current(self.root,now=NOW)["price_tasks"],[])

    def test_bad_flags_not_staged(self):
        obj=plan();obj["dispatch_allowed"]=True
        self.assertEqual(self.tick(worker(obj))["status"],"HOLD_LOCAL_FRONTIER")
        self.assertFalse(s.current(self.root,now=NOW)["dispatch_allowed"])

    def test_child_hold_preserved(self):
        out=self.tick(worker({"status":"HOLD_REPLAY_BRIDGE","reason":"HISTORY_ADVANCED"},2))
        self.assertEqual(out["reason"],"HISTORY_ADVANCED")

    def test_busy_does_not_replace(self):
        self.tick(worker(plan()))
        fd=os.open(self.root,os.O_RDONLY|os.O_DIRECTORY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            out=self.tick(lambda *_:self.fail("worker must not run"))
            self.assertEqual(out["reason"],"WEBSITE_FRONTIER_BUSY")
            self.assertEqual(s.current(self.root,now=NOW)["status"],"PLANNED")
        finally:
            os.close(fd)

    def test_symlink_fails(self):
        p=Path(self.temp.name)/"target";p.mkdir(mode=0o700)
        self.root.symlink_to(p)
        with self.assertRaises(ValueError):
            self.tick(worker(plan()))
        self.assertEqual(s.current(self.root,now=NOW)["status"],"HOLD_LOCAL_FRONTIER")

    def test_registry_not_current_no_tasks(self):
        obj=plan();obj.update(status="REGISTRY_NOT_CURRENT",price_tasks=[],discovery_tasks=[])
        self.assertEqual(self.tick(worker(obj))["status"],"REGISTRY_NOT_CURRENT")

    def test_registry_not_current_with_tasks_held(self):
        obj=plan();obj["status"]="REGISTRY_NOT_CURRENT"
        self.assertEqual(self.tick(worker(obj))["status"],"HOLD_LOCAL_FRONTIER")

    def test_future_clock_and_extended_ttl_rejected(self):
        for key,val in (("generated_at_utc",(NOW+dt.timedelta(seconds=1)).isoformat()),
                        ("valid_until_utc",(NOW+s.TTL+dt.timedelta(seconds=1)).isoformat())):
            obj=plan();obj[key]=val
            self.assertEqual(self.tick(worker(obj))["status"],"HOLD_LOCAL_FRONTIER")

if __name__=="__main__":
    unittest.main()
