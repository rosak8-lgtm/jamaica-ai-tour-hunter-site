import unittest
from datetime import datetime, timedelta, timezone
from scripts import source_calendar_directory as c

NOW=datetime(2026,11,29,5,53,24,tzinfo=timezone.utc)
CID="100410000047"
NAME="Египет"
class Tests(unittest.TestCase):
    def setUp(self):
        self.pair=dict(origin_id=c.ORIGIN_ID,origin=c.ORIGIN,country_id=CID,country=NAME,transport_indicator=2)
        self.reg=dict(schema="jamaica.origin-registry.v1",source="BG_FLTX",classification="SEARCH_SCOPE_ONLY_NOT_OFFERS",observed_at_utc=NOW.isoformat(),cities={c.ORIGIN_ID:c.ORIGIN},countries={CID:NAME},pairs=[self.pair])
        self.directory={"countries":[dict(id=CID,name=NAME,has_tour_catalog=True)]}
        self.calendar=dict(schema="jamaica.bg-api-calendar.v140",classification=c.CLASSIFICATION,origin_id=c.ORIGIN_ID,country_id=CID,observed_at_utc=NOW.isoformat(),dates=[dict(date="2026-12-01",nights=[7,8,7]),dict(date="2026-12-01",nights=[9])],lists=[dict(id_price="PRIVATE",url="https://example.test",price=1000)])
    def build(self):
        return c.build(self.reg,self.directory,{CID:self.calendar},NOW)
    def test_projection_and_union(self):
        out=self.build()
        self.assertEqual(out["routes"][0]["dates"],[dict(date="2026-12-01",nights=[7,8,9])])
        self.assertEqual(set(out["routes"][0]),{"origin","country","observed_at_utc","dates"})
        self.assertNotIn("PRIVATE",str(out))
    def test_stale(self):
        self.calendar["observed_at_utc"]=(NOW-timedelta(seconds=7201)).isoformat()
        self.assertEqual(self.build()["routes"],[])
    def test_future(self):
        self.calendar["observed_at_utc"]=(NOW+timedelta(minutes=2)).isoformat()
        self.assertEqual(self.build()["routes"],[])
    def test_scope(self):
        self.calendar["origin_id"]="10000000000"
        self.assertEqual(self.build()["routes"],[])
    def test_duplicate_registry(self):
        self.reg["pairs"].append(self.pair)
        self.assertEqual(self.build()["routes"],[])
    def test_unknown_country(self):
        self.directory["countries"][0]["name"]="Индия"
        self.assertEqual(self.build()["routes"],[])
    def test_wrong_classification(self):
        self.calendar["classification"]="OFFERS"
        self.assertEqual(self.build()["routes"],[])
    def test_invalid_dates_and_durations(self):
        self.calendar["dates"]=[dict(date="2026-02-30",nights=[7]),dict(date="2026-12-01",nights=[True]),dict(date="2026-12-01",nights=[181])]
        self.assertEqual(self.build()["routes"],[])
    def test_short_durations_preserved_as_metadata(self):
        self.calendar["dates"]=[dict(date="2026-12-01",nights=[1,2])]
        self.assertEqual(self.build()["routes"][0]["dates"][0]["nights"],[1,2])
    def test_registry_stale(self):
        self.reg["observed_at_utc"]=(NOW-timedelta(days=2)).isoformat()
        self.assertEqual(self.build()["routes"],[])
if __name__=="__main__":unittest.main()
