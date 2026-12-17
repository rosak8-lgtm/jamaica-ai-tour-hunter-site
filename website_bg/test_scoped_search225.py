import datetime as dt
import unittest
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit
from website_bg.scoped_search225 import BoundScope, FilesReceipt, canonical, flags

UTC = dt.timezone.utc
NOW = int(dt.datetime(2026,12,17,tzinfo=UTC).timestamp())
A = '100510397223'
B = '100510000001'
C = '100410419078'
P = '121123456789'
DAY = '2027-01-10'

def registry(epoch=NOW):
    return {"schema":"jamaica.origin-registry.v1",
            "classification":"SEARCH_SCOPE_ONLY_NOT_OFFERS", "source":"BG_FLTX",
            "observed_at_utc":dt.datetime.fromtimestamp(epoch,UTC).isoformat(),
            "cities":{A:"Иркутск",B:"Тестовый город"},
            "countries":{C:"Вьетнам"},
            "pairs":[{"origin_id":x,"origin":n,"country_id":C,"country":"Вьетнам","transport_indicator":2}
                     for x,n in ((A,"Иркутск"),(B,"Тестовый город"))]}

def bound(origin=B, now=NOW):
    return BoundScope.from_registry(registry(),origin,C,now)

def receipt(origin=B, date=DAY):
    ref = dict(country_id=C,country="Вьетнам",id_price=P,date=date,
               advertised_nights=[7,9],tid="123",min_rub_per_person_hint=30000)
    return FilesReceipt(bound(origin),NOW,canonical(dict(country_id=C,country="Вьетнам",refs=[ref])))

class ScopeTests(unittest.TestCase):
    def test_scope_path(self):
        self.assertEqual(parse_qs(urlsplit(bound().files_path(NOW)).query),
                         {"action":["files"],"flt":[C],"flt2":[B],"xml":["11"]})
    def test_legacy_origin(self):
        self.assertIn("flt2="+A,bound(A).files_path(NOW))
    def test_unknown(self):
        with self.assertRaises(ValueError):bound("9999999")
    def test_future(self):
        with self.assertRaises(ValueError):BoundScope.from_registry(registry(NOW+1),B,C,NOW)
    def test_expiration(self):
        with self.assertRaises(ValueError):bound().files_path(NOW+86400)
    def test_duplicate(self):
        r=registry();r["pairs"].append(r["pairs"][0])
        with self.assertRaises(ValueError):BoundScope.from_registry(r,B,C,NOW)
    def test_transport(self):
        r=registry();r["pairs"][1]["transport_indicator"]=1
        with self.assertRaises(ValueError):BoundScope.from_registry(r,B,C,NOW)
    def test_cross_city_key(self):
        self.assertNotEqual(receipt(A).price(P,DAY,NOW).key(),receipt(B).price(P,DAY,NOW).key())
    def test_unknown_list(self):
        with self.assertRaises(ValueError):receipt().price("9999999",DAY,NOW)
    def test_stale_files(self):
        with self.assertRaises(ValueError):replace(receipt(),observed=NOW-1).price(P,DAY,NOW)
    def test_today(self):
        with self.assertRaises(ValueError):receipt(date="2026-12-17").price(P,"2026-12-17",NOW)
    def test_flags(self):
        self.assertEqual(flags(),dict(network_admission=False,publication_allowed=False,bookable=False,verified_offers=0))
if __name__ == "__main__":unittest.main()
