import copy
from datetime import timedelta
import hashlib
import unittest
from xml.sax.saxutils import escape

from scripts.bg_origin_scope import IRKUTSK_ID
from website_bg.controller_frontier import make_plan
from website_bg.minprice_reference import LIMIT, URL, hints
from website_bg.test_controller_frontier import NOW, VN, fixture


def entry(*, oid=IRKUTSK_ID, country=VN, pid="121110000001",
          date="13.01.2027", nights=7, link=None):
    if link is None:
        link = (f"http://www.bgoperator.ru/main5.shtml?action=price&tid=211"
                f"&flt={country}&flt2={oid}&id_price={pid}&data={date}&f3=3*")
    return (f"<entry><country><id>{country}</id><name>TEST</name></country>"
            f"<city>{oid}</city><cost><amount>99999</amount><valute>RUB</valute></cost>"
            f"<duration>{nights}</duration><date>{date}</date><url>{escape(link)}</url></entry>")


def snapshot(*entries, now=NOW, origin=IRKUTSK_ID, raw=None, **overrides):
    raw = raw if raw is not None else ('<?xml version="1.0" encoding="UTF-8"?>'
          '<root>' + ''.join(entries) + '</root>').encode()
    receipt = dict(schema="jamaica.bg.minprice.receipt.v1", origin_id=origin,
                   url=URL+origin, http_status=200, redirect_count=0,
                   completed_at_utc=now.isoformat(), body_sha256=hashlib.sha256(raw).hexdigest())
    receipt.update(overrides)
    return raw, receipt


