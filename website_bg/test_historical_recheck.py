from datetime import datetime, timezone
import unittest
from website_bg.historical_recheck import build_intents

NOW = datetime(2026,12,16,6,tzinfo=timezone.utc)
VN, TH, CN = "100410419078", "100410000051", "100410644207"
def route(cid=VN, name="Вьетнам", pid="121110244039", day="2027-01-11"):
    return dict(country_id=cid,country=name,id_price=pid,date=day,advertised_nights=[4,7,9,14])
def row(r,n,state):
    return dict(country_id=r["country_id"],country=r["country"],id_price=r["id_price"],
                depart_date=r["date"],nights=n,status=state,dispatch_allowed=False,
                completeness_proven=False,requires_new_verification=True)
def fixture():
    bad=route()
    positive=route(day="2027-01-10")
    missing=route(day="2027-01-12")
    thai=route(TH,"Таиланд","121110227201","2026-12-19")
    china=route(CN,"Китай","121110244947","2027-01-16")
    past=route(day="2026-12-16")
    rows=[row(bad,7,"METRICS_NOT_RECORDED"),row(positive,7,"REFERENCE_ROWS_OBSERVED"),
          row(positive,9,"NOT_REQUESTED"),row(missing,4,"NOT_REQUESTED"),
          row(past,7,"REFERENCE_ROWS_OBSERVED")]
    return dict(schema="jamaica.website-bg.incident-prefix-coverage.v1",
                classification="HISTORICAL_COVERAGE_NOT_OFFERS",
                origin_scope="IRKUTSK_CONTROLLER_ONLY",runtime_latch="UNCERTAIN",
                bookable=False,publication_allowed=False,dispatch_allowed=False,
                network_admission=False,completeness_proven=False,production_changed=False,
                provider_requests=0,rows_sha256="a"*64,history_chain_sha256="b"*64,
                generated_at_utc="2026-12-16T05:58:05+00:00",
                duration_keys=rows,unique_duration_keys=len(rows),failed_route=bad,
                unattempted_routes=[thai,china])

class RecheckTests(unittest.TestCase):
    def test_group_and_fair_order(self):
        out=build_intents(fixture(),now=NOW)
        self.assertEqual([x["country_id"] for x in out["intents"]],[VN,TH,CN,VN])
        self.assertEqual(len(out["intents"][0]["historical_nights"]),2)
        self.assertEqual(out["expired_groups"],1)
        self.assertEqual(out["reasons"],{"HISTORICAL_REFERENCE":1,
            "INTERRUPTED_BATCH_NOT_ATTEMPTED":2,"HISTORICAL_COVERAGE_GAP":1})
        self.assertEqual(len(out["quarantine"]),1)
        self.assertEqual(out["quarantine"][0]["depart_date"],"2027-01-11")
        for x in [out,*out["intents"],*out["quarantine"]]:
            self.assertIs(x["dispatch_allowed"],False)
            self.assertIs(x["publication_allowed"],False)
            self.assertIs(x["executable"],False)
            self.assertEqual(x["provider_requests"],0)
    def test_no_duplicate_duration(self):
        o=fixture();o["duration_keys"].append(o["duration_keys"][0]);o["unique_duration_keys"]+=1
        with self.assertRaisesRegex(ValueError,"DURATION_SCOPE"):build_intents(o,now=NOW)
    def test_scope_and_clock(self):
        o=fixture();o["dispatch_allowed"]=True
        with self.assertRaisesRegex(ValueError,"COVERAGE_SCOPE"):build_intents(o,now=NOW)
        o=fixture();o["generated_at_utc"]="2026-12-17T00:00:00+00:00"
        with self.assertRaisesRegex(ValueError,"COVERAGE_CLOCK"):build_intents(o,now=NOW)
    def test_incident_not_added_to_pending(self):
        o=fixture();o["unattempted_routes"].append(o["failed_route"])
        with self.assertRaisesRegex(ValueError,"PENDING_DUPLICATE"):build_intents(o,now=NOW)
    def test_pending_overlap_dedup(self):
        o=fixture();o["duration_keys"].append(row(o["unattempted_routes"][0],7,"NOT_REQUESTED"));o["unique_duration_keys"]+=1
        p=build_intents(o,now=NOW)
        self.assertEqual(len(p["intents"]),4)
        self.assertEqual(p["intents"][1]["reason"],"INTERRUPTED_BATCH_NOT_ATTEMPTED")
    def test_recalculate_expiry(self):
        p=build_intents(fixture(),now=datetime(2027,1,12,0,tzinfo=timezone.utc))
        self.assertEqual([x["country_id"] for x in p["intents"]],[CN])
        self.assertEqual(len(p["quarantine"]),1)

if __name__=="__main__":unittest.main()
