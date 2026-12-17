import copy
import hashlib
import json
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

def incident_fixture():
    registry, replay = fixture()
    epoch = replay["rows"][-1][1]
    replay["rows"] = [(i, epoch, "V148", "price", "OK") for i in range(1,192)]
    replay["rows"][-1] = (191, epoch, "V148", "price", "UNCERTAIN")
    replay["chain"] += [{} for _ in range(47)]
    def digest(x):
        return hashlib.sha256((json.dumps(x,ensure_ascii=False,sort_keys=True,
                               separators=(",",":"),allow_nan=False)+"\n").encode()).hexdigest()
    flags = dict(executable=False,dispatch_allowed=False,publication_allowed=False,
                 bookable=False,provider_requests=0)
    def intent(pid, day, reason):
        return dict(country_id=VN,id_price=pid,depart_date=day,reason=reason,**flags)
    history = dict(schema="jamaica.website-bg.historical-recheck-intents.v1",
                   classification="NON_EXECUTABLE_HISTORY_ONLY",
                   origin_scope="IRKUTSK_CONTROLLER_ONLY",
                   rows_sha256=digest(replay["rows"]),history_chain_sha256=digest(replay["chain"]),
                   requires_current_registry=True,requires_fresh_catalog=True,
                   requires_operator_admission=True,requires_current_visual_proof=True,
                   intents=[intent("121110000001","2028-01-13","HISTORICAL_REFERENCE"),
                            intent("121110000099","2027-01-01","HISTORICAL_REFERENCE")],
                   quarantine=[intent("121110244039","2027-01-11","INCIDENT_QUARANTINED_NO_AUTOMATIC_RETRY")],
                   **flags)
    # Simulate a subsequent independently verified, quiet controller replay.
    # These rows are fixtures, not a real recovery of incident 191.
    replay["rows"].append((192,epoch,"V148","files","OK"))
    replay["chain"].append({})
    return registry,replay,history

class HistoricalFrontierTests(unittest.TestCase):
    def test_history_ranks_only_fresh_exact_matches(self):
        r,v,h=incident_fixture()
        p=make_plan(r,v,now=NOW,historical_intents=h)
        self.assertEqual(p["historical_intents_matched"],1)
        self.assertEqual(p["historical_intents_unmatched"],1)
        self.assertEqual(len(p["price_tasks"]),3)
        self.assertEqual(p["price_tasks"][0]["depart_date"],"2028-01-13")
        self.assertEqual(p["price_tasks"][0]["advertised_nights"],[3,7,14])
        self.assertEqual(p["price_tasks"][0]["historical_priority_reason"],"HISTORICAL_REFERENCE")
        self.assertFalse(p["dispatch_allowed"])
        self.assertFalse(p["publication_allowed"])
        self.assertEqual(p["provider_requests"],0)
        self.assertEqual(p["discovery_tasks"],make_plan(r,v,now=NOW)["discovery_tasks"])

    def test_quarantine_exact_incident(self):
        r,v,h=incident_fixture()
        refs=v["country_sources"][VN]["record"]["result"]["refs"]
        refs.append(dict(refs[0],date="2027-01-11",id_price="121110244039"))
        p=make_plan(r,v,now=NOW,historical_intents=h)
        self.assertEqual(p["historical_incident_tasks_held"],1)
        self.assertFalse(any(x["id_price"]=="121110244039" for x in p["price_tasks"]))

    def test_quarantine_without_optional_history(self):
        r,v,h=incident_fixture()
        refs=v["country_sources"][VN]["record"]["result"]["refs"]
        refs.extend([dict(refs[0],date="2027-01-11",id_price="121110244039"),
                     dict(refs[0],date="2027-01-12",id_price="121110244039"),
                     dict(refs[0],date="2027-01-11",id_price="121110244040")])
        p=make_plan(r,v,now=NOW)
        keys={(x["id_price"],x["depart_date"]) for x in p["price_tasks"]}
        self.assertNotIn(("121110244039","2027-01-11"),keys)
        self.assertIn(("121110244039","2027-01-12"),keys)
        self.assertIn(("121110244040","2027-01-11"),keys)
        self.assertEqual(p["historical_incident_tasks_held"],1)
        ranked=make_plan(r,v,now=NOW,historical_intents=h)
        self.assertEqual(keys,{(x["id_price"],x["depart_date"]) for x in ranked["price_tasks"]})
        self.assertEqual(p["provider_requests"],0)
        self.assertFalse(p["dispatch_allowed"])
        self.assertFalse(p["publication_allowed"])

    def test_prefix_changes_fail_closed(self):
        r,v,h=incident_fixture()
        v["rows"][190]=(191,v["rows"][190][1],"V148","price","OK")
        with self.assertRaisesRegex(ValueError,"HISTORY_PREFIX_CHANGED"):
            make_plan(r,v,now=NOW,historical_intents=h)

    def test_no_permission_from_history(self):
        r,v,h=incident_fixture()
        v["gate"]=(*v["gate"][:2],None,"UNCERTAIN")
        with self.assertRaisesRegex(ValueError,"REPLAY_NOT_QUIET"):
            make_plan(r,v,now=NOW,historical_intents=h)
        r["observed_at_utc"]=(NOW-timedelta(days=2)).isoformat()
        p=make_plan(r,v,now=NOW,historical_intents=h)
        self.assertEqual(p["price_tasks"],[])
        self.assertEqual(p["discovery_tasks"],[])

    def test_stale_catalog_cannot_be_restored_by_history(self):
        r,v,h=incident_fixture()
        v["country_sources"][VN]["record"]["observed_at_utc"]=(NOW-timedelta(days=2)).isoformat()
        p=make_plan(r,v,now=NOW,historical_intents=h)
        self.assertEqual(p["price_tasks"],[])
        self.assertEqual(p["historical_intents_matched"],0)

    def test_quarantine_cannot_be_moved(self):
        r,v,h=incident_fixture()
        h["quarantine"][0]["depart_date"]="2027-01-12"
        with self.assertRaisesRegex(ValueError,"HISTORY_INCIDENT_IDENTITY"):
            make_plan(r,v,now=NOW,historical_intents=h)

