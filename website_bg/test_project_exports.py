import copy
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from backend import test_bg_scoped_public_projection as fixture
from backend.test_bg_route_first_visual_gate import sample,bundle
from scripts.bg_origin_scope import Scope,IRKUTSK_ID
from website_bg.project_exports import project,LEGACY_FILES

class ExportProjectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.root.chmod(0o700)
        f=fixture.Tests()
        f.setUp()
        self.now=f.now;self.registry=copy.deepcopy(f.reg)
        self.directory={**f.directory,"schema":"jamaica.destination-directory.v1",
                        "updated_at_utc":self.now.isoformat()}
        self.scope_data=copy.deepcopy(f.data)
        cid=self.scope_data["country_id"]
        self.registry["cities"][IRKUTSK_ID]="Иркутск"
        self.registry["pairs"].append(dict(origin_id=IRKUTSK_ID,origin="Иркутск",country_id=cid,
                                          country="Таиланд",transport_indicator=3))
        self.registry_path=self.root/"registry.json"
        self.write(self.registry_path,self.registry)
        self.staging=self.root/"private-bg-scoped-staging";self.staging.mkdir(mode=0o700)
        self.scoped_path=self.staging/(self.scope_data["origin_id"]+"-"+cid+".json")
        self.write(self.scoped_path,self.scope_data)
        p={**sample(),"hotel":"Test Hotel","status":"REFERENCE_PRICE_LIST_ONLY",
           "availability_verified":False,"flight_verified":False}
        p["id"]=Scope(IRKUTSK_ID,"Иркутск",cid,"Таиланд").preview_id(
            p["hotel_id"],p["depart_date"],p["nights"],p["room"])
        route,flight=bundle(p,self.now);when=flight["flight_checked_at_utc"]
        self.legacy_records=[
            [dict(preview=p,source_price_list_id=route["source_price_list_id"],observed_at_utc=when)],
            [dict(preview_id=p["id"],route=route,flight=flight)],
            [dict(preview_id=p["id"],source_price_list_id=route["source_price_list_id"],
                  browser_session_digest=route["browser_session_digest"],observed_at_utc=when,price_total_rub=99000)]]
        self.write_legacy()
    def write(self,path,data):
        path.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
        path.chmod(0o600)
    def write_legacy(self):
        for (name,schema,_),rows in zip(LEGACY_FILES,self.legacy_records):
            self.write(self.root/name,dict(schema=schema,records=rows))
    def run_project(self,now=None):
        return project(self.root,self.directory,self.registry_path,now=now or self.now)
    def test_two_cities_exact_price_proof_and_no_writes(self):
        before={p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result=self.run_project()
        self.assertEqual(result["candidate_rows"],2)
        self.assertEqual(result["legacy_rows"],1)
        self.assertEqual(result["scoped"]["added"],1)
        self.assertEqual({r["origin"] for r in result["feed"]["previews"]},{"Иркутск","Красноярск"})
        self.assertEqual({r["price_reference_rub"] for r in result["feed"]["previews"]},{99000,100000})
        self.assertFalse(result["publication_allowed"]);self.assertFalse(result["booking_allowed"])
        self.assertEqual(result["provider_requests"],0)
        self.assertEqual(before,{p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        self.assertNotIn("browser_session_digest",json.dumps(result))
    def test_expiry_never_revived(self):
        self.assertEqual(self.run_project(self.now+timedelta(minutes=16))["candidate_rows"],0)
        with self.assertRaisesRegex(ValueError,"REGISTRY_NOT_CURRENT"):
            self.run_project(self.now+timedelta(days=2))
    def test_missing_legacy_does_not_block_scoped(self):
        (self.root/LEGACY_FILES[0][0]).unlink()
        r=self.run_project();self.assertEqual(r["legacy_status"],"EXPORT_MISSING")
        self.assertEqual(r["candidate_rows"],1)
    def test_wrong_green_or_price_session_rejected(self):
        self.legacy_records[1][0]["flight"]["back_green"]=False
        self.write_legacy();self.assertEqual(self.run_project()["legacy_rows"],0)
        self.legacy_records[1][0]["flight"]["back_green"]=True
        self.legacy_records[2][0]["browser_session_digest"]="b"*64
        self.write_legacy();self.assertEqual(self.run_project()["legacy_rows"],0)
    def test_conflicting_duplicates_not_published(self):
        self.legacy_records[2].append({**self.legacy_records[2][0],"price_total_rub":199000})
        self.write_legacy();self.assertEqual(self.run_project()["legacy_rows"],0)
    def test_owner_only_exports(self):
        (self.root/LEGACY_FILES[2][0]).chmod(0o644)
        r=self.run_project()
        self.assertEqual(r["legacy_status"],"EXPORT_HOLD")
        self.assertEqual(r["candidate_rows"],1)
    def test_directory_expiry(self):
        self.directory["updated_at_utc"]=(self.now-timedelta(days=8)).isoformat()
        with self.assertRaisesRegex(ValueError,"DIRECTORY_NOT_CURRENT"):self.run_project()
if __name__=="__main__":unittest.main()
