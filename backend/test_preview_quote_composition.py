import hashlib
import io
import json
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from datetime import timedelta
from backend.test_customer_inquiry import Tests as InquiryFixture
from backend.test_preview_quote_engine import supplier_quote
from backend.preview_quote_composition import VerifiedQuoteRepository,build_quote_app
from backend.preview_quote_api import ORIGIN,ROUTE

class Tests(unittest.TestCase):
    def setUp(self):
        self.f=InquiryFixture();self.f.setUp();self.addCleanup(self.f.tearDown)
        self.f.row["hotel_id"]="102610001486"
        self.f.write()
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name).resolve()/"quotes.sqlite"
        self.calls=[]
    def check_preview(self,p,adults,children):
        self.calls.append(p["id"])
        return supplier_quote(p)
    def app(self,enabled=True):
        return build_quote_app(catalog_root=self.f.root,db_path=self.db,supplier=self,
            authenticate=lambda t:"buyer_12345678" if t=="a"*48 else None,
            permit=lambda *args:nullcontext(),enabled=enabled)
    def request(self,app,path=ROUTE,method="POST"):
        raw=json.dumps({"preview_id":self.f.pid,"adults":2,"children":0,"on_request_accepted":False}).encode()
        env={"PATH_INFO":path,"REQUEST_METHOD":method,"HTTP_ORIGIN":ORIGIN,"HTTP_AUTHORIZATION":"Bearer "+"a"*48,
             "CONTENT_TYPE":"application/json","CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw)}
        status=[]
        result=b"".join(app(env,lambda s,h:status.append(int(s.split()[0]))))
        return status[0],json.loads(result)
    def test_sharded_quote_persists_and_reopens(self):
        shard_dir=self.f.root/"tour-previews-shards";shard_dir.mkdir(mode=0o700)
        shard={"schema":"jamaica.tour-preview-shard.v1","refreshed_at_utc":self.f.stamp,
               "bookable":False,"quote_verified":False,"availability_verified":False,"previews":[self.f.row]}
        path=shard_dir/"part-001.json";path.write_text(json.dumps(shard));path.chmod(0o600)
        self.f.feed.update(previews=[],refreshed_at_utc=self.f.stamp,shards=[{"path":"tour-previews-shards/part-001.json","count":1,"sha256":hashlib.sha256(path.read_bytes()).hexdigest()}])
        self.f.write()
        status,result=self.request(self.app())
        self.assertEqual(status,200)
        status,body=self.request(self.app(),"/v1/private-quotes/"+result["offer_id"],"GET")
        self.assertEqual(status,200);self.assertEqual(body["offer"]["total_rub"],100000)
        self.assertEqual(len(self.calls),1)
        self.assertNotIn(result["offer_id"],(self.f.root/"tour-previews.json").read_text())
    def test_stale_proof_prevents_supplier(self):
        self.f.proof["observed_at_utc"]=(self.f.now-timedelta(minutes=16)).isoformat()
        self.f.write()
        self.assertEqual(self.request(self.app())[0],409)
        self.assertEqual(self.calls,[])
    def test_disabled(self):
        self.assertEqual(self.request(self.app(False))[0],503)
        self.assertEqual(self.calls,[])
    def test_db_outside_catalog(self):
        with self.assertRaises(ValueError):
            VerifiedQuoteRepository(self.f.root,self.f.root/"quotes.sqlite")
    def test_unsafe_directory(self):
        self.db.parent.chmod(0o755)
        with self.assertRaises(ValueError):
            self.app()
    def test_wrong_source_id(self):
        repo=VerifiedQuoteRepository(self.f.root,self.db)
        self.assertIsNone(repo.get_preview("an_"+"a"*24))
