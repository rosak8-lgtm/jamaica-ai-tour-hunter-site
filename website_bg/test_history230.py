import unittest
from unittest.mock import Mock, patch
from pathlib import Path
from website_bg import history230 as h, coverage229 as q


class History(unittest.TestCase):
    def setUp(self):
        self.rows = list(range(292))
        self.chain = list(range(78))
        self.d = Mock(PARTIAL_ROWS=h.b.sha(h.b.canon(self.rows)),
                      PARTIAL_PREFIX=h.b.sha(h.b.canon(self.chain[:77])),
                      PARTIAL_ENTRY=77, PARTIAL_CLAIM="claim")
        self.v = dict(rows=self.rows, chain=self.chain, active_country_seen=set())
        self.now = q.service.utcnow()

    def check(self):
        with patch.object(h.b, "baseline"), patch.object(h.b, "private_dir"):
            h.check_claims(self.d, Path("base"), self.v)

    def test_exact(self):
        self.check()
        self.d.prior_claims.assert_called_once()

    def test_suffix(self):
        self.rows.extend(range(292,296))
        self.chain.append(78)
        self.check()

    def test_unlinked_suffix(self):
        self.rows.append(292)
        self.assertRaises(ValueError,self.check)

    def test_prefix(self):
        self.chain[0]=111
        self.assertRaises(ValueError,self.check)

    def test_changed_rows(self):
        self.rows[291]=111
        self.assertRaises(ValueError,self.check)

    def test_wrong_disposition(self):
        self.chain[77]=111
        self.assertRaises(ValueError,self.check)

    def test_unreserved(self):
        self.v["active_country_seen"].add(h.MISSING)
        self.assertRaises(ValueError,self.check)

    def test_claim_failure(self):
        self.d.prior_claims.side_effect=ValueError
        self.assertRaises(ValueError,self.check)

    def test_bad_payload(self):
        self.assertRaises(ValueError,h.load_readers,{"continue_batch.py":b"invalid"})

    def test_routes(self):
        routes=[dict(zip(("country_id","id_price","date"),t)) for t in
                (h.MISSING,("a","b","c"),("d","e","f"))]
        self.assertEqual(len(h.held_keys(routes)),3)
        self.assertRaises(ValueError,h.held_keys,routes[1:]*2)

    def test_cache(self):
        p=dict(schema=q.service.SCHEMA, status="PLANNED", **q.bridge.SAFE,
               generated_at_utc=self.now.isoformat(), valid_until_utc=(self.now+q.service.TTL).isoformat(),
               rows_sha256=q.ROWS, ledger_rows=292, reader_version=230, replay_chain_sha256="a"*64,
               historical_partial_77=True, completed_prices_77=2, missing_prices_77=1,
               held_route_count=3, verified_history_batches=78, rows_after_292=0,
               price_tasks=[],discovery_tasks=[],fresh_scopes=0,registered_scopes=0)
        obj=q.prepare(p,self.now)
        self.assertTrue(obj["partial_77"])
        self.assertEqual(q.validate_cache(obj,self.now),obj)
        for key,val in (("rows_sha256","b"*64),("partial_77",False),("rows_after_292",4)):
            self.assertRaises(ValueError,q.validate_cache,dict(obj,**{key:val}),self.now)
