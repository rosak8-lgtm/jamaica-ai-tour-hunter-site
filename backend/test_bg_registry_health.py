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


class MulticityHealthTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.now=datetime(2026,12,12,9,tzinfo=timezone.utc)
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.reg={"schema":"jamaica.origin-registry.v1","classification":"SEARCH_SCOPE_ONLY_NOT_OFFERS",
            "source":"BG_FLTX","observed_at_utc":self.now.isoformat(),
            "cities":{"100510397223":"Иркутск","100510397252":"Красноярск"},
            "countries":{"100410000047":"Египет"},
            "pairs":[{"origin_id":i,"origin":n,"country_id":"100410000047",
                      "country":"Египет","transport_indicator":2}
                     for i,n in (("100510397223","Иркутск"),("100510397252","Красноярск"))]}
        self.path=self.root/"100510397252-100410000047.json"
    def audit(self):
        from scripts.bg_multicity_health import audit
        return audit(self.reg,self.root,now=self.now)
    def write(self):
        import json
        self.path.write_text(json.dumps({"schema":"jamaica.bg-scoped-evidence-staging.v1",
            "classification":"PRIVATE_ONLY_NOT_PUBLIC_OFFERS","origin_id":"100510397252",
            "country_id":"100410000047","records":[
                {"flight":{"flight_checked_at_utc":self.now.isoformat()}},
                {"flight":{"flight_checked_at_utc":(self.now-timedelta(seconds=901)).isoformat()}},
                {"flight":{"flight_checked_at_utc":"bad"}}]}))
        self.path.chmod(0o600)
    def test_missing_city_records_not_market_availability(self):
        r=self.audit()
        self.assertEqual(r["cities"]["Красноярск"]["status"],"NO_STAGED_RECORDS")
        self.assertEqual(r["cities"]["Иркутск"]["status"],"LEGACY_SEPARATE_CONTOUR")
        self.assertFalse(r["execution_allowed"])
        self.assertEqual(r["provider_requests"],0)
    def test_recent_timestamp_does_not_grant_publication(self):
        self.write()
        r=self.audit()["cities"]["Красноярск"]
        self.assertEqual(r["recent_timestamps"],1)
        self.assertEqual(r["expired_timestamps"],1)
        self.assertEqual(r["invalid_timestamps"],1)
        self.assertEqual(r["status"],"RECENT_TIMESTAMPS_REQUIRE_STRICT_PROOF_CHECK")
    def test_expired_registry_blocks_city_even_with_recent_timestamps(self):
        self.write()
        self.reg["observed_at_utc"]=(self.now-timedelta(hours=25)).isoformat()
        r=self.audit()["cities"]["Красноярск"]
        self.assertEqual(r["status"],"REGISTRY_EXPIRED")
        self.assertEqual(r["recent_timestamps"],1)
    def test_unsafe_staging_never_claims_empty_inventory(self):
        self.root.chmod(0o755)
        r=self.audit()
        self.assertEqual(r["scan_status"],"STAGING_MISSING_OR_UNSAFE")
        self.assertEqual(r["cities"]["Красноярск"]["status"],"AUDIT_INCOMPLETE")
        self.root.chmod(0o700)


class WorkerCityContractTests(unittest.TestCase):
    def test_ast_does_not_execute_worker_or_expose_literals(self):
        from scripts.bg_worker_city_contract import inspect_source
        raw=b"raise RuntimeError('PRIVATE_TEST_SECRET')\ndef v96_wide_pick():\n    return None\ndef main():\n    v96_wide_pick()\n"
        report=inspect_source(raw)
        self.assertEqual(report["known_definitions"],["v96_wide_pick"])
        self.assertEqual(report["static_callers"],{"v96_wide_pick":["main"]})
        self.assertFalse(report["reviewed_hash_matches"])
        self.assertNotIn("PRIVATE_TEST_SECRET",str(report))
    def test_attempts_are_city_scoped_not_offers(self):
        from scripts.bg_worker_city_contract import attempt_coverage
        f=MulticityHealthTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        state={"schema":"jamaica.site-bot.v1","v84_city_attempts":{
            "100510397252|100410000047":(f.now-timedelta(hours=1)).isoformat(),
            "100510397223|100410000047":(f.now+timedelta(seconds=1)).isoformat(),
            "unknown":"bad"}}
        r=attempt_coverage(f.reg,state,f.now)
        self.assertEqual(r["extra_cities_with_recorded_attempt_2h"],1)
        self.assertEqual(r["invalid_history_entries"],1)
        self.assertEqual(r["unknown_scope_entries"],1)
        self.assertEqual(r["classification"],"RETAINED_ATTEMPT_HISTORY_NOT_SUCCESS_OR_INVENTORY")
        state["v84_city_attempts"]["100510397252|100410000047"]=(f.now-timedelta(hours=3)).isoformat()
        r=attempt_coverage(f.reg,state,f.now)
        self.assertEqual(r["extra_cities_with_recorded_attempt_2h"],0)
        self.assertEqual(r["extra_cities_with_recorded_attempt_24h"],1)


