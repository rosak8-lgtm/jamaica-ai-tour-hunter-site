import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from website_bg import oracle_frontier as b
from website_bg.test_controller_frontier import fixture, NOW, VN


class OracleFrontierTests(unittest.TestCase):
    def setup_replay(self, td):
        registry, replay = fixture()
        replay["target"] = Path(td)
        return registry, replay

    def test_stable_private_plan(self):
        with tempfile.TemporaryDirectory() as td:
            registry, replay = self.setup_replay(td)
            raw = b.canon(registry)
            plan = b.snapshot(lambda: replay, lambda _: (replay["gate"],replay["rows"]),
                              lambda: raw, now=NOW, check=lambda _: None)
            self.assertEqual(len(plan["price_tasks"]),3)
            self.assertEqual(len(plan["discovery_tasks"]),8)
            self.assertEqual(plan["ledger_rows"],1)
            self.assertEqual(b.summary(plan)["duration_memberships"],8)
            self.assertFalse(plan["executable"])
            self.assertFalse(plan["publication_allowed"])
            self.assertFalse(plan["dispatch_allowed"])
            self.assertEqual(plan["provider_requests"],0)
            self.assertNotIn("900000",json.dumps(plan))
            self.assertEqual(plan["registry_sha256"],b.sha(raw))

    def test_moving_ledger_holds(self):
        with tempfile.TemporaryDirectory() as td:
            registry,replay=self.setup_replay(td)
            with self.assertRaisesRegex(ValueError,"HISTORY_ADVANCED"):
                b.snapshot(lambda: replay,lambda _: (replay["gate"],[]),lambda: b.canon(registry),
                           now=NOW,check=lambda _: None)

    def test_moving_registry_holds(self):
        with tempfile.TemporaryDirectory() as td:
            registry,replay=self.setup_replay(td)
            with self.assertRaisesRegex(ValueError,"REGISTRY_CHANGED"):
                b.snapshot(lambda:replay,lambda _: (replay["gate"],replay["rows"]),
                           iter([b.canon(registry),b"changed"]).__next__,
                           now=NOW,check=lambda _:None)

    def test_baseline_rejects_synthetic(self):
        _,replay=fixture()
        with self.assertRaisesRegex(ValueError,"HISTORY_TOO_SHORT"):
            b.baseline(replay)

    def test_receipt_links_and_legacy(self):
        with tempfile.TemporaryDirectory() as td:
            _,replay=self.setup_replay(td)
            raw=b.canon(dict(route={},price_result={}))
            p=Path(td)/"price-01.json"
            p.write_bytes(raw);p.chmod(0o600)
            replay["chain"][0]["receipt_sha256"]=[b.sha(raw)]
            self.assertEqual(b.price_references(replay),([],1))
            p.write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError,"PRICE_RECEIPT_LINK"):
                b.price_references(replay)

    def test_no_duplicate_digest(self):
        raw=b.canon(dict(route={},price_result={}))
        replay=dict(target=Path("/not-read"),chain=[dict(receipt_sha256=[b.sha(raw)]*2)])
        with self.assertRaisesRegex(ValueError,"PRICE_RECEIPT_LINK"):
            b.price_references(replay,read_fn=lambda _:raw)

    def test_metric_receipt_ranked(self):
        with tempfile.TemporaryDirectory() as td:
            registry,replay=self.setup_replay(td)
            route=dict(country_id=VN,country="Вьетнам",id_price="121110000002",
                       date="2027-01-13",advertised_nights=[7,10])
            p=dict(status="PRICE_LIST_DETAIL_READ",publishable=False,
                   requires_current_badge_and_two_green_flights=True,
                   duration_price_metrics_v1=[dict(nights=7,two_adult_price_rows=1,
                       lowest_2adult_api_rub=150000)],two_adult_price_rows=1,
                   nights_in_actual_two_adult_reference_rows=[7],lowest_2adult_api_rub=150000,
                   pagination_may_be_incomplete=True)
            raw=b.canon(dict(route=route,price_result=p,session_reuse_confirmed=True,
                    session_hold=None,publication_allowed=False,verified_offers=0,
                    observed_at_utc=NOW.isoformat()))
            path=Path(td)/"price-01.json";path.write_bytes(raw);path.chmod(0o600)
            replay["chain"][0]["receipt_sha256"]=[b.sha(raw)]
            plan=b.snapshot(lambda:replay,lambda _: (replay["gate"],replay["rows"]),
                            lambda:b.canon(registry),now=NOW,check=lambda _:None)
            self.assertEqual(plan["price_tasks"][0]["id_price"],route["id_price"])
            self.assertEqual(plan["duration_metric_receipts"],1)
            self.assertNotIn("150000",json.dumps(plan))

    def test_manifest_pin_and_exact_source_files(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);dest=root/"dest";dest.mkdir(mode=0o700)
            src=dest/"src";src.mkdir(mode=0o700)
            item=src/"continue_batch.py";item.write_bytes(b"pass\n");item.chmod(0o600)
            raw=b.canon({"continue_batch.py":b.sha(b"pass\n")})
            manifest=dest/"source-manifest.json";manifest.write_bytes(raw);manifest.chmod(0o600)
            with patch.object(b,"IDENTICAL_IMPORTS",()):
                self.assertEqual(b.verify_sources(dest,root,pin=b.sha(raw)),src)
                with self.assertRaisesRegex(ValueError,"CONTROLLER_SOURCE_PIN"):
                    b.verify_sources(dest,root,pin="0"*64)
                item.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError,"SOURCE_HASH"):
                    b.verify_sources(dest,root,pin=b.sha(raw))

    def test_readonly_guard_real_process(self):
        code = """
import sys, socket, tempfile, os
from website_bg.oracle_frontier import readonly_guard
sys.addaudithook(readonly_guard)
for fn in (lambda: open('/tmp/jamaica-bridge-no-write','wb'),
           lambda: socket.socket(), lambda: os.system('true')):
    try: fn()
    except (ValueError,RuntimeError): pass
    else: raise AssertionError('not denied')
"""
        proc=subprocess.run([sys.executable,"-B","-c",code],capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr)

    def test_private_read_requires_permissions_and_no_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"file";p.write_bytes(b"data");p.chmod(0o644)
            with self.assertRaisesRegex(ValueError,"PRIVATE_FILE"):
                b.read(p)
            p.chmod(0o600)
            q=Path(td)/"link";q.symlink_to(p)
            with self.assertRaisesRegex(ValueError,"PRIVATE_PATH"):
                b.read(q)
            self.assertEqual(b.read(p),b"data")


if __name__ == "__main__":
    unittest.main()
