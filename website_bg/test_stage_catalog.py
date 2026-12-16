import copy
import fcntl
import os
import json
import unittest
from datetime import timedelta
from unittest.mock import patch
from website_bg import test_cache as fixture
from website_bg.stage_catalog import stage,save,digest,STAGE

class CatalogStageTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.WebsiteCacheTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.now=self.f.now
        self.snapshot=self.f.run_refresh()
        self.registry=self.f.f.registry
        self.directory=self.f.f.directory

    def build(self,now=None,snapshot=None,registry=None,directory=None):
        return stage(snapshot if snapshot is not None else self.snapshot,
                     registry if registry is not None else self.registry,
                     directory if directory is not None else self.directory,
                     now=now or self.now)

    def test_two_city_bundle_and_exact_shard_hash(self):
        before=copy.deepcopy(self.snapshot)
        with patch("website_bg.stage_catalog.ROOT_ROWS",1):
            obj=self.build()
        self.assertEqual(obj["status"],"CANDIDATE_READY")
        self.assertEqual(obj["candidate_rows"],2)
        files=obj["files"];root=files["tour-previews.json"]
        shard=root["shards"][0]
        rows=root["previews"]+files[shard["path"]]["previews"]
        self.assertEqual({r["origin"] for r in rows},{"Иркутск","Красноярск"})
        self.assertEqual({r["id"] for r in rows},{p["preview_id"] for p in files["tour-visual-evidence.json"]["entries"]})
        self.assertEqual(shard["sha256"],digest(files[shard["path"]]["previews"]))
        self.assertEqual(obj["file_sha256"],{k:digest(v) for k,v in files.items()})
        self.assertEqual(root["refreshed_at_utc"],self.snapshot["generated_at_utc"])
        self.assertFalse(root["bookable"]);self.assertFalse(obj["publication_allowed"])
        self.assertEqual(self.snapshot,before)
        self.assertNotIn("browser_session_digest",json.dumps(obj))

    def test_no_expiry_extension(self):
        obj=self.build(now=self.now+timedelta(seconds=10))
        self.assertEqual(obj["files"]["tour-previews.json"]["refreshed_at_utc"],self.snapshot["generated_at_utc"])
        self.assertEqual(obj["valid_until_utc"],(self.now+timedelta(minutes=5)).isoformat())
        late=self.build(now=self.now+timedelta(minutes=16))
        self.assertEqual(late["candidate_rows"],0)
        self.assertEqual(late["files"],{})

    def test_registry_expiry_blocks_stage(self):
        registry=copy.deepcopy(self.registry)
        registry["observed_at_utc"]=(self.now-timedelta(days=2)).isoformat()
        self.assertEqual(self.build(registry=registry)["status"],"REGISTRY_NOT_CURRENT")

    def test_extra_field_and_wrong_hotel_rejected(self):
        bad=copy.deepcopy(self.snapshot)
        bad["feed"]["previews"][0]["private_field"]="SECRET"
        with self.assertRaisesRegex(ValueError,"ROW_FIELDS"):self.build(snapshot=bad)
        bad=copy.deepcopy(self.snapshot)
        bad["feed"]["previews"][0]["hotel"]="Wrong Hotel"
        with self.assertRaisesRegex(ValueError,"ROW_IDENTITY"):self.build(snapshot=bad)

    def test_atomic_stage_and_hold(self):
        root=self.f.root
        obj=self.build()
        save(root,obj)
        target=root/STAGE
        self.assertEqual(target.stat().st_mode&0o777,0o600)
        self.assertEqual(json.loads(target.read_bytes()),obj)
        old=target.read_bytes()
        with patch("website_bg.stage_catalog.os.replace",side_effect=OSError("test")):
            with self.assertRaises(OSError):save(root,obj)
        self.assertEqual(target.read_bytes(),old)
        self.assertFalse(list(root.glob(".stage-*")))
        late=self.build(now=self.now+timedelta(minutes=16))
        save(root,late)
        self.assertEqual(json.loads(target.read_bytes())["files"],{})

    def test_integrated_stage_success_then_invalid_input(self):
        from website_bg.stage_catalog import stage_snapshot
        root=self.f.root
        bundle=stage_snapshot(root,self.f.f.registry_path,self.f.directory,self.snapshot,clock=lambda:self.now)
        self.assertEqual(bundle["status"],"CANDIDATE_READY")
        self.assertEqual(json.loads((root/STAGE).read_bytes()),bundle)
        self.f.directory.unlink()
        bundle=stage_snapshot(root,self.f.f.registry_path,self.f.directory,self.snapshot,clock=lambda:self.now)
        self.assertEqual(bundle["status"],"HOLD_STAGE_INPUT")
        self.assertEqual(json.loads((root/STAGE).read_bytes())["files"],{})

    def test_superseded_snapshot_cannot_replace_newer_hold(self):
        from website_bg.stage_catalog import stage_snapshot
        root=self.f.root
        later=self.now+timedelta(minutes=16)
        newer=self.f.run_refresh(later)
        args=(root,self.f.f.registry_path,self.f.directory)
        result=stage_snapshot(*args,newer,clock=lambda:later)
        self.assertEqual(result["candidate_rows"],0)
        old=(root/STAGE).read_bytes()
        result=stage_snapshot(*args,self.snapshot,clock=lambda:self.now)
        self.assertEqual(result["status"],"HOLD_SNAPSHOT_SUPERSEDED")
        self.assertEqual(result["candidate_rows"],0)
        self.assertFalse(result["publication_allowed"])
        self.assertEqual((root/STAGE).read_bytes(),old)

    def test_staging_respects_refresh_lock(self):
        from website_bg.stage_catalog import stage_snapshot
        root=self.f.root
        target=root/STAGE
        fd=os.open(root/"refresh.lock",os.O_RDWR)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                stage_snapshot(root,self.f.f.registry_path,self.f.directory,self.snapshot,clock=lambda:self.now)
            self.assertFalse(target.exists())
        finally:os.close(fd)

    def test_missing_cache_clears_stage_under_lock(self):
        from website_bg.stage_catalog import stage_snapshot
        from website_bg.cache import FILENAME
        root=self.f.root
        save(root,self.build())
        (root/FILENAME).unlink()
        obj=stage_snapshot(root,self.f.f.registry_path,self.f.directory,self.snapshot,clock=lambda:self.now)
        self.assertEqual(obj["status"],"HOLD_CACHE_UNAVAILABLE")
        self.assertEqual(json.loads((root/STAGE).read_bytes())["files"],{})

if __name__=="__main__":unittest.main()
