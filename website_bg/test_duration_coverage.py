import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import unittest
from website_bg.duration_coverage import summarize

NOW = datetime(2026,12,16,5,30,tzinfo=timezone.utc)
def fixture():
    return dict(route=dict(country_id="100410419078",country="Вьетнам",
                           id_price="121110244039",date="2027-01-11",
                           advertised_nights=[4,6,7,9,11,13,14]),
                observed_at_utc=(NOW-timedelta(minutes=5)).isoformat(),
                requested_nights=[7,9,14],session_reuse_confirmed=True,
                session_hold=None,publication_allowed=False,verified_offers=0,
                price_result=dict(status="PRICE_LIST_DETAIL_READ",publishable=False,
                    requires_current_badge_and_two_green_flights=True,
                    pagination_may_be_incomplete=True,
                    two_adult_price_rows=5,nights_in_actual_two_adult_reference_rows=[7,14],
                    lowest_2adult_api_rub=177241,
                    duration_price_metrics_v1=[
                        dict(nights=7,two_adult_price_rows=3,lowest_2adult_api_rub=177241,
                             budget_hint_rows=0,lowest_budget_api_rub=None),
                        dict(nights=14,two_adult_price_rows=2,lowest_2adult_api_rub=220000,
                             budget_hint_rows=0,lowest_budget_api_rub=None)]))
def encoded(obj):
    raw=json.dumps(obj,sort_keys=True).encode()
    return [{"receipt_sha256":[hashlib.sha256(raw).hexdigest()]}],[raw]
def run(obj):
    return summarize(*encoded(obj),now=NOW)

class DurationCoverageTests(unittest.TestCase):
    def test_filtered_vs_missing(self):
        p=run(fixture())
        self.assertEqual(p["status_counts"],{"NOT_REQUESTED":4,
            "REFERENCE_ROWS_OBSERVED":2,"NO_POSITIVE_REFERENCE_IN_RESPONSE":1})
        self.assertEqual([x["nights"] for x in p["observations"][0]["durations"]],[4,6,7,9,11,13,14])
        self.assertFalse(p["observations"][0]["completeness_proven"])
        self.assertFalse(p["publication_allowed"])
        self.assertFalse(p["dispatch_allowed"])
        self.assertEqual(p["provider_requests"],0)
    def test_unfiltered_does_not_prove_completeness(self):
        o=fixture();o.pop("requested_nights");o["price_result"]["pagination_may_be_incomplete"]=False
        p=run(o);self.assertEqual(p["status_counts"]["NO_POSITIVE_REFERENCE_IN_RESPONSE"],5)
        self.assertFalse(p["observations"][0]["completeness_proven"])
    def test_legacy_metrics_missing(self):
        o=fixture();o["price_result"].pop("duration_price_metrics_v1")
        p=run(o);self.assertEqual(p["status_counts"],{"NOT_REQUESTED":4,"METRICS_NOT_RECORDED":3})
    def test_stale_and_future(self):
        o=fixture();o["observed_at_utc"]=(NOW-timedelta(minutes=16)).isoformat()
        self.assertTrue(run(o)["observations"][0]["stale"])
        o["observed_at_utc"]=(NOW+timedelta(seconds=1)).isoformat()
        with self.assertRaisesRegex(ValueError,"FUTURE_RECEIPT"):run(o)
    def test_tampered_and_duplicate_receipts(self):
        chain,raw=encoded(fixture())
        with self.assertRaisesRegex(ValueError,"RECEIPT_LINK"):summarize(chain,[raw[0]+b" "],now=NOW)
        with self.assertRaisesRegex(ValueError,"RECEIPT_LINK"):summarize(chain,raw*2,now=NOW)
        with self.assertRaisesRegex(ValueError,"RECEIPT_LINK"):summarize(chain*2,raw,now=NOW)
    def test_out_of_scope_metrics(self):
        o=fixture();o["price_result"]["duration_price_metrics_v1"][0]["nights"]=6
        with self.assertRaisesRegex(ValueError,"METRIC_SCOPE"):run(o)
    def test_bad_totals(self):
        o=fixture();o["price_result"]["two_adult_price_rows"]=6
        with self.assertRaisesRegex(ValueError,"METRIC_TOTALS"):run(o)
    def test_reject_unverified_shape(self):
        o=fixture();o["publication_allowed"]=True
        with self.assertRaisesRegex(ValueError,"RECEIPT_SCOPE"):run(o)
    def test_distinct_dates_and_lists(self):
        a=fixture();b=copy.deepcopy(a);b["route"]["date"]="2027-01-12"
        ac,ar=encoded(a);bc,br=encoded(b)
        p=summarize(ac+bc,ar+br,now=NOW)
        self.assertEqual(p["receipts"],2)
        self.assertEqual([o["depart_date"] for o in p["observations"]],["2027-01-11","2027-01-12"])
    def test_budget_independent(self):
        a=fixture();b=copy.deepcopy(a)
        b["price_result"]["duration_price_metrics_v1"][0]["budget_hint_rows"]=3
        p,q=run(a),run(b)
        self.assertEqual(p["status_counts"],q["status_counts"])
        self.assertEqual(p["observations"][0]["durations"],q["observations"][0]["durations"])

if __name__=="__main__":unittest.main()
