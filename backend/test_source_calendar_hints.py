import unittest
from datetime import datetime,timedelta,timezone
from scripts.source_calendar_hints import project,collect,ORIGIN,CLASSIFICATION
from pathlib import Path
class Tests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,4,12,tzinfo=timezone.utc)
        self.cid="100410839865"
        self.at={"at":(self.now-timedelta(minutes=1)).isoformat(),"ok":True}
        self.x={"schema":"jamaica.bg-api-calendar.v140","classification":CLASSIFICATION,"origin_id":ORIGIN,
                "country_id":self.cid,"observed_at_utc":self.now.isoformat(),"accepted_lists":1,
                "dates":[{"date":"2026-12-12","nights":[1,5,7]}],
                "lists":[{"date":"2026-12-12","id_price":"123456789","nights":[1,5,7],"secret":"never publish"}]}
    def test_project(self):
        p=project(self.x,self.cid,self.at,self.now)
        self.assertEqual(p["dates"],[{"date":"2026-12-12","nights":[5,7]}])
        self.assertEqual(set(p),{"country","observed_at_utc","dates"})
        self.assertNotIn("123456789",str(p))
    def test_stale(self):
        with self.assertRaises(ValueError):project(self.x,self.cid,self.at,self.now+timedelta(hours=3))
    def test_mismatch(self):
        self.x["lists"][0]["nights"]=[7]
        with self.assertRaises(ValueError):project(self.x,self.cid,self.at,self.now)
    def test_no_success(self):
        with self.assertRaises(ValueError):project(self.x,self.cid,{**self.at,"ok":False},self.now)
    def test_scope(self):
        self.x["origin_id"]="wrong"
        with self.assertRaises(ValueError):project(self.x,self.cid,self.at,self.now)
    def test_collect(self):
        state={"schema":"jamaica.site-bot.v1","v140_calendar_attempts":{self.cid:self.at}}
        path=Path("/private/state.json")
        def read(p,limit):
            if p==path:return state
            if p.name==f"api-calendar-v140-{self.cid}.json":return self.x
            raise FileNotFoundError
        p=collect(path,{"countries":[{"name":"Индия"}]},read,self.now)
        self.assertEqual(len(p["countries"]),1)
        self.assertEqual(p["classification"],CLASSIFICATION)

    def test_unrelated_attempt_change_retains_fresh_calendar(self):
        from copy import deepcopy
        other="100410000047"
        first={"schema":"jamaica.site-bot.v1","v140_calendar_attempts":{self.cid:dict(self.at),other:dict(self.at)}}
        latest=deepcopy(first)
        latest["v140_calendar_attempts"][other]["ok"]=False
        states=iter((first,latest))
        path=Path("/private/state.json")
        def read(p,limit):
            if p==path:return next(states)
            if p.name==f"api-calendar-v140-{self.cid}.json":return self.x
            if p.name==f"api-calendar-v140-{other}.json":return {**self.x,"country_id":other}
            raise FileNotFoundError
        reasons={}
        p=collect(path,{"countries":[{"name":"Индия"},{"name":"Египет"}]},read,self.now,diagnostics=reasons)
        self.assertEqual([r["country"] for r in p["countries"]],["Индия"])
        self.assertEqual(reasons["Индия"],"FRESH")
        self.assertEqual(reasons["Египет"],"ATTEMPT_CHANGED")

    def test_invalid_second_state_fails_closed(self):
        first={"schema":"jamaica.site-bot.v1","v140_calendar_attempts":{self.cid:self.at}}
        states=iter((first,{"schema":"wrong","v140_calendar_attempts":first["v140_calendar_attempts"]}))
        path=Path("/private/state.json")
        def read(p,limit):
            return next(states) if p==path else self.x
        reasons={}
        p=collect(path,{"countries":[{"name":"Индия"}]},read,self.now,diagnostics=reasons)
        self.assertEqual(p["countries"],[])
        self.assertEqual(reasons["Индия"],"STATE_OR_DIRECTORY_HOLD")

    def test_missing_and_failed_attempt_diagnostics(self):
        other="100410000047"
        state={"schema":"jamaica.site-bot.v1","v140_calendar_attempts":{other:{"ok":False}}}
        path=Path("/private/state.json")
        def read(p,limit):
            if p==path:return state
            raise AssertionError("must not read unavailable calendar")
        reasons={}
        p=collect(path,{"countries":[{"name":"Индия"},{"name":"Египет"}]},read,self.now,diagnostics=reasons)
        self.assertEqual(p["countries"],[])
        self.assertEqual(reasons["Индия"],"NO_ATTEMPT")
        self.assertEqual(reasons["Египет"],"ATTEMPT_NOT_SUCCESSFUL")

    def test_parallel_local_reads_preserve_order_and_scope(self):
        from threading import Barrier
        other="100410000047"
        gate=Barrier(2,timeout=5)
        state={"schema":"jamaica.site-bot.v1","v140_calendar_attempts":{self.cid:dict(self.at),other:dict(self.at)}}
        path=Path("/private/state.json")
        def read(p,limit):
            if p==path:return state
            if p.name not in (f"api-calendar-v140-{self.cid}.json",f"api-calendar-v140-{other}.json"):
                raise AssertionError("unexpected local read")
            gate.wait()
            return {**self.x,"country_id":other if p.name==f"api-calendar-v140-{other}.json" else self.cid}
        reasons={}
        result=collect(path,{"countries":[{"name":"Индия"},{"name":"Египет"}]},read,self.now,diagnostics=reasons)
        self.assertEqual([r["country"] for r in result["countries"]],["Египет","Индия"])
        self.assertEqual(reasons["Индия"],"FRESH")
        self.assertEqual(reasons["Египет"],"FRESH")

    def test_provably_expired_attempt_skips_large_calendar_read(self):
        state={"schema":"jamaica.site-bot.v1","v140_calendar_attempts":{
            self.cid:{"at":(self.now-timedelta(minutes=130,seconds=1)).isoformat(),"ok":True}}}
        path=Path("/private/state.json")
        reads=[]
        def read(p,limit):
            reads.append(p)
            if p==path:return state
            raise AssertionError("expired calendar must not be read")
        reasons={}
        result=collect(path,{"countries":[{"name":"Индия"}]},read,self.now,diagnostics=reasons)
        self.assertEqual(result["countries"],[])
        self.assertEqual(reasons["Индия"],"STALE_OR_UNLINKED")
        self.assertEqual(reads,[path,path])

    def test_calendar_at_exact_expiry_boundary_is_still_read(self):
        state={"schema":"jamaica.site-bot.v1","v140_calendar_attempts":{
            self.cid:{"at":(self.now-timedelta(minutes=130)).isoformat(),"ok":True}}}
        path=Path("/private/state.json")
        def read(p,limit):
            if p==path:return state
            return {**self.x,"observed_at_utc":(self.now-timedelta(hours=2)).isoformat()}
        reasons={}
        result=collect(path,{"countries":[{"name":"Индия"}]},read,self.now,diagnostics=reasons)
        self.assertEqual(len(result["countries"]),1)
        self.assertEqual(reasons["Индия"],"FRESH")
