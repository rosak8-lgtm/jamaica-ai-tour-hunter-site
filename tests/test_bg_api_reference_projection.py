import unittest
from copy import deepcopy
from datetime import datetime,timezone,timedelta
from scripts.bg_api_reference_projection import read_only_projection,CALIBRATED_SCOPE,CALIBRATED_FLIGHTS
class Reference(unittest.TestCase):
 def setUp(self):
  self.now=datetime(2026,12,20,4,45,tzinfo=timezone.utc);t=(self.now-timedelta(minutes=1)).isoformat()
  self.reg={"source":"BG_FLTX","observed_at_utc":t,"pairs":[{"origin_id":CALIBRATED_SCOPE[0],"country_id":CALIBRATED_SCOPE[1],"origin":"Москва","country":"Вьетнам","transport_indicator":3}]}
  self.dr={"hotels":[{"id":"102610231354","name":"SYNTHETIC TEST ONLY","country":"Вьетнам","resort":"Фукуок"}]}
  scope=self.reg["pairs"][0];self.replay={"site_country_sources":{CALIBRATED_SCOPE:{"receipt_sha256":"a"*64,"record":{"observed_at_utc":t,"result":{"catalog_badge_hints_v1":{"scope_signals":[["121110255232","2027-01-24","YES",False]]}}}}},"site_composition_receipts":[{"scope":scope,"receipt":{"route":{"id_price":"121110255232","date":"2027-01-24"},"observed_at_utc":t,"source_sha256":"a"*64,"publication_allowed":False,"session_reuse_confirmed":True,"session_hold":None,"price_result":{"api_request_format":"31","site_direct_candidates_v1":{"schema":"jamaica.bg.site-direct-economy-candidates.v1","publication_allowed":False,"rows":[{"id_hotel":"102610231354","id_ns":"104611008065","nights":4,"date":"2027-01-24","id_price":"121110255232","hotel_quota":2,"rub":218493,"flight_groups":[{"n":"0","q":"a0","ids":[CALIBRATED_FLIGHTS[0]]},{"n":"1","q":"a0","ids":[CALIBRATED_FLIGHTS[1]]}]}]}}}}]}
 def run_projection(self):return read_only_projection(self.replay,self.reg,self.dr,now=self.now)["previews"]
 def test_valid(self):
  row=self.run_projection()[0];self.assertEqual(row["price_reference_rub"],218493);self.assertFalse(row["bookable"]);self.assertFalse(row["evidence"]["visual_proof"])
 def test_old_catalog(self):
  self.replay["site_country_sources"][CALIBRATED_SCOPE]["record"]["observed_at_utc"]=(self.now-timedelta(minutes=16)).isoformat();self.assertEqual(self.run_projection(),[])
 def test_q_and_quota(self):
  row=self.replay["site_composition_receipts"][0]["receipt"]["price_result"]["site_direct_candidates_v1"]["rows"][0];row["flight_groups"][1]["q"]="00";self.assertEqual(self.run_projection(),[]);row["flight_groups"][1]["q"]="a0";row["hotel_quota"]=0;self.assertEqual(self.run_projection(),[])
 def test_wrong_source(self):
  self.replay["site_composition_receipts"][0]["receipt"]["source_sha256"]="b"*64;self.assertEqual(self.run_projection(),[])
 def test_bad_identity(self):
  self.dr["hotels"][0]["country"]="Таиланд";self.assertEqual(self.run_projection(),[])
if __name__=="__main__":unittest.main()