class CityRotationCandidateTests(unittest.TestCase):
    def setUp(self):
        import hashlib
        from unittest.mock import patch
        from scripts import prepare_bg_city_rotation_s35 as p
        self.p=p
        self.raw=("def v104_pick(registry,state,moment,validate,*,expansion_phase):\n"
                  +p.OLD+"\n        return 'productive'\n"
                  +"    return v97_pick(registry,state,moment,validate,expansion_phase=expansion_phase)\n"
                  +"def unchanged():\n    return 42\n").encode()
        self.enterContext(patch.object(p,"REVIEWED_WORKER",hashlib.sha256(self.raw).hexdigest()))
    def test_candidate_only_changes_target_and_preserves_productive_phase(self):
        calls=[]
        def wide(*args):
            calls.append("wide")
            return "city"
        def fallback(*args,**kw):
            calls.append("fallback")
            return "existing"
        ns={"v96_wide_pick":wide,"v97_pick":fallback}
        # Execute only this synthetic source; never import the installed worker.
        exec(self.p.prepare(self.raw),ns)
        choose=ns["v104_pick"]
        self.assertEqual(choose({}, {},None,None,expansion_phase=0),"productive")
        self.assertEqual(choose({}, {},None,None,expansion_phase=1),"city")
        self.assertEqual(choose({}, {},None,None,expansion_phase=2),"existing")
        self.assertEqual(calls,["wide","fallback"])
        self.assertEqual(ns["unchanged"](),42)
        ns["v96_wide_pick"]=lambda *a:None
        self.assertEqual(choose({}, {},None,None,expansion_phase=1),"existing")
    def test_unreviewed_worker_rejected(self):
        with self.assertRaisesRegex(ValueError,"WORKER_REVIEW_REQUIRED"):
            self.p.prepare(self.raw+b"\n")
    def test_same_context_outside_target_rejected(self):
        import hashlib
        from unittest.mock import patch
        raw=self.raw.replace(b"def v104_pick(",b"def unrelated(")+b"\ndef v104_pick():\n    pass\n"
        with patch.object(self.p,"REVIEWED_WORKER",hashlib.sha256(raw).hexdigest()):
            with self.assertRaisesRegex(ValueError,"PATCH_SCOPE"):
                self.p.prepare(raw)