class ReferenceFrontierTests(unittest.TestCase):
    def receipt(self, replay, pid, day, amount, *, observed=NOW-timedelta(minutes=30), nights=7):
        o = dict(route=dict(country_id=VN,country="Вьетнам",id_price=pid,date=day,
                            advertised_nights=[nights]),
                 observed_at_utc=observed.isoformat(),requested_nights=[nights],
                 session_reuse_confirmed=True,session_hold=None,publication_allowed=False,
                 verified_offers=0,price_result=dict(status="PRICE_LIST_DETAIL_READ",publishable=False,
                 requires_current_badge_and_two_green_flights=True,pagination_may_be_incomplete=True,
                 two_adult_price_rows=int(amount is not None),
                 nights_in_actual_two_adult_reference_rows=[nights] if amount is not None else [],
                 lowest_2adult_api_rub=amount,
                 duration_price_metrics_v1=[dict(nights=nights,two_adult_price_rows=1,
                      lowest_2adult_api_rub=amount,budget_hint_rows=0)] if amount is not None else []))
        raw=json.dumps(o,ensure_ascii=False,sort_keys=True).encode()
        replay["chain"].append(dict(receipt_sha256=[hashlib.sha256(raw).hexdigest()]))
        return raw
    def test_budget_independent_rank_and_exploration(self):
        r,v=fixture()
        a=self.receipt(v,"121110000001","2027-01-13",150000)
        b=self.receipt(v,"121110000001","2028-01-13",100000)
        p=make_plan(r,v,now=NOW,price_receipts=[a,b])
        self.assertEqual([(x["id_price"],x["depart_date"]) for x in p["price_tasks"]],
            [("121110000001","2028-01-13"),("121110000002","2027-01-13"),("121110000001","2027-01-13")])
        self.assertEqual(p["reference_priority_tasks"],2)
        self.assertFalse(p["publication_allowed"])
        self.assertFalse(p["dispatch_allowed"])
        self.assertEqual(p["provider_requests"],0)
        self.assertNotIn("historical_minimum_2adult_rub",str(p))
    def test_new_negative_supersedes_old_positive(self):
        r,v=fixture()
        a=self.receipt(v,"121110000001","2027-01-13",100000)
        b=self.receipt(v,"121110000001","2027-01-13",None,observed=NOW-timedelta(minutes=10))
        self.assertEqual(make_plan(r,v,now=NOW,price_receipts=[b,a])["reference_priority_tasks"],0)
    def test_wrong_duration_and_unknown_route(self):
        r,v=fixture()
        a=self.receipt(v,"121110000001","2027-01-13",100000,nights=9)
        b=self.receipt(v,"121110000099","2027-01-13",100000)
        p=make_plan(r,v,now=NOW,price_receipts=[a,b])
        self.assertEqual(p["reference_priority_tasks"],0)
        self.assertEqual(len(p["price_tasks"]),3)
    def test_tamper_rejected(self):
        r,v=fixture()
        a=self.receipt(v,"121110000001","2027-01-13",100000)
        with self.assertRaisesRegex(ValueError,"RECEIPT_LINK"):
            make_plan(r,v,now=NOW,price_receipts=[a+b" "])
    def test_quarantine_and_stale_catalog(self):
        r,v=fixture()
        refs=v["country_sources"][VN]["record"]["result"]["refs"]
        refs.append(dict(refs[0],id_price="121110244039",date="2027-01-11"))
        a=self.receipt(v,"121110244039","2027-01-11",100000)
        p=make_plan(r,v,now=NOW,price_receipts=[a])
        self.assertEqual(p["reference_priority_tasks"],0)
        self.assertEqual(p["historical_incident_tasks_held"],1)
        v["country_sources"][VN]["record"]["observed_at_utc"]=(NOW-timedelta(days=2)).isoformat()
        self.assertEqual(make_plan(r,v,now=NOW,price_receipts=[a])["price_tasks"],[])
    def test_conflict_fails_closed(self):
        r,v=fixture()
        a=self.receipt(v,"121110000001","2027-01-13",100000)
        b=self.receipt(v,"121110000001","2027-01-13",120000)
        with self.assertRaisesRegex(ValueError,"REFERENCE_TIME_CONFLICT"):
            make_plan(r,v,now=NOW,price_receipts=[a,b])