class MinpriceTests(unittest.TestCase):
    def test_duplicates_dedup_and_prices_never_returned(self):
        raw, rec = snapshot(entry(), entry())
        keys, status = hints(raw, rec, now=NOW)
        self.assertEqual(keys, {(IRKUTSK_ID, VN, "121110000001", "2027-01-13", 7)})
        self.assertEqual(status, "REFERENCE_HINTS_ONLY")
        self.assertNotIn("99999", str(keys))
        self.assertNotIn("http", str(keys))

    def test_exact_match_changes_order_not_coverage(self):
        r, v = fixture()
        before = copy.deepcopy((r, v))
        p = make_plan(r, v, now=NOW, minprice_snapshot=snapshot(
            entry(date="13.01.2028"), entry(pid="121110000002", nights=10)))
        self.assertEqual((r, v), before)
        self.assertEqual([x["depart_date"] for x in p["price_tasks"]],
                         ["2027-01-13", "2027-01-13", "2028-01-13"])
        self.assertEqual([x["id_price"] for x in p["price_tasks"]],
                         ["121110000002", "121110000001", "121110000001"])
        self.assertEqual(p["minprice_priority_tasks"], 2)
        self.assertEqual(p["minprice_unique_hints"], 2)
        self.assertFalse(p["dispatch_allowed"])
        self.assertFalse(p["publication_allowed"])
        self.assertFalse(p["bookable"])
        self.assertEqual(p["provider_requests"], 0)
        self.assertNotIn("99999", str(p))
        self.assertEqual(p["discovery_tasks"], make_plan(r,v,now=NOW)["discovery_tasks"])

    def test_wrong_nights_unknown_list_and_other_origin(self):
        r,v=fixture()
        for s in (snapshot(entry(nights=9), entry(pid="121110000099")),
                  snapshot(entry(oid="10000001"),origin="10000001")):
            p=make_plan(r,v,now=NOW,minprice_snapshot=s)
            self.assertEqual(p["minprice_priority_tasks"],0)
            self.assertEqual(p["price_tasks"],make_plan(r,v,now=NOW)["price_tasks"])

    def test_stale_and_future(self):
        for t, status in ((NOW-timedelta(minutes=15,seconds=1),"STALE_REFERENCE_IGNORED"),
                          (NOW+timedelta(seconds=1),"INVALID_REFERENCE_IGNORED")):
            r,v=fixture()
            p=make_plan(r,v,now=NOW,minprice_snapshot=snapshot(entry(),now=t))
            self.assertEqual(p["minprice_status"],status)
            self.assertEqual(p["price_tasks"],make_plan(r,v,now=NOW)["price_tasks"])
        self.assertEqual(hints(*snapshot(entry(),now=NOW-timedelta(minutes=15)),now=NOW)[1],
                         "REFERENCE_HINTS_ONLY")

    def test_xml_attack_and_limits(self):
        for raw in (b'<!DOCTYPE root [<!ENTITY x "x">]><root>&x;</root>',
                    '<root/>'.encode('utf-16'), b'<root><entry>', b'x'*(LIMIT+1)):
            with self.subTest(raw=raw[:60]), self.assertRaises(ValueError):
                hints(*snapshot(raw=raw),now=NOW)

    def test_link_confusion_and_scope(self):
        target=(f"https://www.bgoperator.ru/main5.shtml?action=price&flt={VN}"
                f"&flt2={IRKUTSK_ID}&id_price=121110000001&data=13.01.2027")
        bad=(target.replace("www.bgoperator.ru","www.bgoperator.ru.evil.example"),
             target.replace("www.bgoperator.ru","www.bgoperator.ru@evil.example"),
             target.replace("main5.shtml","tozaya"),
             target+"&id_price=121110000002",
             target.replace("13.01.2027","14.01.2027"))
        for link in bad:
            with self.subTest(link=link),self.assertRaises(ValueError):
                hints(*snapshot(entry(link=link)),now=NOW)

    def test_scope_digest_and_response(self):
        for overrides in ({"body_sha256":"0"*64},{"http_status":429},
                          {"redirect_count":1},{"url":URL+"10000001"}):
            with self.subTest(overrides=overrides),self.assertRaises(ValueError):
                hints(*snapshot(entry(),**overrides),now=NOW)
        with self.assertRaises(ValueError):
            hints(*snapshot(entry(oid="10000001")),now=NOW)

    def test_does_not_clear_quarantine_or_guard_or_expired_registry(self):
        r,v=fixture()
        refs=v["country_sources"][VN]["record"]["result"]["refs"]
        refs.append(dict(refs[0],id_price="121110244039",date="2027-01-11"))
        s=snapshot(entry(pid="121110244039",date="11.01.2027"))
        p=make_plan(r,v,now=NOW,minprice_snapshot=s)
        self.assertEqual(p["minprice_priority_tasks"],0)
        self.assertEqual(p["historical_incident_tasks_held"],1)
        v["gate"]=(*v["gate"][:2],None,"HTTP_429")
        with self.assertRaisesRegex(ValueError,"REPLAY_NOT_QUIET"):
            make_plan(r,v,now=NOW,minprice_snapshot=s)
        r["observed_at_utc"]=(NOW-timedelta(days=2)).isoformat()
        p=make_plan(r,v,now=NOW,minprice_snapshot=s)
        self.assertEqual(p["price_tasks"],[])

    def test_missing_or_stale_catalog_is_never_replaced(self):
        r,v=fixture()
        v["country_sources"][VN]["record"]["observed_at_utc"]=(NOW-timedelta(days=2)).isoformat()
        p=make_plan(r,v,now=NOW,minprice_snapshot=snapshot(entry()))
        self.assertEqual(p["price_tasks"],[])
        self.assertEqual(p["minprice_priority_tasks"],0)

    def test_invalid_optional_reference_does_not_suppress_other_searches(self):
        r,v=fixture()
        p=make_plan(r,v,now=NOW,minprice_snapshot=snapshot(raw=b"bad XML"))
        self.assertEqual(p["minprice_status"],"INVALID_REFERENCE_IGNORED")
        self.assertEqual(p["price_tasks"],make_plan(r,v,now=NOW)["price_tasks"])


if __name__ == "__main__":
    unittest.main()