class WorkerRotationAcceptanceTests(unittest.TestCase):
    def setUp(self):
        from scripts import verify_bg_city_rotation_s36 as v
        from scripts import prepare_bg_city_rotation_s35 as p
        import hashlib
        from unittest.mock import patch
        self.v=v
        # Minimal synthetic worker contract: not the installed browser worker.
        self.raw=('''
def v96_wide_pick(registry,state,moment,validate):
    if (moment-datetime.fromisoformat(registry["observed_at_utc"])).total_seconds()>86400:
        return None
    rows=[p for p in registry["pairs"] if p["origin_id"]!=CITY_ID]
    rows=sorted(rows,key=lambda p:(p["country_id"],p["origin_id"]))
    cursor=state.get("cursor",0)
    for offset in range(len(rows)):
        i=(cursor+offset)%len(rows)
        p=rows[i]
        old=_v77_age(state.get("v84_city_attempts",{}).get(p["origin_id"]+"|"+p["country_id"]),moment)
        if old is not None and old<3600:continue
        scope=validate(registry,p["origin_id"],p["country_id"],moment)
        state["cursor"]=(i+1)%len(rows)
        return scope
    return None

def v97_pick(registry,state,moment,validate,*,expansion_phase):
    if expansion_phase%3==2:return v96_wide_pick(registry,state,moment,validate)
    return None

def v104_pick(registry,state,moment,validate,*,expansion_phase):
'''+p.OLD+'''
        pass
    return v97_pick(registry,state,moment,validate,expansion_phase=expansion_phase)

raise RuntimeError("TOP_LEVEL_MUST_NOT_RUN")
''').encode()
        self.enterContext(patch.object(p,"REVIEWED_WORKER",hashlib.sha256(self.raw).hexdigest()))
    def test_isolated_acceptance_and_no_top_level_execution(self):
        result=self.v.verify(self.raw)
        self.assertEqual(result["original"]["wide_selections"],30)
        self.assertEqual(result["candidate"]["wide_selections"],60)
        self.assertEqual(result["candidate"]["unique_cities"],59)
        self.assertTrue(result["expired_registry_rejected"])
        self.assertTrue(result["recent_attempts_blocked"])
        self.assertFalse(result["execution_allowed"])
        self.assertEqual(result["provider_requests"],0)
    def test_unreviewed_worker_and_missing_selector_are_rejected(self):
        with self.assertRaisesRegex(ValueError,"WORKER_REVIEW_REQUIRED"):
            self.v.verify(self.raw+b"\n")
        with self.assertRaisesRegex(ValueError,"SELECTOR_CONTRACT"):
            self.v.selectors(b"def v104_pick(): pass\n")
    def test_selector_import_rejected(self):
        raw=self.raw.replace(b"def v96_wide_pick(registry,state,moment,validate):",
                             b"def v96_wide_pick(registry,state,moment,validate):\n    import os")
        with self.assertRaisesRegex(ValueError,"SELECTOR_CONTRACT"):
            self.v.selectors(raw)


