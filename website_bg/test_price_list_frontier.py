import copy
import unittest
from datetime import datetime,timezone,timedelta
from website_bg.price_list_frontier import plan
from scripts.bg_origin_scope import IRKUTSK_ID

NOW=datetime(2026,12,15,9,tzinfo=timezone.utc)
def fixture(cities=60):
    pairs=[];origins={};countries={};obs=[]
    for i in range(cities):
        o=str(10000000+i);origins[o]="Город "+str(i)
        for j,country in enumerate(("Вьетнам","Таиланд","Китай","Египет")):
            c=str(20000000+j);countries[c]=country
            pairs.append(dict(origin_id=o,origin=origins[o],country_id=c,country=country,transport_indicator=3))
            lists=[{"date":"2026-12-20","id_price":"121110000001","nights":[5,7,9,10,14]},
                   {"date":"2026-12-20","id_price":"121110000002","nights":[7,10,14]},
                   {"date":"2027-01-12","id_price":"121110000001","nights":[7,10,14]}]
            dates=[{"date":"2026-12-20","nights":[5,7,9,10,14]},
                   {"date":"2027-01-12","nights":[7,10,14]}]
            obs.append(dict(calendar=dict(schema="jamaica.bg-api-calendar.v140",classification="SOURCE_CALENDAR_ONLY_NOT_OFFERS",
                origin_id=o,country_id=c,observed_at_utc=NOW.isoformat(),dates=dates,lists=lists,accepted_lists=3),
                attempt={"at":(NOW-timedelta(seconds=5)).isoformat(),"ok":True}))
    reg=dict(schema="jamaica.origin-registry.v1",classification="SEARCH_SCOPE_ONLY_NOT_OFFERS",source="BG_FLTX",
             observed_at_utc=NOW.isoformat(),cities=origins,countries=countries,pairs=pairs)
    return reg,obs

class PriceListFrontierTests(unittest.TestCase):
    def test_grouping_and_fairness(self):
        r,o=fixture();before=copy.deepcopy((r,o));p=plan(r,o,now=NOW)
        self.assertEqual((r,o),before)
        self.assertEqual(p["list_tasks"],720)
        self.assertEqual(p["list_duration_memberships"],2640)
        self.assertEqual(p["potential_grouped_units_saved"],1920)
        self.assertEqual(p["distinct_date_night_slots"],1920)
        self.assertEqual(len({(t["origin_id"],t["country_id"],t["depart_date"],t["id_price"]) for t in p["tasks"]}),720)
        for i in range(0,720,60):self.assertEqual(len({x["origin_id"] for x in p["tasks"][i:i+60]}),60)
        self.assertEqual({x["country"] for x in p["tasks"][:60]},{"Вьетнам"})
        self.assertEqual(p["provider_requests"],0);self.assertFalse(p["dispatch_allowed"])
    def test_keep_alternative_lists_and_dates(self):
        r,o=fixture(1);p=plan(r,o[:1],now=NOW)
        self.assertEqual(len(p["tasks"]),3)
        self.assertEqual(p["unknown_scopes"],3)
        self.assertEqual(p["tasks"][0]["advertised_nights"],[5,7,9,10,14])
        self.assertEqual(p["tasks"][1]["advertised_nights"],[7,10,14])
        self.assertNotEqual(p["tasks"][0]["depart_date"],p["tasks"][2]["depart_date"])
    def test_reject_invalid_or_duplicate_list(self):
        for kind in ("duplicate","mismatch","night","scope"):
            r,o=fixture(1);c=o[0]["calendar"]
            if kind=="duplicate":c["lists"].append(c["lists"][0]);c["accepted_lists"]+=1
            if kind=="mismatch":c["dates"][0]["nights"].append(20)
            if kind=="night":c["lists"][0]["nights"]=[True]
            if kind=="scope":c["origin_id"]="99999999"
            with self.assertRaises(ValueError):plan(r,o,now=NOW)
    def test_stale_or_unlinked_no_tasks(self):
        r,o=fixture(1);o=o[:2];o[0]["calendar"]["observed_at_utc"]=(NOW-timedelta(hours=3)).isoformat()
        o[1]["attempt"]["ok"]=False
        p=plan(r,o,now=NOW);self.assertEqual(p["stale_or_unlinked_scopes"],2);self.assertEqual(p["list_tasks"],0)
    def test_exact_incident_held_across_calendar_source(self):
        r,o=fixture(2)
        # Both cities have the same list/date. Only exact Irkutsk incident is held.
        old_origin=o[0]["calendar"]["origin_id"]
        old_country=o[0]["calendar"]["country_id"]
        cid="100410419078"
        r["cities"].pop(old_origin)
        r["cities"][IRKUTSK_ID]="Иркутск"
        r["countries"][cid]=r["countries"].pop(old_country)
        for p in r["pairs"]:
            if p["origin_id"]==old_origin:p.update(origin_id=IRKUTSK_ID,origin="Иркутск")
            if p["country_id"]==old_country:p["country_id"]=cid
        for item in o:
            q=item["calendar"]
            if q["origin_id"]==old_origin:q["origin_id"]=IRKUTSK_ID
            if q["country_id"]==old_country:
                q["country_id"]=cid
                q["dates"][1]["date"]="2027-01-11"
                q["lists"][2].update(date="2027-01-11",id_price="121110244039")
                q["lists"][0]["id_price"]="121110244039"
                q["lists"].append(dict(date="2027-01-11",id_price="121110244040",nights=[7,10,14]))
                q["accepted_lists"]+=1
        p=plan(r,o,now=NOW)
        keys={(x["origin_id"],x["country_id"],x["id_price"],x["depart_date"]) for x in p["tasks"]}
        self.assertEqual(p["historical_incident_tasks_held"],1)
        self.assertNotIn((IRKUTSK_ID,cid,"121110244039","2027-01-11"),keys)
        self.assertIn(("10000001",cid,"121110244039","2027-01-11"),keys)
        self.assertIn((IRKUTSK_ID,cid,"121110244039","2026-12-20"),keys)
        self.assertIn((IRKUTSK_ID,cid,"121110244040","2027-01-11"),keys)
        self.assertEqual(p["list_tasks"],25)
        self.assertFalse(p["dispatch_allowed"])
        self.assertFalse(p["publication_allowed"])
        self.assertEqual(p["provider_requests"],0)
    def test_registry_expiry(self):
        r,o=fixture(1);r["observed_at_utc"]=(NOW-timedelta(days=2)).isoformat()
        with self.assertRaisesRegex(ValueError,"REGISTRY_NOT_CURRENT"):plan(r,o,now=NOW)
    def test_future_observed_dates_retained(self):
        r,o=fixture(1);c=o[0]["calendar"]
        c["dates"][1]["date"]="2028-01-01";c["lists"][2]["date"]="2028-01-01"
        p=plan(r,o[:1],now=NOW)
        self.assertIn("2028-01-01",{x["depart_date"] for x in p["tasks"]})
if __name__=="__main__":unittest.main()
