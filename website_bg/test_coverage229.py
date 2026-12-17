import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from website_bg import coverage229 as c


class Queue(unittest.TestCase):
    def setUp(self):
        self.now = c.service.utcnow()
        self.p = dict(schema="jamaica.website-bg.coverage-only.v228", classification="PRIVATE_COVERAGE_ONLY",
                      ledger_rows=292, rows_sha256=c.ROWS, projection_sha256=c.PROJECTION,
                      receipt_hashes_77=list(c.RECEIPTS), completed_prices_77=2, missing_prices_77=1,
                      partial_77=True, controller_repaired=False, network_admission=False,
                      automatic_retry=False, **c.bridge.SAFE, generated_at_utc=self.now.isoformat(),
                      valid_until_utc=(self.now+c.service.TTL).isoformat(), status="PLANNED",
                      fresh_scopes=1, registered_scopes=2,
                      discovery_tasks=[dict(origin_id="a",country_id="b")],
                      price_tasks=[dict(origin_id="a",country_id="c",id_price="p",
                                        depart_date="d",advertised_nights=[3,5])])

    def prepare(self):
        return c.prepare(self.p, self.now)

    def test_separate_contract(self):
        obj = self.prepare()
        self.assertEqual(c.validate_cache(obj,self.now), obj)
        self.assertRaises(ValueError,c.service.validate,obj,self.now)

    def test_strict(self):
        self.p.pop("partial_77")
        self.p.pop("projection_sha256")
        self.p.update(schema=c.service.SCHEMA,replay_chain_sha256="a"*64)
        obj = self.prepare()
        self.assertFalse(c.validate_cache(obj,self.now)["partial_77"])

    def test_expiry(self):
        self.assertRaises(ValueError,c.validate_cache,self.prepare(),self.now+c.service.TTL)

    def test_pins(self):
        for field in ("rows_sha256","receipt_hashes_77","projection_sha256","ledger_rows","missing_prices_77"):
            self.assertRaises(ValueError,c.prepare,dict(self.p,**{field:None}),self.now)

    def test_flags(self):
        for key in (*c.bridge.SAFE,"network_admission","automatic_retry","controller_repaired"):
            self.assertRaises(ValueError,c.prepare,dict(self.p,**{key:True}),self.now)

    def test_duplicates(self):
        for key in ("discovery_tasks","price_tasks"):
            self.assertRaises(ValueError,c.prepare,dict(self.p,**{key:self.p[key]*2}),self.now)

    def test_overlap(self):
        self.p["price_tasks"][0]["country_id"]="b"
        self.assertRaises(ValueError,self.prepare)

    def test_quarantine(self):
        self.p["price_tasks"][0].update(zip(("country_id","id_price","depart_date"),c.bridge.QUARANTINE))
        self.assertRaises(ValueError,self.prepare)

    def test_gap(self):
        self.p["registered_scopes"]=4
        self.assertRaises(ValueError,self.prepare)

    def test_replace_on_hold(self):
        def run(args,stdout,**kw):
            stdout.write(json.dumps(obj).encode())
            return SimpleNamespace(returncode=rc)
        with TemporaryDirectory() as d:
            root=Path(d)/"cache"
            obj,rc=self.prepare(),0
            self.assertEqual(c.refresh(root,run)["duration_memberships"],2)
            obj,rc=c.service.hold("REPLAY_WRITER_ACTIVE",self.now),2
            self.assertEqual(c.refresh(root,run)["reason"],"REPLAY_WRITER_ACTIVE")
            self.assertEqual(json.loads((root/"frontier.json").read_bytes())["price_tasks"],[])
