import copy
from datetime import datetime,timedelta,timezone
import unittest
from website_bg.site_price_candidates import build

NOW=datetime(2026,12,19,7,54,tzinfo=timezone.utc)

def receipt(price=158847, budget=0, delay=0):
    return dict(source='BG_PRICE',origin_id='38',verified_receipt_sha256='a'*64,receipt={
        'observed_at_utc':(NOW-timedelta(seconds=delay)).isoformat(),
        'route':{'country_id':'100410419078','id_price':'121110245789','date':'2026-12-28','advertised_nights':[7,9,14]},
        'price_result':{'two_adult_price_rows':257,'budget_hint_rows':budget,'duration_price_metrics_v1':[
            {'nights':7,'two_adult_price_rows':86,'lowest_2adult_api_rub':price,'budget_hint_rows':budget},
            {'nights':9,'two_adult_price_rows':86,'lowest_2adult_api_rub':price+1000,'budget_hint_rows':0},
            {'nights':14,'two_adult_price_rows':85,'lowest_2adult_api_rub':price+2000,'budget_hint_rows':0}]}})

def queue(*rows, **kw):
    return build('38',{'100410419078'},rows,now=NOW,**kw)

class TestSitePriceCandidates(unittest.TestCase):
    def test_expensive_and_zero_budget_still_candidates(self):
        q=queue(receipt())
        self.assertEqual([r['nights'] for r in q['candidates']],[7,9,14])
        self.assertEqual(q,queue(receipt(price=25_000_000,budget=0)))
        self.assertFalse(q['budget_ceiling'])
    def test_no_early_publication(self):
        q=queue(receipt())
        for x in [q,*q['candidates']]:
            for k in ('network_admission','dispatch_allowed','publication_allowed','bookable','executable'):
                self.assertIs(x[k],False)
        for x in q['candidates']:
            self.assertTrue(x['requires_best_price_badge'] and x['requires_both_green_flight_indicators'])
            self.assertTrue(x['requires_exact_current_price_and_availability'])
            self.assertNotIn('lowest_2adult_api_rub',x)
    def test_stale_and_future_rejected(self):
        self.assertEqual(queue(receipt(delay=900),receipt(delay=-1))['candidates'],[])
    def test_wrong_origin_or_outside_registry_rejected(self):
        a=receipt();a['receipt']['route']['origin_id']='99'
        b=receipt();b['receipt']['route']['country_id']='1000'
        self.assertEqual(queue(a,b)['candidates'],[])
    def test_valid_price_required(self):
        self.assertEqual(queue(receipt(price=0))['candidates'],[])
    def test_no_invented_durations(self):
        a=receipt();a['receipt']['price_result']['duration_price_metrics_v1'][0]['nights']=8
        self.assertEqual(queue(a)['candidates'],[])
    def test_dedup_and_limit(self):
        a=receipt();b=copy.deepcopy(a);b['verified_receipt_sha256']='b'*64
        q=queue(a,b,max_routes=2)
        self.assertTrue(q['truncated'])
        self.assertEqual(len(q['candidates']),2)
        self.assertTrue(all(x['verified_receipt_sha256']=='b'*64 for x in q['candidates']))
    def test_price_receipt_source_required(self):
        a=receipt();a['source']='ANEX'
        b=receipt();b['verified_receipt_sha256']='not-valid'
        self.assertEqual(queue(a,b)['candidates'],[])
if __name__=='__main__':unittest.main()
