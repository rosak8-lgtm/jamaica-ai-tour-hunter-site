import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from website_bg.claim231 import match, parse
from website_bg.coverage229 import current_summary


class Contract(unittest.TestCase):
    def setUp(self):
        compact = [dict(country_id=str(i), id_price="test", date="fixture", advertised_nights=[1,7])
                   for i in range(3)]
        self.plan = dict(route_intents=compact, filters=[[7], [], []])
        self.review = dict(routes=[dict(x, country="fixture",min_rub_per_person_hint=None,tid="t")
                                   for x in compact],duration_filters=[[7], [], []])

    def test_wire(self):
        self.assertNotEqual(self.plan["route_intents"],self.review["routes"])
        match(self.plan,self.review)

    def test_exact_keys(self):
        for k in ("country_id","date","id_price","advertised_nights"):
            route = self.plan["route_intents"][0]
            old=route.pop(k)
            with self.assertRaisesRegex(ValueError,"PARTIAL_CLAIM_ROUTES"):
                match(self.plan,self.review)
            route[k]=old

    def test_order(self):
        self.plan["route_intents"].reverse()
        self.assertRaises(ValueError,match,self.plan,self.review)

    def test_extra(self):
        self.plan["route_intents"][0]["unexpected"]=1
        self.assertRaises(ValueError,match,self.plan,self.review)

    def test_type(self):
        self.plan["route_intents"][0]["advertised_nights"]=[True,7]
        self.assertRaises(ValueError,match,self.plan,self.review)

    def test_filter(self):
        self.plan["filters"][0]=[7.0]
        with self.assertRaisesRegex(ValueError,"PARTIAL_CLAIM_FILTERS"):
            match(self.plan,self.review)

    def test_duplicate(self):
        self.review["routes"][0]=self.review["routes"][1]
        self.assertRaises(ValueError,match,self.plan,self.review)

    def test_duplicate_key(self):
        self.assertRaises(ValueError,parse,b'{"a":{"b":1,"b":2}}')

    def test_review_shape(self):
        del self.review["routes"][2]["tid"]
        self.assertRaises(ValueError,match,self.plan,self.review)

    def test_status(self):
        with TemporaryDirectory() as t:
            root=Path(t)
            p=root/"frontier.json"
            for data,expected in [
                (dict(status="HOLD_LOCAL_FRONTIER",reason="PARTIAL_CLAIM_ROUTES",
                      dispatch_allowed=True),"PARTIAL_CLAIM_ROUTES"),
                (dict(status="PLANNED",reader_version=230),"WRONG_READER"),
                (dict(status="HOLD_LOCAL_FRONTIER",reason="/private/data"),"INVALID_REASON")]:
                p.write_text(json.dumps(data))
                p.chmod(0o600)
                out=current_summary(root,history230=True)
                self.assertEqual(out["reason"],expected)
                self.assertFalse(out["dispatch_allowed"])
                self.assertEqual(out["price_tasks"],0)
