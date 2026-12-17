from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from website_bg import partial228 as m


class Partial(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        p = root / "continuation-0077"
        p.mkdir()
        for name in ("review.json", "price-01.json", "price-02.json"):
            (p / name).write_bytes(b"fixture")
            (p / name).chmod(0o600)
        pin = patch.object(m, "REVIEW", m.bridge.sha(b"fixture"))
        pin.start()
        self.addCleanup(pin.stop)
        rows = [(j,) for j in range(1, 290)] + m.TAIL
        chain = [{} for _ in range(77)]
        self.routes = [("c", str(i), "day") for i in range(3)]
        dec = dict(batch=77, routes=self.routes, review_epoch=1797537455,
                   local_new_request_cap=4, previous_rows_sha256=m.bridge.sha(m.bridge.canon(rows[:289])),
                   previous_chain_sha256=m.bridge.sha(m.bridge.canon(chain)))
        self.v = dict(rows=rows, chain=chain, dec=dec, raw=b"fixture", p=p, target=root,
                      i=77, dirs=list(range(77)), index=289, active_country_seen=set(),
                      country_sources={}, filters=[[], [], []], filtered=False, horizon=30,
                      gate=("pin", m.TAIL[-1][1], None, None),
                      policy=SimpleNamespace(fingerprint="pin", valid_from=1797537455,
                                             valid_until=m.DEADLINE),
                      cp=SimpleNamespace(key=tuple, validate=Mock(return_value="source")))
        self.c = Mock()
        self.c.receipt_check.return_value = (0, 0, 0)
        self.c.load.side_effect = self.load

    def load(self, p, name):
        j = int(name[6:8])
        t = datetime.fromtimestamp(m.TAIL[j][1]+1, timezone.utc)
        return dict(observed_at_utc=t.isoformat(), price_result={}), name.encode()

    def project(self):
        return m.projection(self.c, self.v, m.DEADLINE + 1)

    def test_two_only(self):
        replay, held = self.project()
        self.assertEqual(held, set(self.routes))
        self.assertEqual(replay["active_country_seen"], set(self.routes[:2]))
        self.assertEqual(len(self.v["chain"]), 77)
        self.assertTrue(replay["chain"][-1]["partial_only"])
        self.assertEqual(self.c.receipt_check.call_count, 2)
        self.assertEqual(self.c.duration.receipt_check.call_count, 2)
        self.assertEqual(self.v["cp"].validate.call_count, 5)

    def test_advanced(self):
        self.v["rows"].append((293,))
        self.assertRaises(ValueError, self.project)

    def test_prior_change(self):
        self.v["rows"][10] = (11, 2)
        self.assertRaises(ValueError, self.project)

    def test_gate(self):
        for tail in [(None,"UNCERTAIN"), ("operation",None)]:
            self.v["gate"] = self.v["gate"][:2] + tail
            self.assertRaises(ValueError, self.project)

    def test_not_expired(self):
        self.assertRaises(ValueError, m.validate_tail, self.v, m.DEADLINE-1)

    def test_duplicate(self):
        self.v["active_country_seen"].add(self.routes[2])
        self.assertRaises(ValueError, self.project)

    def test_extra(self):
        (self.v["p"] / "price-03.json").touch()
        self.assertRaises(ValueError, self.project)

    def test_missing(self):
        (self.v["p"] / "price-02.json").unlink()
        self.assertRaises(ValueError, self.project)

    def test_replaced_review(self):
        (self.v["p"] / "review.json").write_bytes(b"changed")
        self.assertRaises(ValueError, self.project)

    def test_time(self):
        self.c.load.side_effect = lambda p, n: self.load(p, "price-02.json")
        self.assertRaises(ValueError, self.project)

    def test_bad_filter(self):
        self.c.duration.receipt_check.side_effect = ValueError
        self.assertRaises(ValueError, self.project)

    def test_bad_source(self):
        self.v["cp"].validate.side_effect = ["a", "b"]
        self.assertRaises(ValueError, self.project)

    def test_unrelated_exception(self):
        self.assertRaises(ValueError, m.evidence, ValueError("COUNTRY_PRICE_BATCH_INCOMPLETE"), m.run)

    def test_exclude(self):
        tasks = [dict(country_id="c", id_price=str(i), depart_date="day", previously_sampled=i<2)
                 for i in range(4)]
        plan = m.exclude(dict(price_tasks=tasks, previously_sampled_tasks=2), set(self.routes))
        self.assertEqual(plan["price_tasks"], tasks[3:])
        self.assertEqual(plan["previously_sampled_tasks"], 0)
