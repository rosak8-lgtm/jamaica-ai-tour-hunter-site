import copy
import datetime as dt
import unittest
from hashlib import sha256
from website_bg.scoped_dispatch226 import review, replay_batch, digest, files_record, policy_pin, local_schedule
from website_bg.scoped_search225 import BoundScope, FilesReceipt, canonical
from website_bg.oracle_frontier import SAFE
from website_bg.test_scoped_search225 import A,B,C,P,DAY,NOW,registry
D = "100510000002"
E = "100510000003"
TH = "100410000051"

def fixture(prefix=False):
    reg=registry()
    reg["cities"].update({D:"Город D",E:"Город E"})
    reg["countries"][TH]="Таиланд"
    for o,c in [(B,TH),(D,C),(E,C)]:
        reg["pairs"].append(dict(origin_id=o, origin=reg["cities"][o],country_id=c,
            country=reg["countries"][c],transport_indicator=2))
    raw=canonical(reg)
    rows=[(1,NOW-1000,"V148","auth","AUTH_COOKIE_302"),(2,NOW-879,"V148","files","OK")] if prefix else []
    chain=[{"old": "preserved"}] if prefix else []
    now=dt.datetime.fromtimestamp(NOW,dt.timezone.utc)
    frontier=dict(schema="jamaica.website-bg.oracle-frontier.v1",status="PLANNED",
        generated_at_utc=now.isoformat(),valid_until_utc=(now+dt.timedelta(minutes=5)).isoformat(),
        ledger_rows=len(rows),known_reservations=len(rows),rows_sha256=digest(rows),
        replay_chain_sha256=digest(chain),registry_sha256=sha256(raw).hexdigest(),
        price_tasks=[],discovery_tasks=[dict(origin_id=o,origin=reg["cities"][o],country_id=c,
        country=reg["countries"][c],reason="NO_VERIFIED_CATALOG") for o,c in [(A,C),(B,C),(B,TH),(D,C),(E,C)]],**SAFE)
    before=dict(rows=rows,chain=chain,gate=("old-pin",rows[-1][1] if rows else None,None,None))
    return frontier,raw,before

def successful(prefix=True):
    f,raw,b=fixture(prefix)
    rv=review(f,raw,NOW)
    tail=[(len(b["rows"])+i+1,NOW+i*121,"V148",op,outcome)
        for i,(op,outcome) in enumerate([("auth","AUTH_COOKIE_302")]+[("files","OK")]*3)]
    after=b["rows"]+tail
    receipts=[]
    for i,s in enumerate(rv["scopes"]):
        scope=BoundScope.from_registry(__import__("json").loads(raw),s["origin_id"],s["country_id"],tail[i+1][1])
        result=dict(country_id=s["country_id"],country=s["country"],refs=[dict(
            country_id=s["country_id"],country=s["country"],id_price=P,date=DAY,
            advertised_nights=[7,9],min_rub_per_person_hint=30000,tid="123")],
            source_sha256="a"*64,scope_rejected_entries=0,conflicting_lists=0,
            source_authenticity_verified=False,network_admission=False,publication_allowed=False)
        receipts.append(files_record(rv,i,FilesReceipt(scope,tail[i+1][1],canonical(result))))
    return f,raw,rv,b,after,(policy_pin(rv),tail[-1][1],None,None),receipts,tail[-1][1]

class ReviewTests(unittest.TestCase):
    def test_three_distinct_cities(self):
        f,r,b=fixture();p=review(f,r,NOW)
        self.assertEqual([s["origin_id"] for s in p["scopes"]],[B,D,E])
        self.assertEqual(p["request_cap"],4)
        self.assertFalse(p["dispatch_allowed"])
    def test_duplicate_scope(self):
        f,r,b=fixture();f["discovery_tasks"].append(f["discovery_tasks"][0])
        with self.assertRaisesRegex(ValueError,"DUPLICATE_OR_UNKNOWN_SCOPE"):review(f,r,NOW)
    def test_wrong_registry_hash(self):
        f,r,b=fixture()
        with self.assertRaisesRegex(ValueError,"REGISTRY_CHANGED"):review(f,r+b" ",NOW)
    def test_expired_frontier(self):
        f,r,b=fixture()
        with self.assertRaises(ValueError):review(f,r,NOW+300)
    def test_only_irkutsk(self):
        f,r,b=fixture();f["discovery_tasks"]=f["discovery_tasks"][:1]
        self.assertEqual(review(f,r,NOW)["request_cap"],0)
    def test_same_city_other_countries(self):
        f,r,b=fixture();f["discovery_tasks"]=f["discovery_tasks"][:3]
        self.assertEqual(len(review(f,r,NOW)["scopes"]),2)
    def test_wrong_city_name(self):
        f,r,b=fixture();f["discovery_tasks"][1]["origin"]="Подмена"
        with self.assertRaises(ValueError):review(f,r,NOW)

