import copy
import fcntl
import json
import os
import unittest
from datetime import timedelta
from unittest.mock import patch
from website_bg import test_project_exports as fixture
from website_bg.cache import refresh,current,FILENAME

class WebsiteCacheTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.ExportProjectionTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.root=self.f.root/"jamaica-website-engine"
        self.root.mkdir(mode=0o700)
        self.directory=self.f.root/"directory.json"
        self.f.write(self.directory,self.f.directory)
        self.now=self.f.now

    def run_refresh(self,now=None):
        return refresh(self.root,self.f.root,self.f.registry_path,self.directory,
                       clock=lambda:now or self.now)

    def test_atomic_pair_and_original_time(self):
        before={p:p.read_bytes() for p in self.f.root.rglob("*.json")}
        obj=self.run_refresh()
        self.assertEqual(obj["status"],"READY")
        self.assertEqual(len(obj["feed"]["previews"]),2)
        self.assertEqual(json.loads((self.root/FILENAME).read_text()),obj)
        self.assertEqual((self.root/FILENAME).stat().st_mode&0o777,0o600)
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        self.assertFalse(obj["publication_allowed"])
        self.assertEqual(current(obj,self.now+timedelta(seconds=10)),obj)

    def test_expiry_on_read_and_refresh(self):
        obj=self.run_refresh()
        later=self.now+timedelta(minutes=16)
        self.assertEqual(current(obj,later)["feed"]["previews"],[])
        self.assertEqual(self.run_refresh(later)["status"],"NO_FRESH_EVIDENCE")
        self.assertEqual(json.loads((self.root/FILENAME).read_text())["proof"]["entries"],[])

    def test_expired_registry_replaces_old_pair(self):
        self.run_refresh()
        obj=self.run_refresh(self.now+timedelta(days=2))
        self.assertEqual(obj["status"],"REGISTRY_NOT_CURRENT")
        self.assertEqual(obj["feed"]["previews"],[])
        self.assertEqual(json.loads((self.root/FILENAME).read_text()),obj)

    def test_conflicting_pair_fails_closed(self):
        obj=self.run_refresh()
        bad=copy.deepcopy(obj)
        bad["feed"]["previews"][0]["price_observed_at_utc"]="2026-11-01T00:00:00Z"
        with self.assertRaisesRegex(ValueError,"CACHE_PAIR"):current(bad,self.now)
        bad=copy.deepcopy(obj)
        bad["proof"]["entries"][0]["both_green_planes_seen"]=False
        with self.assertRaisesRegex(ValueError,"CACHE_PROOF"):current(bad,self.now)

    def test_lock_and_failed_replace_preserve_old_snapshot(self):
        self.run_refresh()
        old=(self.root/FILENAME).read_bytes()
        fd=os.open(self.root/"refresh.lock",os.O_RDWR)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):self.run_refresh()
        finally:os.close(fd)
        with patch("website_bg.cache.os.replace",side_effect=OSError("test")):
            with self.assertRaises(OSError):self.run_refresh()
        self.assertEqual((self.root/FILENAME).read_bytes(),old)
        self.assertFalse(list(self.root.glob(".snapshot-*")))

    def test_refuse_wrong_or_linked_root(self):
        wrong=self.f.root/"wrong";wrong.mkdir(mode=0o700)
        with self.assertRaisesRegex(ValueError,"WEBSITE_CACHE_PATH"):
            refresh(wrong,self.f.root,self.f.registry_path,self.directory,clock=lambda:self.now)
        alias=self.f.root/"alias";alias.symlink_to(self.root,target_is_directory=True)
        with self.assertRaises(ValueError):
            refresh(alias,self.f.root,self.f.registry_path,self.directory,clock=lambda:self.now)

if __name__=="__main__":unittest.main()
