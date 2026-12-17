import datetime as dt
from pathlib import Path
import unittest
from website_bg.scoped_preview226 import preview
from website_bg.test_scoped_dispatch226 import fixture, NOW
class Preview(unittest.TestCase):
    def test_fresh_replay(self):
        f,r,_=fixture();f["registered_scopes"]=5
        seen=[]
        def worker(h,p):seen.append((h,p));return f
        x=preview(Path("/fixture"),Path("/package"),worker=worker,read_fn=lambda p,n:r,
                  clock=lambda:dt.datetime.fromtimestamp(NOW,dt.timezone.utc))
        self.assertEqual(len(seen),1)
        self.assertEqual(x["status"],"SCOPED_REVIEW_READY")
        self.assertEqual(x["review"]["request_cap"],4)
        self.assertFalse(x["dispatch_allowed"])
    def test_moving_registry(self):
        f,r,_=fixture();f["registered_scopes"]=5
        with self.assertRaisesRegex(ValueError,"REGISTRY_CHANGED"):
            preview(Path("/fixture"),Path("/package"),worker=lambda h,p:f,read_fn=lambda p,n:r+b" ",
                    clock=lambda:dt.datetime.fromtimestamp(NOW,dt.timezone.utc))
if __name__=="__main__":unittest.main()