class ReplayTests(unittest.TestCase):
    def test_history_and_scope_replay(self):
        a=successful();x=replay_batch(*a)
        self.assertEqual(x["request_count"],4)
        self.assertEqual(x["previous_rows"],2)
        self.assertEqual(x["catalogs"][2]["scope"]["origin_id"],E)
        self.assertEqual(sum(c["refs"] for c in x["catalogs"]),3)
        self.assertFalse(x["publication_allowed"])
        self.assertEqual([t["origin_id"] for t in x["price_tasks"]],[B,D,E])
        self.assertEqual(x["duration_memberships"],6)
        self.assertNotIn("min_rub_per_person_hint",x["price_tasks"][0])
    def bad(self, fn, reason):
        a=list(copy.deepcopy(successful()));fn(a)
        with self.assertRaisesRegex(ValueError,reason):replay_batch(*a)
    def test_stale_replay_no_price_task(self):
        a=list(successful());a[-1]=NOW+86401
        x=replay_batch(*a)
        self.assertEqual(x["price_tasks"],[])
        self.assertEqual(len(x["catalogs"]),3)
    def test_local_schedule(self):
        f,raw,b=fixture();p=review(f,raw,NOW)
        self.assertEqual(local_schedule(p,b,NOW),[NOW,NOW+121,NOW+242,NOW+363])
    def test_long_window_hold(self):
        f,raw,b=fixture()
        b["rows"]=[(i+1,NOW-5000+i*121,"V148","files","OK") for i in range(16)]
        b["gate"]=("old",b["rows"][-1][1],None,None)
        f["ledger_rows"]=f["known_reservations"]=len(b["rows"])
        f["rows_sha256"]=digest(b["rows"])
        p=review(f,raw,NOW)
        self.assertGreater(local_schedule(p,b,NOW)[0],p["deadline_epoch"])
    def test_changed_prefix(self):
        self.bad(lambda a:a[4].__setitem__(0,(1,NOW-1001,"V148","auth","AUTH_COOKIE_302")),"AFTER_PREFIX")
    def test_changed_chain(self):
        self.bad(lambda a:a[3]["chain"].append({}),"BEFORE_PREFIX")
    def test_latch(self):
        self.bad(lambda a:a.__setitem__(5,(*a[5][:3],"HTTP_429")),"AFTER_GATE")
    def test_wrong_op(self):
        self.bad(lambda a:a[4].__setitem__(-1,(*a[4][-1][:3],"price","OK")),"LEDGER_OUTCOME")
    def test_missing_receipt(self):
        self.bad(lambda a:a[6].pop(),"RECEIPT_COUNT")
    def test_swapped_receipts(self):
        self.bad(lambda a:a[6].reverse(),"RECEIPT_BINDING")
    def test_wrong_policy(self):
        self.bad(lambda a:a.__setitem__(5,("x",*a[5][1:])),"AFTER_GATE")
    def test_review_mutation(self):
        self.bad(lambda a:a[2]["scopes"].reverse(),"REVIEW_CHANGED")
    def test_wrong_country(self):
        self.bad(lambda a:a[6][0]["result"].__setitem__("country_id",TH),"FILES_RESULT_SCOPE")
    def test_duplicate_refs(self):
        self.bad(lambda a:a[6][0]["result"]["refs"].append(a[6][0]["result"]["refs"][0]),"REFERENCE_IDENTITY")
    def test_future_receipt(self):
        self.bad(lambda a:a[6][0].__setitem__("observed_epoch",NOW+1000),"RECEIPT_TIME")
    def test_positive_availability_claim(self):
        self.bad(lambda a:a[6][0].__setitem__("publication_allowed",True),"RECEIPT_BINDING")
    def test_bad_pause(self):
        self.bad(lambda a:a[4].__setitem__(3,(4,NOW+1,"V148","files","OK")),"MIN_GAP")
    def test_window_cap(self):
        # prefix has one attempt within the final request's 900s window.
        a=list(successful())
        self.assertEqual(replay_batch(*a)["request_count"],4)
        f,raw,b=fixture()
        b["rows"]=[(1,NOW-200,"V148","files","OK")]
        b["gate"]=("old",NOW-200,None,None)
        f["ledger_rows"]=f["known_reservations"]=1
        f["rows_sha256"]=digest(b["rows"])
        p=review(f,raw,NOW)
        tail=[(i+2,NOW+121*i,"V148",op,out) for i,(op,out) in enumerate([("auth","AUTH_COOKIE_302")]+[("files","OK")]*3)]
        with self.assertRaisesRegex(ValueError,"WINDOW_LIMIT"):
            replay_batch(f,raw,p,b,b["rows"]+tail,(policy_pin(p),tail[-1][1],None,None),[],tail[-1][1])

if __name__=="__main__":unittest.main()
