import copy
from datetime import datetime,timedelta,timezone
from email.utils import format_datetime
import gzip
import hashlib
import json
import unittest
from unittest.mock import patch
from website_bg import fltx_reference as ref

NOW=datetime(2026,12,15,11,tzinfo=timezone.utc)
def matrix():
    # Same three-city transport matrix as the reviewed V154 fixture.
    return {"flt":[[100410000051,{"n":"Таиланд"}],[100410644207,{"n":"Китай"}]],
            "flt2":[[int(ref.IRKUTSK),{"n":"Иркутск","t":[3,2]}],
                    [100510000863,{"n":"Москва","t":[3,1]}],
                    [100510001075,{"n":"Тестовый город","t":[0,2]}]]}

def body(m=None):
    return ("var BG_FLTX = "+json.dumps(matrix() if m is None else m,ensure_ascii=False)+";").encode()

def receipt(raw):
    end=NOW-timedelta(seconds=15)
    return {"schema":"jamaica.bg.fltx.receipt.v1","operation":"fltx_reference","url":ref.URL,
            "http_status":200,"started_at_utc":(end-timedelta(seconds=2)).isoformat(),
            "completed_at_utc":end.isoformat(),"body_sha256":hashlib.sha256(raw).hexdigest(),
            "reservation_id":123,"outcome":"OK","redirect_count":0,"content_encoding":"identity",
            "http_date":format_datetime(end),"http_age":0}

class FltxReferenceTests(unittest.TestCase):
    def setUp(self):
        self.old=ref.build_registry(matrix(),NOW-timedelta(days=11))
        self.raw=body()
        self.receipt=receipt(self.raw)

    def prepare(self,raw=None,r=None,old=None,now=NOW):
        return ref.prepare(self.old if old is None else old,self.raw if raw is None else raw,
                           self.receipt if r is None else r,now=now)

    def test_original_matrix_and_observation(self):
        before=copy.deepcopy(self.old);result=self.prepare()
        self.assertEqual(self.old,before)
        self.assertEqual(result["after"]["pairs"],4)
        self.assertEqual(result["after"]["origins"],3)
        self.assertEqual(result["registry"]["observed_at_utc"],self.receipt["completed_at_utc"])
        self.assertEqual(result["registry"]["reference_body_sha256"],self.receipt["body_sha256"])
        self.assertFalse(result["dispatch_allowed"])
        self.assertFalse(result["registry_written"])
        self.assertEqual(result["provider_requests_by_adapter"],0)

    def test_parse_without_execution_and_duplicate_keys(self):
        for raw in ('BG_FLTX = dangerous()', 'BG_FLTX={"flt":[],"flt":[],"flt2":[]}',
                    'BG_FLTX={"flt":[],"flt2":[],"x":NaN}',
                    'BG_FLTX={"flt":[],"flt2":[]}; BG_FLTX={"flt":[],"flt2":[]}'):
            with self.assertRaises(ValueError):ref.read_matrix(raw)

    def test_transport_and_dimension_fail_closed(self):
        for flags in ([True,2],[2],[0,0],[2,256]):
            m=matrix();m["flt2"][0][1]["t"]=flags
            raw=body(m)
            with self.assertRaises(ValueError):self.prepare(raw,receipt(raw))

    def test_http_errors_redirect_and_hash(self):
        for key,value in (("http_status",429),("http_status",403),("http_status",503),
                          ("redirect_count",1),("url","https://example.invalid/"),("body_sha256","0"*64),
                          ("reservation_id",True),("outcome","UNCERTAIN"),("http_age",3601)):
            with self.assertRaises(ValueError):self.prepare(r={**self.receipt,key:value})

    def test_replay_and_clock(self):
        for r in ({**self.receipt,"completed_at_utc":(NOW+timedelta(seconds=1)).isoformat()},
                  {**self.receipt,"started_at_utc":(NOW-timedelta(minutes=3)).isoformat()},
                  {**self.receipt,"http_date":format_datetime(NOW-timedelta(hours=2))}):
            with self.assertRaises(ValueError):self.prepare(r=r)
        with self.assertRaises(ValueError):self.prepare(now=NOW+timedelta(minutes=6))

    def test_gzip_and_limits(self):
        self.assertEqual(self.prepare(gzip.compress(self.raw),{**self.receipt,"content_encoding":"gzip"})["after"]["pairs"],4)
        with patch.object(ref,"LIMIT",100):
            with self.assertRaisesRegex(ValueError,"BODY_LIMIT"):ref.decode_wire(gzip.compress(b"x"*101),"gzip")
        with self.assertRaises(ValueError):ref.decode_wire(b"x","br")

    def test_anomalous_drop(self):
        m=matrix();m["flt2"]=m["flt2"][:1];m["flt2"][0][1]["t"]=[2,0]
        raw=body(m)
        with self.assertRaisesRegex(ValueError,"ROUTE_COUNT_DROP"):self.prepare(raw,receipt(raw))

    def test_request_is_never_admission(self):
        state={"schema":"jamaica.site-bot.v1","last_completed_at_utc":(NOW-timedelta(minutes=10)).isoformat()}
        spec=ref.request_spec(self.old,state,now=NOW)
        self.assertEqual(spec["status"],"NEEDS_COMMON_ADMISSION")
        self.assertEqual(spec["max_http_requests"],1)
        self.assertFalse(spec["dispatch_allowed"])
        state.update(provider_hold_until_utc=(NOW+timedelta(minutes=10)).isoformat())
        self.assertEqual(ref.request_spec(self.old,state,now=NOW)["status"],"SITE_GUARD_HOLD")
        fresh=ref.build_registry(matrix(),NOW-timedelta(hours=1))
        self.assertEqual(ref.request_spec(fresh,state,now=NOW)["status"],"NOT_DUE")

if __name__=="__main__":unittest.main()
