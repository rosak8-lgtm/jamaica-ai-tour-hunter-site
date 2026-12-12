import unittest
from datetime import datetime,timedelta,timezone
from scripts.bg_registry_health import report

class Tests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,12,9,tzinfo=timezone.utc)
        self.reg={"schema":"jamaica.origin-registry.v1","classification":"SEARCH_SCOPE_ONLY_NOT_OFFERS",
                  "source":"BG_FLTX","observed_at_utc":(self.now-timedelta(hours=25)).isoformat(),
                  "cities":{"100510397223":"Иркутск"},"countries":{"100410000047":"Египет"},
                  "pairs":[{"origin_id":"100510397223","origin":"Иркутск",
                            "country_id":"100410000047","country":"Египет","transport_indicator":2}]}
        self.state={"schema":"jamaica.site-bot.v1","last_completed_at_utc":(self.now-timedelta(minutes=3)).isoformat()}
    def run_report(self):
        return report(self.reg,self.state,self.now)
    def test_expired_registry_never_authorizes_refresh(self):
        r=self.run_report()
        self.assertEqual(r["registry"]["status"],"EXPIRED")
        self.assertEqual(r["registry"]["irkutsk_pairs"],1)
        self.assertEqual(r["guard"]["status"],"TIME_GATES_CLEAR_ONLY")
        self.assertFalse(r["execution_allowed"])
        self.assertEqual(r["provider_requests"],0)
        self.assertEqual(r["next_step"],"REVIEW_AUTHORIZED_REFRESH_TOOL_CONTRACT")
    def test_rate_quarantine_boundary(self):
        self.state.update(provider_hold_until_utc=(self.now-timedelta(hours=23)).isoformat(),
            provider_last_hold={"http_status":429,"observed_at_utc":(self.now-timedelta(hours=24)).isoformat()})
        self.assertEqual(self.run_report()["guard"]["status"],"RATE_QUARANTINE")
        self.state["provider_hold_until_utc"]=(self.now-timedelta(hours=24)).isoformat()
        self.assertEqual(self.run_report()["guard"]["status"],"TIME_GATES_CLEAR_ONLY")
    def test_auth_hold_never_auto_clears(self):
        self.state.update(provider_hold_until_utc=(self.now-timedelta(days=3)).isoformat(),
            provider_last_hold={"http_status":403,"observed_at_utc":(self.now-timedelta(days=4)).isoformat()})
        self.assertEqual(self.run_report()["guard"]["status"],"AUTH_REVIEW")
    def test_active_hold_and_cooldown(self):
        self.state["provider_hold_until_utc"]=(self.now+timedelta(minutes=2)).isoformat()
        self.assertEqual(self.run_report()["guard"]["status"],"PROVIDER_HOLD")
        del self.state["provider_hold_until_utc"]
        self.state["last_completed_at_utc"]=(self.now-timedelta(seconds=30)).isoformat()
        self.assertEqual(self.run_report()["guard"]["wait_seconds"],90)
    def test_unfinished_network_start_and_bad_clock(self):
        self.state["v108_network_started_utc"]=(self.now-timedelta(seconds=60)).isoformat()
        self.assertEqual(self.run_report()["guard"]["wait_seconds"],540)
        self.state["v108_network_started_utc"]="invalid"
        self.assertEqual(self.run_report()["guard"]["status"],"INVALID_OR_MISSING")
    def test_invalid_registry_duplicate_or_scope(self):
        self.reg["pairs"]*=2
        self.assertEqual(self.run_report()["registry"]["status"],"INVALID_OR_MISSING")
        self.reg["pairs"].pop()
        self.reg["pairs"][0]["country"]="Россия"
        self.assertEqual(self.run_report()["registry"]["status"],"INVALID_OR_MISSING")
    def test_current_registry_not_due(self):
        self.reg["observed_at_utc"]=(self.now-timedelta(hours=1)).isoformat()
        r=self.run_report()
        self.assertEqual(r["registry"]["status"],"CURRENT")
        self.assertEqual(r["next_step"],"NO_DIRECTORY_REFRESH_DUE")
    def test_missing_state_blocks_next_step(self):
        self.state={}
        self.assertEqual(self.run_report()["next_step"],"HOLD_OR_REVIEW_GUARDS")


class RefreshCompatibilityTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from scripts import prepare_bg_refresh_s27 as prep
        self.prep=prep
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source=self.root/"original";self.source.mkdir()
        self.output=self.root/"staged"
        self.publisher=self.root/"publisher.py";self.publisher.write_bytes(b"reviewed publisher")
        self.shared=b"PIN='"+prep.OLD_PUBLISHER.encode()+b"'\n"
        self.files={"shared_refresh.py":self.shared,"refresh.py":b"# refresh\n",
                    "coverage_audit.py":b"# audit\n","run_from_lenovo.sh":b"# wrapper\n",
                    "test_shared_refresh.py":b"# tests\n"}
        for name,raw in self.files.items():(self.source/name).write_bytes(raw)
        self.manifest()
        self.enterContext(patch.object(prep,"REVIEWED_SHARED",{prep.digest(self.shared)}))
        self.enterContext(patch.object(prep,"REVIEWED_PUBLISHER",prep.digest(self.publisher.read_bytes())))
    def manifest(self):
        (self.source/"FILES.sha256").write_text("".join(self.prep.digest(raw)+"  "+name+"\n" for name,raw in self.files.items()))
    def run_prepare(self):
        return self.prep.prepare(self.source,self.output,self.publisher)
    def test_stage_exact_single_pin_and_preserve_original(self):
        r=self.run_prepare()
        self.assertFalse(r["execution_allowed"])
        self.assertEqual(r["provider_requests"],0)
        self.assertEqual((self.source/"shared_refresh.py").read_bytes(),self.shared)
        self.assertEqual((self.output/"shared_refresh.py").read_bytes(),
                         self.shared.replace(self.prep.OLD_PUBLISHER.encode(),self.prep.REVIEWED_PUBLISHER.encode()))
        for name,raw in self.files.items():
            if name!="shared_refresh.py":self.assertEqual((self.output/name).read_bytes(),raw)
        with self.assertRaises(FileExistsError):self.run_prepare()
    def test_unreviewed_publisher_rejected(self):
        self.publisher.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"PUBLISHER_REVIEW_REQUIRED"):self.run_prepare()
        self.assertFalse(self.output.exists())
    def test_manifest_tampering_rejected(self):
        (self.source/"refresh.py").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"MANIFEST_HASH"):self.run_prepare()
        self.assertFalse(self.output.exists())
    def test_rehashed_but_unreviewed_refresh_rejected(self):
        self.files["shared_refresh.py"]+=b"# unexpected change\n"
        (self.source/"shared_refresh.py").write_bytes(self.files["shared_refresh.py"])
        self.manifest()
        with self.assertRaisesRegex(ValueError,"SHARED_REFRESH_REVIEW_REQUIRED"):self.run_prepare()
    def test_symlink_and_path_escape_rejected(self):
        p=self.source/"refresh.py";p.unlink();p.symlink_to(self.publisher)
        with self.assertRaisesRegex(ValueError,"UNSAFE_PACKAGE_FILE"):self.run_prepare()
        p.unlink();p.write_bytes(self.files["refresh.py"])
        with (self.source/"FILES.sha256").open("a") as f:f.write("a"*64+"  ../other\n")
        with self.assertRaisesRegex(ValueError,"MANIFEST_NAME"):self.run_prepare()

if __name__=="__main__":unittest.main()
