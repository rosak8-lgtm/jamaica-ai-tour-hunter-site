"""Synthetic unit fixtures only; never published or sent to a supplier."""
import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from backend import anex_site_handoff as a

class Tests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.row = dict(provider="ANEX", evidence_type="AUTHORIZED_LIVE_OPERATOR_RESPONSE",
                        synthetic=False, party={"adults":2,"children":0,"child_ages":[]},
                        booked=False,reserved=False,payment_required=False,
                        origin="Иркутск",country="Турция",hotel="TEST",room="DBL",resort="TEST",
                        offer_key="test-key-123",nights=7,final_total_rub=123000,currency="RUB",
                        depart_date=(self.now+timedelta(days=7)).date().isoformat(),
                        observed_at_utc=self.now.isoformat(),evidence={k:True for k in a.FLAGS},
                        secret="not-for-publication")
        self.payload = dict(schema=a.SCHEMA,source_verified=True,publication_approved=True,rows=[self.row])
    def project(self, payload=None, approved=True, now=None):
        return a.project(self.payload if payload is None else payload,now=now or self.now,approved=approved)
    def test_valid_whitelist(self):
        r=self.project()["previews"][0]
        self.assertRegex(r["id"],r"^an_[a-f0-9]{24}$")
        self.assertFalse(r["bookable"])
        self.assertFalse(r["availability_verified"])
        self.assertEqual(r["price_reference_rub"],123000)
        self.assertNotIn("secret",r)
        self.assertNotIn("offer_key",r)
    def test_default_off(self):
        self.assertEqual(self.project(approved=False)["previews"],[])
    def test_no_demo(self):
        self.row["synthetic"]=True
        self.assertEqual(self.project()["previews"],[])
    def test_source_gate(self):
        for k in ("source_verified","publication_approved"):
            self.assertEqual(self.project(dict(self.payload,**{k:False}))["previews"],[])
    def test_missing_evidence(self):
        for k in a.FLAGS:
            row=copy.deepcopy(self.row);row["evidence"][k]=False
            self.assertEqual(self.project(dict(self.payload,rows=[row]))["previews"],[])
    def test_stale(self):
        self.assertEqual(self.project(now=self.now+timedelta(seconds=901))["previews"],[])
    def test_side_effect(self):
        for k in ("booked","reserved","payment_required"):
            self.assertEqual(self.project(dict(self.payload,rows=[dict(self.row,**{k:True})]))["previews"],[])
    def test_scope(self):
        for patch in (dict(country="Вьетнам",nights=45),dict(nights=2),dict(currency="USD"),dict(final_total_rub=1.5),dict(party={"adults":1}),dict(depart_date=self.now.date().isoformat())):
            self.assertEqual(self.project(dict(self.payload,rows=[dict(self.row,**patch)]))["previews"],[])
    def test_conflict(self):
        self.assertEqual(self.project(dict(self.payload,rows=[self.row,dict(self.row,final_total_rub=124000)]))["previews"],[])
    def test_exact_duplicates(self):
        self.assertEqual(len(self.project(dict(self.payload,rows=[self.row,self.row]))["previews"]),1)
    def test_private_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"evidence.json"
            path.write_text(json.dumps(self.payload));path.chmod(0o600)
            self.assertEqual(len(a.project_file(path,now=self.now,approved=True)["previews"]),1)
            path.chmod(0o644)
            self.assertEqual(a.project_file(path,now=self.now,approved=True)["previews"],[])
            path.unlink()
            self.assertEqual(a.project_file(path,now=self.now,approved=True)["previews"],[])
    def test_wrong_schema(self):
        self.assertEqual(self.project(dict(self.payload,schema="jamaica.anex.api_contract_replay.v1"))["previews"],[])

    def test_readiness_status_and_no_private_read_when_disabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"evidence.json"
            self.assertEqual(a.inspect_file(path,now=self.now)[0],"PUBLICATION_DISABLED")
            self.assertEqual(a.inspect_file(path,now=self.now,approved=True)[0],"PRIVATE_HANDOFF_MISSING")
            path.write_text(json.dumps(self.payload));path.chmod(0o644)
            self.assertEqual(a.inspect_file(path,now=self.now,approved=True)[0],"UNSAFE_FILE")
            path.chmod(0o600)
            status,feed=a.inspect_file(path,now=self.now,approved=True)
            self.assertEqual(status,"FRESH_ADMITTED_ROWS")
            self.assertEqual(len(feed["previews"]),1)
            status,feed=a.inspect_file(path,now=self.now+timedelta(seconds=901),approved=True)
            self.assertEqual(status,"ALL_TIMESTAMPS_EXPIRED")
            self.assertEqual(feed["previews"],[])

    def test_readiness_distinguishes_empty_invalid_and_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"evidence.json"
            for payload,expected in [
                (dict(self.payload,schema="demo"),"INVALID_SCHEMA"),
                (dict(self.payload,publication_approved=False),"SOURCE_OR_PUBLICATION_UNVERIFIED"),
                (dict(self.payload,rows=[]),"NO_ROWS"),
                (dict(self.payload,rows=None),"INVALID_ROWS"),
                (dict(self.payload,rows=[dict(self.row,synthetic=True)]),"NO_ELIGIBLE_ROWS")]:
                path.write_text(json.dumps(payload));path.chmod(0o600)
                status,feed=a.inspect_file(path,now=self.now,approved=True)
                self.assertEqual(status,expected)
                self.assertEqual(feed["previews"],[])
