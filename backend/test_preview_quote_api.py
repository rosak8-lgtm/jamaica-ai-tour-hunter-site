"""Offline WSGI acceptance with existing synthetic quote engine fixtures."""
import io
import json
import unittest
from datetime import datetime,timezone,timedelta
from contextlib import contextmanager
from backend.preview_quote_api import create_app, RateHold, ORIGIN, ROUTE
from backend.preview_quote_engine import PreviewQuoteEngine
from backend.supplier_hold import SupplierHold
from backend.test_preview_quote_engine import Repo,Supplier

class Tests(unittest.TestCase):
    def setUp(self):
        self.repo=Repo();self.supplier=Supplier(self.repo)
        self.engine=PreviewQuoteEngine(self.repo,self.supplier)
        self.grants=[];self.hold=False
        self.token="t"*48
        self.body={"preview_id":self.repo.p["id"],"adults":2,"children":0,"on_request_accepted":False}
    @contextmanager
    def permit(self,buyer,preview):
        if self.hold:raise RateHold()
        self.grants.append((buyer,preview))
        yield
    def call(self,*,body=None,raw=None,enabled=True,origin=ORIGIN,token=None,method="POST",path=ROUTE):
        app=create_app(self.engine,lambda t:("buyer_12345678" if t==self.token else "other_buyer_987" if t=="y"*48 else None),self.permit,enabled=enabled,
                       quote_lookup=lambda key,buyer:self.repo.private.get(key))
        raw=json.dumps(self.body if body is None else body).encode() if raw is None else raw
        env={"PATH_INFO":path,"REQUEST_METHOD":method,"HTTP_ORIGIN":origin,
             "HTTP_AUTHORIZATION":"Bearer "+(self.token if token is None else token),
             "CONTENT_TYPE":"application/json","CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw)}
        meta=[]
        out=b"".join(app(env,lambda s,h:meta.extend([s,dict(h)])))
        return int(meta[0].split()[0]),json.loads(out) if out else None,meta[1]
    def test_exact_quote(self):
        status,body,headers=self.call()
        self.assertEqual(status,200);self.assertEqual(body["status"],"QUOTE_READY")
        self.assertFalse(body["booked"]);self.assertTrue(body["contract_required"])
        self.assertNotIn("buyer_id",body)
        self.assertEqual(self.repo.private[body["offer_id"]]["buyer_id"],"buyer_12345678")
        self.assertEqual(len(self.grants),1);self.assertEqual(len(self.supplier.calls),1)
        self.assertEqual(headers["Cache-Control"],"no-store")
    def test_default_off(self):
        self.assertEqual(self.call(enabled=False)[0],503)
        self.assertEqual(self.supplier.calls,[])
    def test_auth(self):
        for token in ("","x"*48):
            self.assertEqual(self.call(token=token)[0],401)
        self.assertEqual(self.supplier.calls,[])
    def test_origin(self):
        status,body,headers=self.call(origin="https://untrusted.example")
        self.assertEqual(status,403);self.assertNotIn("Access-Control-Allow-Origin",headers)
        self.assertEqual(self.grants,[])
    def test_preflight(self):
        self.assertEqual(self.call(method="OPTIONS")[0],204)
        self.assertEqual(self.supplier.calls,[])
    def test_reject_client_identity_and_price(self):
        for key in ("buyer_id","total_rub","supplier_id","password"):
            self.assertEqual(self.call(body={**self.body,key:"x"})[0],422)
        self.assertEqual(self.grants,[])
    def test_other_party_and_bad_id(self):
        for patch in ({"adults":1},{"adults":True},{"children":1},{"preview_id":"an_"+"a"*24}):
            self.assertEqual(self.call(body={**self.body,**patch})[0],422)
        self.assertEqual(self.grants,[])
    def test_duplicate_json(self):
        self.assertEqual(self.call(raw=b'{"adults":2,"adults":2}')[0],422)
        self.assertEqual(self.grants,[])
    def test_rate_hold(self):
        self.hold=True
        self.assertEqual(self.call()[0],429)
        self.assertEqual(self.supplier.calls,[])
    def test_no_places(self):
        self.supplier.patches={"flight_back_available":False}
        self.assertEqual(self.call()[0],409)
        self.assertEqual(self.repo.private,{})
    def test_no_booking_route(self):
        self.assertEqual(self.call(path="/v1/booking")[0],404)
        self.assertEqual(self.supplier.calls,[])
    def test_large_body(self):
        self.assertEqual(self.call(raw=b"x"*2049)[0],413)
        self.assertEqual(self.grants,[])

    def private_path(self):
        status,body,_=self.call()
        self.assertEqual(status,200)
        return "/v1/private-quotes/"+body["offer_id"]
    def test_private_quote_owner_and_no_supplier_call(self):
        path=self.private_path()
        status,body,headers=self.call(method="GET",path=path)
        self.assertEqual(status,200)
        self.assertEqual(body["offer"]["total_rub"],100000)
        self.assertNotIn("buyer_id",body["offer"])
        self.assertNotIn("hotel_id",body["offer"])
        self.assertEqual(headers["Cache-Control"],"no-store")
        self.assertEqual(len(self.supplier.calls),1)
        self.assertEqual(len(self.grants),1)
    def test_private_quote_wrong_buyer_and_expired(self):
        path=self.private_path()
        self.assertEqual(self.call(method="GET",path=path,token="y"*48)[0],404)
        self.assertEqual(self.call(method="GET",path=path,token="x"*48)[0],401)
        offer=next(iter(self.repo.private.values()))
        offer["expires_at"]=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
        self.assertEqual(self.call(method="GET",path=path)[0],404)
        self.assertEqual(len(self.supplier.calls),1)
    def test_private_quote_no_side_effect_and_disabled(self):
        path=self.private_path()
        self.assertEqual(self.call(method="POST",path=path)[0],405)
        self.assertEqual(self.call(method="GET",path=path,enabled=False)[0],503)
        self.assertEqual(len(self.repo.private),1)
        self.assertEqual(len(self.supplier.calls),1)

    def test_supplier_hold_reaches_permit_before_http_mapping(self):
        seen=[]
        def supplier(*args):
            raise SupplierHold(429,"3600")
        self.supplier.check_preview=supplier
        @contextmanager
        def permit(buyer,preview):
            try:yield
            except SupplierHold as exc:
                seen.append((exc.status,exc.seconds))
                raise
        self.permit=permit
        status,body,_=self.call()
        self.assertEqual(status,503)
        self.assertEqual(body,{"error":"SUPPLIER_TEMPORARILY_UNAVAILABLE"})
        self.assertEqual(seen,[(429,3600)])
        self.assertEqual(self.repo.private,{})