class CandidateRefreshContractTests(unittest.TestCase):
    def setUp(self):
        from scripts import prepare_bg_refresh_s37 as s37
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        self.s37=s37;self.s27=s37.s27
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source=self.root/"s27";self.source.mkdir()
        self.output=self.root/"s37"
        self.publisher=self.root/"publisher.py";self.publisher.write_bytes(b"reviewed publisher")
        self.enterContext(patch.object(self.s27,"REVIEWED_PUBLISHER",self.s27.digest(self.publisher.read_bytes())))
        old=("PINS="+repr({s37.WORKER_PATH:s37.REVIEWED_WORKER,
                         s37.PUBLISHER_PATH:self.s27.OLD_PUBLISHER})+"\n").encode()
        self.enterContext(patch.object(self.s27,"REVIEWED_SHARED",{self.s27.digest(old)}))
        self.shared=old.replace(self.s27.OLD_PUBLISHER.encode(),self.s27.REVIEWED_PUBLISHER.encode())
        self.files={"shared_refresh.py":self.shared,"refresh.py":b"# refresh\n",
                    "coverage_audit.py":b"# audit\n","run_from_lenovo.sh":b"# wrapper\n",
                    "test_shared_refresh.py":b"# tests\n"}
        self.write_source()
    def write_source(self):
        for name,raw in self.files.items():(self.source/name).write_bytes(raw)
        (self.source/"FILES.sha256").write_text("".join(
            self.s27.digest(raw)+"  "+name+"\n" for name,raw in self.files.items()))
    def prepare(self):
        return self.s37.prepare(self.source,self.output,self.publisher)
    def test_separate_package_preserves_original_and_exact_pin(self):
        report=self.prepare()
        self.assertFalse(report["execution_allowed"])
        self.assertEqual(report["provider_requests"],0)
        self.assertEqual((self.source/"shared_refresh.py").read_bytes(),self.shared)
        files=self.s27.read_package(self.output,self.publisher)
        self.assertEqual(files["shared_refresh.py"],self.shared.replace(
            self.s37.REVIEWED_WORKER.encode(),self.s37.CANDIDATE.encode()))
        for name in self.files:
            if name!="shared_refresh.py":self.assertEqual(files[name],self.files[name])
        with self.assertRaises(FileExistsError):self.prepare()
    def test_rehashed_guard_change_is_rejected(self):
        self.files["shared_refresh.py"]+=b"# unexpected guard change\n"
        self.write_source()
        with self.assertRaisesRegex(ValueError,"S27_SOURCE_REVIEW_REQUIRED"):self.prepare()
        self.assertFalse(self.output.exists())
    def test_wrong_pin_placement_is_rejected_even_if_review_hash_matches(self):
        self.files["shared_refresh.py"]=self.shared.replace(
            self.s37.WORKER_PATH.encode(),b"other.py")
        self.write_source()
        self.s27.REVIEWED_SHARED.add(self.s27.digest(self.files["shared_refresh.py"].replace(
            self.s27.REVIEWED_PUBLISHER.encode(),self.s27.OLD_PUBLISHER.encode())))
        with self.assertRaisesRegex(ValueError,"PINS_AST_CONTRACT"):self.prepare()
        self.assertFalse(self.output.exists())


    def test_audit_exact_packages_is_read_only(self):
        self.prepare()
        before={p:p.read_bytes() for d in (self.source,self.output) for p in d.iterdir()}
        report=self.s37.audit(self.source,self.output,self.publisher)
        self.assertEqual(report["status"],"S49_REFRESH_PACKAGE_EQUIVALENCE_PASS")
        self.assertFalse(report["execution_allowed"])
        self.assertEqual(report["provider_requests"],0)
        self.assertEqual(before,{p:p.read_bytes() for d in (self.source,self.output) for p in d.iterdir()})

    def test_audit_rejects_rehashed_support_file(self):
        self.prepare()
        p=self.output/"refresh.py"
        old=self.s27.digest(p.read_bytes())
        p.write_bytes(b"# altered\n")
        manifest=self.output/"FILES.sha256"
        manifest.write_text(manifest.read_text().replace(old,self.s27.digest(p.read_bytes())))
        with self.assertRaisesRegex(ValueError,"CANDIDATE_FILE_CONTENT"):
            self.s37.audit(self.source,self.output,self.publisher)

    def test_audit_rejects_unmanifested_entries_and_same_package(self):
        self.prepare()
        with self.assertRaisesRegex(ValueError,"PACKAGE_NOT_SEPARATE"):
            self.s37.audit(self.source,self.source,self.publisher)
        for directory in (self.source,self.output):
            p=directory/".unexpected"
            p.write_bytes(b"extra")
            with self.assertRaisesRegex(ValueError,"UNMANIFESTED_PACKAGE_ENTRY"):
                self.s37.audit(self.source,self.output,self.publisher)
            p.unlink()


class WorkerDeploymentBundleTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from scripts import prepare_bg_deployment_s38 as b
        self.b=b
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.install=self.root/"installed";self.install.mkdir()
        self.worker=self.install/"site_bot.py";self.worker.write_bytes(b"# original\n")
        self.candidate=self.root/"candidate.py";self.candidate.write_bytes(b"# candidate\n")
        self.output=self.root/"bundle"
        self.other=self.install/"support.py";self.other.write_bytes(b"# support\n")
        self.old=b.digest(self.worker.read_bytes());self.new=b.digest(self.candidate.read_bytes())
        self.enterContext(patch.object(b,"REVIEWED_WORKER",self.old))
        self.enterContext(patch.object(b,"CANDIDATE",self.new))
        self.enterContext(patch.object(b,"prepare",return_value=self.candidate.read_bytes()))
        self.enterContext(patch.object(b,"verify",return_value={"status":"S36_ISOLATED_ACCEPTANCE_PASS"}))
        self.manifest=self.install/"FILES.sha256"
        self.raw=(self.old+"  ./site_bot.py\n"+b.digest(self.other.read_bytes())+" *support.py\n").encode()
        self.manifest.write_bytes(self.raw)
    def stage(self):
        return self.b.stage(self.worker,self.candidate,self.output)
    def test_bundle_has_exact_rollback_and_replacement(self):
        r=self.stage()
        self.assertEqual(r["manifest_entries_verified"],2)
        self.assertFalse(r["execution_allowed"])
        self.assertEqual((self.output/"rollback/site_bot.py").read_bytes(),self.worker.read_bytes())
        self.assertEqual((self.output/"rollback/FILES.sha256").read_bytes(),self.raw)
        self.assertEqual((self.output/"candidate/site_bot.py").read_bytes(),self.candidate.read_bytes())
        self.assertEqual((self.output/"candidate/FILES.sha256").read_bytes(),self.new.encode()+self.raw[64:])
        self.assertEqual(self.manifest.read_bytes(),self.raw)
        with self.assertRaises(FileExistsError):self.stage()
    def test_corrupt_support_file_and_duplicate_entry_fail_closed(self):
        original=self.other.read_bytes()
        self.other.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"MANIFEST_HASH"):self.stage()
        self.other.write_bytes(original)
        self.manifest.write_bytes(self.raw+self.raw.splitlines(keepends=True)[0])
        with self.assertRaisesRegex(ValueError,"MANIFEST_NAME"):self.stage()
        self.assertFalse(self.output.exists())
    def test_candidate_hash_and_installation_output_rejected(self):
        self.candidate.write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError,"WORKER_HASH"):self.stage()
        self.candidate.write_bytes(b"# candidate\n")
        with self.assertRaisesRegex(ValueError,"OUTPUT_INSIDE_INSTALLATION"):
            self.b.stage(self.worker,self.candidate,self.install/"bundle")
        self.assertFalse(self.output.exists())


class GuardedRotationInstallTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from scripts import install_bg_rotation_s39 as i
        self.i=i
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root=self.home/".local/opt/jamaica-website-bg-bot-v1"
        self.root.mkdir(parents=True)
        self.support=self.root/"support.py"
        self.support.write_bytes(b"# unchanged support\n")
        def paired(code):
            manifest=(i.digest(code)+"  site_bot.py\n"+
                      i.digest(self.support.read_bytes())+"  support.py\n").encode()
            return code,manifest
        self.old=paired(b"# old\n")
        self.new=paired(b"# new\n")
        for name,data in zip(("site_bot.py","FILES.sha256"),self.old):
            (self.root/name).write_bytes(data)
            (self.root/name).chmod(0o600)
        self.lock=self.home/".local/state/jamaica-site-bg-bot/lock"
        self.lock.parent.mkdir(parents=True)
        self.lock.touch(mode=0o600)
        self.commands=[]
    def control(self,*args):
        self.commands.append(args)
        if args[:2]==("show",self.i.TIMER):return self.i.SERVICE
        if args[:2]==("show",self.i.SERVICE):
            return str(self.root/"site_bot.py") if "ExecStart" in args else "inactive"
        if args[0]=="is-active":return "active"
        return ""
    def test_pair_replacement_preserves_mode(self):
        self.i.replace_pair(self.root,self.old,self.new)
        self.assertEqual(self.i.pair(self.root),self.new)
        self.assertEqual((self.root/"site_bot.py").stat().st_mode&0o777,0o600)
    def test_second_write_failure_restores_exact_original(self):
        calls=[]
        def write(path,data):
            calls.append(path.name)
            if len(calls)==2:raise OSError("synthetic fault")
            self.i.atomic_write(path,data)
        with self.assertRaises(OSError):
            self.i.replace_pair(self.root,self.old,self.new,write=write)
        self.assertEqual(self.i.pair(self.root),self.old)
    def test_guard_prevents_service_control(self):
        from unittest.mock import patch
        def blocked(home):raise ValueError("REGISTRY_NOT_CURRENT")
        with patch.object(self.i,"contract",return_value=(self.old,self.new)):
            with self.assertRaisesRegex(ValueError,"REGISTRY_NOT_CURRENT"):
                self.i.install(self.home,self.home/"bundle",control=self.control,gate=blocked)
        self.assertEqual(self.commands,[])
        self.assertEqual(self.i.pair(self.root),self.old)
    def test_guard_rechecked_under_lock_and_timer_restored(self):
        from unittest.mock import patch
        checks=[]
        def gate(home):
            checks.append(home)
            if len(checks)==2:raise ValueError("NETWORK_GUARD_NOT_CLEAR")
        with patch.object(self.i,"contract",return_value=(self.old,self.new)):
            with self.assertRaisesRegex(ValueError,"NETWORK_GUARD_NOT_CLEAR"):
                self.i.install(self.home,self.home/"bundle",control=self.control,gate=gate)
        self.assertIn(("stop",self.i.TIMER),self.commands)
        self.assertIn(("start",self.i.TIMER),self.commands)
        self.assertNotIn(("start",self.i.SERVICE),self.commands)
        self.assertEqual(self.i.pair(self.root),self.old)
    def test_success_only_resumes_existing_timer(self):
        from unittest.mock import patch
        with patch.object(self.i,"contract",return_value=(self.old,self.new)):
            result=self.i.install(self.home,self.home/"bundle",control=self.control,gate=lambda _:None)
        self.assertEqual(self.i.pair(self.root),self.new)
        self.assertTrue(result["production_code_changed"])
        self.assertFalse(result["live_search_verified"])
        self.assertNotIn(("start",self.i.SERVICE),self.commands)
        self.assertIn(("start",self.i.TIMER),self.commands)


    def test_post_write_verification_failure_restores_original_pair(self):
        def fail():raise ValueError("synthetic post-write failure")
        with self.assertRaisesRegex(ValueError,"synthetic post-write"):
            self.i.replace_pair(self.root,self.old,self.new,verify=fail)
        self.assertEqual(self.i.pair(self.root),self.old)
        self.assertTrue(self.i.verified_pair(self.root,self.old))

    def test_support_file_changed_during_install_blocks_timer_resume(self):
        from unittest.mock import patch
        original=self.i.replace_pair
        def replace(root,old,new,*,verify):
            def altered():
                self.support.write_bytes(b"# unexpected change\n")
                verify()
            return original(root,old,new,verify=altered)
        with patch.object(self.i,"contract",return_value=(self.old,self.new)), \
             patch.object(self.i,"replace_pair",side_effect=replace):
            with self.assertRaisesRegex(ValueError,"MANIFEST_HASH"):
                self.i.install(self.home,self.home/"bundle",control=self.control,gate=lambda _:None)
        self.assertEqual(self.i.pair(self.root),self.old)
        self.assertIn(("stop",self.i.TIMER),self.commands)
        self.assertNotIn(("start",self.i.TIMER),self.commands)
        self.assertFalse(self.i.verified_pair(self.root,self.old))



    def test_preflight_reports_all_independent_blockers_without_service_mutation(self):
        from unittest.mock import patch
        def control(*args):
            self.assertEqual(args[0],"show")
            self.commands.append(args)
            if args[1]==self.i.TIMER:
                return self.i.SERVICE if "Unit" in args else "inactive"
            return str(self.root/"site_bot.py") if "ExecStart" in args else "inactive"
        def gate(home):raise ValueError("REGISTRY_NOT_CURRENT")
        with patch.object(self.i,"contract",return_value=(self.old,self.new)):
            result=self.i.preflight(self.home,self.home/"bundle",control=control,gate=gate)
        self.assertEqual(result["status"],"S44_HOLD")
        self.assertEqual(result["checks"]["local_gates"],"REGISTRY_NOT_CURRENT")
        self.assertEqual(result["checks"]["timer_active"],"TIMER_NOT_ACTIVE")
        self.assertEqual(result["checks"]["bundle"],"PASS")
        self.assertEqual(len(self.commands),4)
        self.assertFalse(result["execution_allowed"])
        self.assertFalse(result["service_control_performed"])
        self.assertEqual(self.i.pair(self.root),self.old)

    def test_preflight_pass_never_authorizes_execution(self):
        from unittest.mock import patch
        def control(*args):
            self.assertEqual(args[0],"show")
            if args[1]==self.i.TIMER:
                return self.i.SERVICE if "Unit" in args else "active"
            return str(self.root/"site_bot.py") if "ExecStart" in args else "inactive"
        with patch.object(self.i,"contract",return_value=(self.old,self.new)):
            result=self.i.preflight(self.home,self.home/"bundle",control=control,gate=lambda _:None)
        self.assertEqual(result["status"],"S44_CHECKS_PASS_NOT_AUTHORIZATION")
        self.assertTrue(all(v=="PASS" for v in result["checks"].values()))
        self.assertFalse(result["execution_allowed"])
        self.assertFalse(result["production_changed"])
        self.assertEqual(result["provider_requests"],0)

    def test_preflight_redacts_unexpected_errors(self):
        from unittest.mock import patch
        def control(*args):raise OSError("PRIVATE_TOKEN")
        with patch.object(self.i,"contract",side_effect=ValueError("PRIVATE_PATH")):
            result=self.i.preflight(self.home,self.home/"bundle",control=control,gate=lambda _:None)
        self.assertEqual(result["status"],"S44_HOLD")
        self.assertEqual(result["checks"]["bundle"],"REVIEW_REQUIRED")
        self.assertNotIn("PRIVATE",str(result))
        self.assertEqual(result["checks"]["local_gates"],"PASS")


    def stopped_control(self,*args):
        self.assertEqual(args[0],"show")
        self.commands.append(args)
        if args[1]==self.i.TIMER:
            return self.i.SERVICE if "Unit" in args else "inactive"
        return str(self.root/"site_bot.py") if "ExecStart" in args else "inactive"

    def test_stopped_install_never_changes_units(self):
        from unittest.mock import patch
        with patch.object(self.i,"contract",return_value=(self.old,self.new)):
            result=self.i.install_stopped(self.home,self.home/"bundle",
                control=self.stopped_control,gate=lambda _:None)
        self.assertEqual(self.i.pair(self.root),self.new)
        self.assertEqual(len(self.commands),12)
        self.assertTrue(self.i.verified_pair(self.root,self.new))
        self.assertFalse(result["service_control_performed"])
        self.assertFalse(result["live_search_verified"])

    def test_stopped_install_rejects_quarantine_and_stale_registry(self):
        from unittest.mock import patch
        for reason in ("NETWORK_GUARD_NOT_CLEAR","REGISTRY_NOT_CURRENT"):
            def gate(home):raise ValueError(reason)
            with patch.object(self.i,"contract",return_value=(self.old,self.new)):
                with self.assertRaisesRegex(ValueError,reason):
                    self.i.install_stopped(self.home,self.home/"bundle",
                        control=self.stopped_control,gate=gate)
        self.assertEqual(self.commands,[])
        self.assertEqual(self.i.pair(self.root),self.old)

    def test_stopped_install_rechecks_gate_under_lock(self):
        from unittest.mock import patch
        calls=[]
        def gate(home):
            calls.append(home)
            if len(calls)==2:raise ValueError("NETWORK_GUARD_NOT_CLEAR")
        with patch.object(self.i,"contract",return_value=(self.old,self.new)):
            with self.assertRaisesRegex(ValueError,"NETWORK_GUARD_NOT_CLEAR"):
                self.i.install_stopped(self.home,self.home/"bundle",
                    control=self.stopped_control,gate=gate)
        self.assertEqual(len(calls),2)
        self.assertEqual(self.i.pair(self.root),self.old)

    def test_stopped_install_rejects_active_timer_and_rolls_back_on_change(self):
        from unittest.mock import patch
        for threshold in (1,3):
            seen=[]
            def control(*args):
                result=self.stopped_control(*args)
                if args[1]==self.i.TIMER and "ActiveState" in args:
                    seen.append(1)
                    if len(seen)>=threshold:return "active"
                return result
            with patch.object(self.i,"contract",return_value=(self.old,self.new)):
                with self.assertRaisesRegex(ValueError,"TIMER_NOT_INACTIVE"):
                    self.i.install_stopped(self.home,self.home/"bundle",
                        control=control,gate=lambda _:None)
            self.assertEqual(self.i.pair(self.root),self.old)
            self.assertTrue(self.i.verified_pair(self.root,self.old))


class BundleHoldDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from scripts import prepare_bg_deployment_s38 as b
        self.b=b
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
    def inspect(self,raw):
        try:self.b.inspect_manifest(raw,self.root)
        except (OSError,ValueError) as exc:return self.b.hold_report(exc)
        self.fail("Invalid manifest admitted")
    def test_missing_and_mismatched_file_report_line_and_entry(self):
        raw=("0"*64+"  support.py\n").encode()
        r=self.inspect(raw)
        self.assertEqual((r["reason"],r["manifest_line"],r["manifest_entry"]),
                         ("MANIFEST_FILE_MISSING",1,"support.py"))
        (self.root/"support.py").write_bytes(b"changed")
        r=self.inspect(raw)
        self.assertEqual((r["reason"],r["manifest_line"],r["manifest_entry"]),
                         ("MANIFEST_HASH",1,"support.py"))
        self.assertFalse(r["execution_allowed"])
        self.assertEqual(r["provider_requests"],0)
    def test_unsupported_manifest_line_does_not_echo_raw_content(self):
        r=self.inspect(b"secret arbitrary path /private/token\n")
        self.assertEqual(r["reason"],"MANIFEST_LINE")
        self.assertEqual(r["manifest_line"],1)
        self.assertNotIn("secret",str(r))
        self.assertNotIn("manifest_entry",r)
    def test_unknown_exception_is_redacted(self):
        r=self.b.hold_report(ValueError("PRIVATE_SECRET"))
        self.assertEqual(r["reason"],"UNCLASSIFIED_CONTRACT")
        self.assertNotIn("PRIVATE_SECRET",str(r))
        self.assertEqual(self.b.hold_report(FileNotFoundError("/private/token"))["reason"],"FILE_MISSING")
    def test_symlink_manifest_entry_still_rejected(self):
        target=self.root/"target";target.write_bytes(b"data")
        (self.root/"support.py").symlink_to(target)
        r=self.inspect((self.b.digest(b"data")+"  support.py\n").encode())
        self.assertEqual(r["reason"],"MANIFEST_FILE_UNSAFE")


class InstalledManifestMigrationTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from scripts import prepare_bg_deployment_s38 as b
        self.b=b
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.files={name:("# "+name+"\n").encode() for name in b.LEGACY_FILES-b.ARCHIVE_ONLY}
        for name,data in self.files.items():(self.root/name).write_bytes(data)
        self.old=b.digest(self.files["site_bot.py"])
        self.new=b.digest(b"# proposed worker\n")
        self.capture=b.digest(self.files["capture_bg_v148.js"])
        for name,value in (("REVIEWED_WORKER",self.old),("CANDIDATE",self.new),("REVIEWED_CAPTURE",self.capture)):
            self.enterContext(patch.object(b,name,value))
        self.raw="".join((b.digest(self.files[name]) if name in self.files and name!="capture_bg_v148.js" else "0"*64)
                         +"  "+name+"\n" for name in sorted(b.LEGACY_FILES)).encode()
        self.enterContext(patch.object(b,"LEGACY_MANIFEST",b.digest(self.raw)))
    def test_exact_legacy_migration_only_verified_installed_files(self):
        verified=self.b.inspect_manifest(self.raw,self.root)
        self.assertEqual(set(verified),set(self.files))
        self.assertEqual(verified["capture_bg_v148.js"],self.capture)
        replacement=self.b.next_manifest(self.raw)
        self.assertIn((self.capture+"  capture_bg_v148.js").encode(),replacement)
        self.assertIn((self.new+"  site_bot.py").encode(),replacement)
        for name in self.b.ARCHIVE_ONLY:self.assertNotIn(name.encode(),replacement)
        # The replacement itself uses the ordinary strict validation path.
        from unittest.mock import patch
        (self.root/"site_bot.py").write_bytes(b"# proposed worker\n")
        with patch.object(self.b,"REVIEWED_WORKER",self.new):
            self.assertEqual(len(self.b.inspect_manifest(replacement,self.root)),6)
    def test_unknown_capture_never_accepted(self):
        (self.root/"capture_bg_v148.js").write_bytes(b"unknown")
        with self.assertRaisesRegex(ValueError,"CAPTURE_REVIEW_REQUIRED"):
            self.b.inspect_manifest(self.raw,self.root)
    def test_changed_manifest_cannot_use_legacy_exception(self):
        with self.assertRaises(ValueError):self.b.inspect_manifest(self.raw+b"\n",self.root)
    def test_present_archive_file_or_missing_runtime_file_stops(self):
        p=self.root/"README_RU.md"
        p.symlink_to(self.root/"missing")
        with self.assertRaisesRegex(ValueError,"ARCHIVE_FILE_PRESENT"):
            self.b.inspect_manifest(self.raw,self.root)
        p.unlink()
        (self.root/"bg_browser_v148.py").unlink()
        with self.assertRaisesRegex(ValueError,"MANIFEST_FILE_MISSING"):
            self.b.inspect_manifest(self.raw,self.root)

if __name__=="__main__":unittest.main()
