import copy
import unittest
from datetime import datetime, timedelta, timezone
from scripts.bg_origin_scope import IRKUTSK_ID
from website_bg.controller_frontier import make_plan

NOW = datetime(2026, 12, 16, 3, tzinfo=timezone.utc)
VN, TH, CN = "100410419078", "100410000051", "100410644207"

def fixture():
    countries = {VN: "Вьетнам", TH: "Таиланд", CN: "Китай"}
    cities = {IRKUTSK_ID: "Иркутск", "10000001": "Город 2", "10000002": "Город 3"}
    pairs = [dict(origin_id=o, origin=on, country_id=c, country=cn, transport_indicator=3)
             for o, on in cities.items() for c, cn in countries.items()]
    registry = dict(schema="jamaica.origin-registry.v1", classification="SEARCH_SCOPE_ONLY_NOT_OFFERS",
                    source="BG_FLTX", observed_at_utc=NOW.isoformat(), cities=cities,
                    countries=countries, pairs=pairs)
    source = dict(country_id=VN, country=countries[VN], id_price="121110000001",
                  date="2027-01-13", advertised_nights=[3, 7, 14],
                  min_rub_per_person_hint=900000, tid="123")
    other = dict(source, id_price="121110000002", advertised_nights=[7, 10])
    future = dict(source, date="2028-01-13")
    past = dict(source, date="2026-12-15")
    record = dict(operation="files", origin_id=IRKUTSK_ID, scope=dict(country_id=VN, country=countries[VN]),
                  observed_at_utc=(NOW-timedelta(hours=5)).isoformat(), session_reuse_confirmed=True,
                  publication_allowed=False, verified_offers=0, result=dict(country_id=VN,
                  country=countries[VN], refs=[source, other, future, past], source_sha256="a"*64,
                  source_authenticity_verified=False, network_admission=False, publication_allowed=False))
    epoch = int(NOW.timestamp())-60
    replay = dict(gate=("pin", epoch, None, None), rows=[(1, epoch, "V148", "files", "OK")],
                  chain=[{"discovery_receipt_sha256":["b"*64]}],
                  country_sources={VN:dict(record=record, receipt_sha256="b"*64)},
                  active_country_seen={(VN, source["id_price"], source["date"])})
    return registry, replay

class ControllerFrontierTests(unittest.TestCase):
    def test_no_budget_filter_no_alternative_loss(self):
        r, v = fixture()
        before = copy.deepcopy((r,v))
        p = make_plan(r,v,now=NOW)
        self.assertEqual((r,v), before)
        self.assertEqual(len(p["price_tasks"]), 3)
        self.assertEqual(p["previously_sampled_tasks"], 1)
        self.assertEqual(p["price_tasks"][0]["advertised_nights"], [3,7,14])
        self.assertEqual(p["price_tasks"][1]["advertised_nights"], [7,10])
        self.assertEqual(p["price_tasks"][2]["depart_date"], "2028-01-13")
        self.assertTrue(p["price_tasks"][0]["previously_sampled"])
        self.assertEqual(p["fresh_scopes"],1)
        self.assertEqual(len(p["discovery_tasks"]),8)
        self.assertEqual(len({x["origin_id"] for x in p["discovery_tasks"][:3]}),3)
        self.assertFalse(p["publication_allowed"])
        self.assertFalse(p["dispatch_allowed"])
        self.assertEqual(p["provider_requests"],0)

    def test_expired_registry_no_tasks(self):
        r,v=fixture()
        r["observed_at_utc"]=(NOW-timedelta(days=2)).isoformat()
        p=make_plan(r,v,now=NOW)
        self.assertEqual(p["status"],"REGISTRY_NOT_CURRENT")
        self.assertEqual((p["price_tasks"],p["discovery_tasks"]),([],[]))

    def test_stale_catalog_and_margin(self):
        r,v=fixture()
        v["country_sources"][VN]["record"]["observed_at_utc"]=(NOW-timedelta(hours=23,minutes=45)).isoformat()
        p=make_plan(r,v,now=NOW)
        self.assertEqual(p["price_tasks"],[])
        self.assertEqual(p["stale_scopes"],1)
        self.assertEqual(len(p["discovery_tasks"]),9)
        self.assertEqual([t["reason"] for t in p["discovery_tasks"] if t["origin_id"]==IRKUTSK_ID and t["country_id"]==VN],["STALE_CATALOG"])

    def test_unlinked_or_ambiguous_receipt(self):
        for hashes in ([],["b"*64,"b"*64]):
            r,v=fixture()
            v["chain"][0]["discovery_receipt_sha256"]=hashes
            with self.assertRaisesRegex(ValueError,"UNLINKED_CATALOG"):
                make_plan(r,v,now=NOW)

    def test_latched_or_pending(self):
        for active,latch in ((1,None),(None,"HTTP_429")):
            r,v=fixture()
            v["gate"]=(*v["gate"][:2],active,latch)
            with self.assertRaisesRegex(ValueError,"REPLAY_NOT_QUIET"):
                make_plan(r,v,now=NOW)

    def test_wrong_origin_and_duration_and_duplicate(self):
        for error in ("origin","night","duplicate"):
            r,v=fixture()
            record=v["country_sources"][VN]["record"]
            if error=="origin":record["origin_id"]="10000001"
            elif error=="night":record["result"]["refs"][0]["advertised_nights"]=[True]
            else:record["result"]["refs"].append(record["result"]["refs"][0])
            with self.assertRaises(ValueError):make_plan(r,v,now=NOW)

    def test_removed_route_does_not_generate_price_task(self):
        r,v=fixture()
        r["pairs"]=[p for p in r["pairs"] if (p["origin_id"],p["country_id"])!=(IRKUTSK_ID,VN)]
        p=make_plan(r,v,now=NOW)
        self.assertEqual(p["sources_not_in_registry"],1)
        self.assertEqual(p["price_tasks"],[])
        self.assertEqual(len(p["discovery_tasks"]),8)

if __name__=="__main__":unittest.main()
