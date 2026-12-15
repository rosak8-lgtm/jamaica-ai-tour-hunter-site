import copy
import unittest
from datetime import datetime, timezone, timedelta
from website_bg.plan import plan

NOW=datetime(2026,12,15,8,tzinfo=timezone.utc)
def snapshot():
    rows=[]
    for i in range(60):
        for j,c in enumerate(("Вьетнам","Таиланд","Китай","Египет")):
            rows.append(dict(origin_id=str(10000000+i),origin="Город "+str(i),
                country_id=str(20000000+j),country=c,
                calendar_observed_at_utc=NOW.isoformat(),
                slots=[["2026-12-20",7],["2026-12-22",10],["2026-12-20",7]]))
    return dict(schema="jamaica.website-bg-calendar.v1",source="BG",
        classification="OBSERVED_CALENDAR_NOT_OFFERS",observed_at_utc=NOW.isoformat(),scopes=rows)

class WebsiteCalendarPlanTests(unittest.TestCase):
    def test_full_exact_coverage_and_fairness(self):
        s=snapshot();before=copy.deepcopy(s);r=plan(s,NOW)
        self.assertEqual(s,before)
        self.assertEqual(r["planned_tasks"],480)
        self.assertEqual(r["duplicate_slots_removed"],240)
        self.assertEqual(r["registered_cities"],60)
        self.assertEqual(len({(x["origin_id"],x["country_id"],x["depart_date"],x["nights"]) for x in r["tasks"]}),480)
        for i in range(0,480,60):
            self.assertEqual(len({x["origin_id"] for x in r["tasks"][i:i+60]}),60)
        self.assertEqual({x["country"] for x in r["tasks"][:60]},{"Вьетнам"})
        self.assertEqual({(x["depart_date"],x["nights"]) for x in r["tasks"]},{("2026-12-20",7),("2026-12-22",10)})
        self.assertFalse(r["dispatch_allowed"])
        self.assertFalse(r["publication_allowed"])
        self.assertEqual(r["provider_requests"],0)
    def test_stale_unknown_empty_are_not_inventory(self):
        s=snapshot();s["scopes"]=s["scopes"][:3]
        s["scopes"][0]["slots"]=None
        s["scopes"][1]["calendar_observed_at_utc"]=(NOW-timedelta(hours=3)).isoformat()
        s["scopes"][2]["slots"]=[]
        r=plan(s,NOW)
        self.assertEqual((r["unknown_calendar_scopes"],r["stale_calendar_scopes"],r["empty_calendar_scopes"]),(1,1,1))
        self.assertEqual(r["status"],"NO_FRESH_OBSERVED_SLOTS")
        self.assertEqual(r["tasks"],[])
    def test_stale_registry_and_conflicts(self):
        s=snapshot();s["observed_at_utc"]=(NOW-timedelta(days=2)).isoformat()
        with self.assertRaises(ValueError):plan(s,NOW)
        s=snapshot();s["scopes"].append(s["scopes"][0])
        with self.assertRaisesRegex(ValueError,"SCOPE_CONFLICT"):plan(s,NOW)
    def test_invalid_dates_and_nights(self):
        for slot in (["2026-02-30",7],["2026-12-20",True],["2026-12-20",181]):
            s=snapshot();s["scopes"][0]["slots"]=[slot]
            with self.assertRaises(ValueError):plan(s,NOW)
    def test_past_departure_not_scheduled(self):
        s=snapshot();s["scopes"]=s["scopes"][:1];s["scopes"][0]["slots"]=[["2026-12-14",7]]
        self.assertEqual(plan(s,NOW)["tasks"],[])
    def test_wrong_source_not_accepted(self):
        s=snapshot();s["source"]="ANEX"
        with self.assertRaises(ValueError):plan(s,NOW)
if __name__=="__main__":unittest.main()
