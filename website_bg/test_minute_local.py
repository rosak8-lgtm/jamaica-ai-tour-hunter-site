import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from website_bg.minute_local import tick, offline_guard

class MinuteLocalTests(unittest.TestCase):
    def test_only_website_cache_target(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            (home/".local/state").mkdir(parents=True)
            called=[]
            def refresh(root,source,registry,directory):
                called.append((root,source,registry,directory))
                return {"status":"NO_FRESH_EVIDENCE","feed":{"previews":[]}}
            staged=[]
            def stage(root,registry,directory,obj):
                staged.append((root,registry,directory,obj))
                return {"status":"NO_FRESH_EVIDENCE","candidate_rows":0}
            out=tick(home,refresh,stage)
            self.assertEqual(staged,[(called[0][0],called[0][2],called[0][3],
                                      {"status":"NO_FRESH_EVIDENCE","feed":{"previews":[]}})])
            self.assertEqual(out["stage_status"],"NO_FRESH_EVIDENCE")
            self.assertEqual(out["staged_rows"],0)
            self.assertEqual(called,[(home/".local/state/jamaica-website-engine",
                home/".local/share/jamaica-oracle-catalog",
                home/".local/state/jamaica-multi-city-preflight/registry.json",
                home/".local/share/jamaica-oracle-catalog/site/destination-directory.json")])
            self.assertEqual(out["candidate_rows"],0)
            self.assertFalse(out["publication_allowed"])
            self.assertEqual(out["provider_requests"],0)
            self.assertEqual((called[0][0].stat().st_mode&0o777),0o700)
            self.assertFalse(called[0][1].exists())
    def test_symlink_parent_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            (home/".local").mkdir()
            (home/"other").mkdir()
            (home/".local/state").symlink_to(home/"other",target_is_directory=True)
            with self.assertRaisesRegex(ValueError,"CACHE_PARENT"):tick(home,lambda *a:None)
    def test_python_audit_denies_network_and_subprocess(self):
        for event in ("socket.__new__","socket.connect","socket.getaddrinfo","subprocess.Popen","os.system","os.exec"):
            with self.assertRaisesRegex(RuntimeError,"WEBSITE_LOCAL_ONLY"):offline_guard(event,())
        offline_guard("open",())
        code="import sys,socket; from website_bg.minute_local import offline_guard; sys.addaudithook(offline_guard); socket.socket()"
        p=subprocess.run([sys.executable,"-B","-c",code],capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn("WEBSITE_LOCAL_ONLY",p.stderr)
    def test_separate_unit_contract(self):
        root=Path(__file__).parent/"systemd"
        service=(root/"jamaica-website-local-cache.service").read_text()
        timer=(root/"jamaica-website-local-cache.timer").read_text()
        self.assertIn("ExecStart=/usr/bin/python3 -B -m website_bg.minute_local",service)
        self.assertIn("OnUnitInactiveSec=60s",timer)
        self.assertIn("Unit=jamaica-website-local-cache.service",timer)
        self.assertNotIn("jamaica-website-bg-bot-v1",service+timer)
        self.assertNotIn("telegram",service.lower()+timer.lower())

if __name__=="__main__":unittest.main()