class CommercialReferenceTests(unittest.TestCase):
    def receipt(self, replay, pid, day, nights, amount, *, hit=False, partial=False, observed=NOW-timedelta(minutes=30)):
        raw=ReferenceFrontierTests().receipt(replay,pid,day,amount,observed=observed,nights=nights)
        obj=json.loads(raw);p=obj["price_result"]
        p.update(budget_hint_rows=int(hit),lowest_budget_api_rub=amount if hit else None,
                 nights_with_approved_budget_reference=[nights] if hit else [],
                 pagination_may_be_incomplete=partial)
        if amount is not None:
            p["duration_price_metrics_v1"][0].update(
                budget_hint_rows=int(hit),lowest_budget_api_rub=amount if hit else None)
        raw=json.dumps(obj,sort_keys=True).encode()
        replay["chain"][-1]["receipt_sha256"]=[hashlib.sha256(raw).hexdigest()]
        return raw

    def single_nights(self,r,v):
        refs=v["country_sources"][VN]["record"]["result"]["refs"]
        for row,n in zip(refs,[3,7,14,3]):
            row["advertised_nights"]=[n]
        return refs

    def test_budget_evidence_beats_lower_absolute_over_budget_price(self):
        r,v=fixture();self.single_nights(r,v)
        a=self.receipt(v,"121110000001","2027-01-13",3,65000)
        b=self.receipt(v,"121110000001","2028-01-13",14,110000,hit=True,partial=True)
        p=make_plan(r,v,now=NOW,price_receipts=[a,b])
        self.assertEqual([(x["id_price"],x["depart_date"]) for x in p["price_tasks"]],
            [("121110000001","2028-01-13"),("121110000002","2027-01-13"),
             ("121110000001","2027-01-13")])
        self.assertEqual(p["commercial_reference_counts"],{
            "HISTORICAL_BUDGET_REFERENCE_RECHECK_ONLY":1,
            "NO_COMPARABLE_BUDGET_EVIDENCE":1,"SAMPLED_NO_BUDGET_REFERENCE_ONLY":1})
        self.assertEqual(len(p["price_tasks"]),len(make_plan(r,v,now=NOW)["price_tasks"]))
        self.assertEqual(p["discovery_tasks"],make_plan(r,v,now=NOW)["discovery_tasks"])
        for task in p["price_tasks"]:
            self.assertFalse({"historical_minimum_2adult_rub","historical_budget_reference_rows"} & task.keys())
            self.assertNotIn(110000,task.values());self.assertNotIn(65000,task.values())
        for key in ("publication_allowed","dispatch_allowed","bookable"):
            self.assertFalse(p[key])
        self.assertEqual(p["provider_requests"],0)

    def test_no_hit_exploration_precedes_sampled_routes(self):
        r,v=fixture();self.single_nights(r,v)
        a=self.receipt(v,"121110000001","2027-01-13",3,65000)
        p=make_plan(r,v,now=NOW,price_receipts=[a])
        self.assertEqual(p["price_tasks"][0]["id_price"],"121110000002")
        self.assertEqual(p["commercial_reference_counts"]["SAMPLED_NO_BUDGET_REFERENCE_ONLY"],1)
        self.assertEqual(len(p["price_tasks"]),3)

    def test_partial_or_unqueried_nights_keep_exploration(self):
        r,v=fixture()
        for partial in (True,False):
            a=self.receipt(v,"121110000001","2027-01-13",7,100000,partial=partial)
            p=make_plan(r,v,now=NOW,price_receipts=[a])
            self.assertEqual(p["price_tasks"][0]["commercial_priority_reason"],
                             "INCOMPLETE_BUDGET_EVIDENCE_EXPLORE")
            self.assertEqual(p["price_tasks"][0]["advertised_nights"],[3,7,14])
            v["chain"].pop()

    def test_latest_observation_supersedes_old_budget_hit(self):
        r,v=fixture();self.single_nights(r,v)
        a=self.receipt(v,"121110000001","2027-01-13",3,55000,hit=True)
        b=self.receipt(v,"121110000001","2027-01-13",3,None,
                       observed=NOW-timedelta(minutes=10))
        p=make_plan(r,v,now=NOW,price_receipts=[b,a])
        self.assertNotIn("HISTORICAL_BUDGET_REFERENCE_RECHECK_ONLY",p["commercial_reference_counts"])
        self.assertEqual(p["commercial_reference_counts"]["SAMPLED_NO_BUDGET_REFERENCE_ONLY"],1)

    def test_wrong_duration_cannot_rank_other_duration(self):
        r,v=fixture();self.single_nights(r,v)
        a=self.receipt(v,"121110000001","2027-01-13",14,110000,hit=True)
        p=make_plan(r,v,now=NOW,price_receipts=[a])
        self.assertEqual(p["commercial_reference_counts"],{"NO_COMPARABLE_BUDGET_EVIDENCE":3})

    def test_same_time_different_evidence_fails_closed(self):
        r,v=fixture()
        a=self.receipt(v,"121110000001","2027-01-13",7,70000,hit=True)
        b=self.receipt(v,"121110000001","2027-01-13",7,70000,hit=False)
        with self.assertRaisesRegex(ValueError,"REFERENCE_TIME_CONFLICT"):
            make_plan(r,v,now=NOW,price_receipts=[a,b])

    def test_three_lanes_have_no_starvation_or_duplicate(self):
        from website_bg.controller_frontier import interleave_reference_tasks
        tasks=[];refs={}
        for i in range(6000):
            k=(IRKUTSK_ID,VN,str(121110000000+i),"2027-01-13")
            tasks.append(dict(zip(("origin_id","country_id","id_price","depart_date"),k),
                              advertised_nights=[7]))
            if i%3 != 1:
                refs[(*k,7)]=(NOW,70000 if i%3==0 else 100000,
                              1 if i%3==0 else 0,False)
        ordered=list(interleave_reference_tasks(tasks,{},refs))
        self.assertEqual(len({x["id_price"] for x in ordered}),len(tasks))
        self.assertEqual([x["id_price"] for x in ordered], [x["id_price"] for x in tasks])
        self.assertEqual([x.get("commercial_priority_reason") for x in ordered[:3]],
            ["HISTORICAL_BUDGET_REFERENCE_RECHECK_ONLY",None,"SAMPLED_NO_BUDGET_REFERENCE_ONLY"])


if __name__=="__main__":unittest.main()
