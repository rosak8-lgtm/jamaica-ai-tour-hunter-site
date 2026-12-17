from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from website_bg import oracle_frontier as b
from website_bg.scoped_preview227 import result

NOW=1797500000
class LockTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        p=self.root/"lock";p.touch(mode=0o600)
    def test_writer_directory_busy(self):
        fd=os.open(self.root,os.O_RDONLY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaisesRegex(b.ReplayHold,"REPLAY_WRITER_ACTIVE"):
                with b.controller_read_lock(self.root):self.fail("unsafe read")
        finally:os.close(fd)
    def test_legacy_file_lock_busy(self):
        fd=os.open(self.root/"lock",os.O_RDONLY)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaisesRegex(b.ReplayHold,"REPLAY_WRITER_ACTIVE"):
                with b.controller_read_lock(self.root):self.fail("unsafe read")
            # Failed acquiring the inner lock must release outer.
            outer=os.open(self.root,os.O_RDONLY)
            try:fcntl.flock(outer,fcntl.LOCK_EX|fcntl.LOCK_NB)
            finally:os.close(outer)
        finally:os.close(fd)
    def test_readers_share_both(self):
        before=(self.root/"lock").stat()
        with b.controller_read_lock(self.root):
            with b.controller_read_lock(self.root):pass
        after=(self.root/"lock").stat()
        self.assertEqual((before.st_ino,before.st_size,before.st_mtime_ns),
                         (after.st_ino,after.st_size,after.st_mtime_ns))
    def test_reader_releases_on_error(self):
        with self.assertRaisesRegex(ValueError,"fixture"):
            with b.controller_read_lock(self.root):raise ValueError("fixture")
        for path in (self.root,self.root/"lock"):
            fd=os.open(path,os.O_RDONLY)
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            finally:os.close(fd)
    def test_symlink_denied(self):
        (self.root/"lock").unlink()
        (self.root/"lock").symlink_to(self.root/"other")
        (self.root/"other").touch()
        with self.assertRaises(OSError):
            with b.controller_read_lock(self.root):self.fail()
    def test_no_lock_creation(self):
        (self.root/"lock").unlink()
        with self.assertRaises(FileNotFoundError):
            with b.controller_read_lock(self.root):self.fail()
        self.assertFalse((self.root/"lock").exists())
    def test_actual_audit_hook(self):
        code = """
import os,sys,fcntl,socket
from pathlib import Path
from website_bg.oracle_frontier import readonly_guard,controller_read_lock
p=Path(sys.argv[1])
sys.addaudithook(readonly_guard)
with controller_read_lock(p):
    fd=os.open(p/'lock',os.O_RDONLY)
    try:
        for op in (fcntl.LOCK_SH|fcntl.LOCK_NB,fcntl.LOCK_EX|fcntl.LOCK_NB):
            try:fcntl.flock(fd,op)
            except ValueError:pass
            else:raise AssertionError('arbitrary flock allowed')
    finally:os.close(fd)
    try:socket.socket()
    except (RuntimeError,ValueError):pass
    else:raise AssertionError('network allowed')
    try:open(p/'new','wb')
    except ValueError:pass
    else:raise AssertionError('write allowed')
"""
        p=subprocess.run([sys.executable,"-B","-c",code,str(self.root)],capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertFalse((self.root/"new").exists())

    def test_wait_only_for_busy_lock(self):
        time=[0];calls=[]
        @contextmanager
        def lock(root):
            calls.append(time[0])
            if len(calls)<3:raise b.ReplayHold("REPLAY_WRITER_ACTIVE")
            yield
        with b.controller_read_lock_wait(self.root,20,monotonic=lambda:time[0],
             sleep=lambda n:time.__setitem__(0,time[0]+n),lock=lock):pass
        self.assertEqual(calls,[0,5,10])
    def test_no_retry_body_error(self):
        calls=[]
        @contextmanager
        def lock(root):
            calls.append(1);yield
        with self.assertRaisesRegex(b.ReplayHold,"COUNTRY_PRICE_BATCH_INCOMPLETE"):
            with b.controller_read_lock_wait(self.root,20,lock=lock):
                raise b.ReplayHold("COUNTRY_PRICE_BATCH_INCOMPLETE")
        self.assertEqual(calls,[1])
    def test_wait_limit(self):
        time=[0]
        @contextmanager
        def lock(root):
            raise b.ReplayHold("REPLAY_WRITER_ACTIVE")
            yield
        with self.assertRaisesRegex(b.ReplayHold,"REPLAY_WRITER_ACTIVE"):
            with b.controller_read_lock_wait(self.root,12,monotonic=lambda:time[0],
                 sleep=lambda n:time.__setitem__(0,time[0]+n),lock=lock):pass
        self.assertEqual(time[0],12)

class TerminalTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.target=Path(t.name);self.d=self.target/"continuation-0069";self.d.mkdir(mode=0o700)
        self.prefix=[(1,NOW-1000,"V148","auth","AUTH_COOKIE_302")]
        self.plan=[("auth","AUTH_COOKIE_302"),("price","OK"),("price","OK"),("price","OK")]
        self.review=dict(schema="jamaica.bg.shared-runtime.country-price.v4-wide-one-batch",
                         batch=69, routes=[{},{},{}],local_new_request_cap=4,
                         previous_rows_sha256=b.sha(b.canon(self.prefix)))
        self.write(self.d/"review.json",b.canon(self.review))
        self.policy=types.SimpleNamespace(fingerprint="fixture-pin",valid_from=NOW-500,valid_until=NOW+700)
    def write(self,p,raw):
        p.write_bytes(raw);p.chmod(0o600)
    def observe(self,count,receipts,*,pin="fixture-pin",latch=None,active=None,failed=False):
        rows=self.prefix+[(i+2,NOW-480+121*i,"V148",op,("HTTP_429" if failed and i==count-1 else out))
                          for i,(op,out) in enumerate(self.plan[:count])]
        for i in range(receipts):self.write(self.d/f"price-{i+1:02}.json",b"fixture private result")
        return b.terminal_price_diagnostic(self.target,(pin,rows[-1][1],active,latch),rows,
                    now=NOW,policy_fn=lambda dec,raw:self.policy)
    def test_partial(self):
        x=self.observe(2,1)
        self.assertEqual(x["state"],"TERMINAL_PARTIAL_SUCCESS_PREFIX")
        self.assertEqual(x["actual_operations"],2)
        self.assertFalse(x["dispatch_allowed"])
        self.assertFalse(x["publication_allowed"])
        self.assertNotIn("fixture private result",json.dumps(x))
    def test_review_no_rotation(self):
        self.assertEqual(self.observe(0,0,pin="previous")["state"],"REVIEW_CREATED_POLICY_NOT_ROTATED")
    def test_review_rotated(self):
        self.assertEqual(self.observe(0,0)["state"],"REVIEW_ROTATED_NO_REQUEST")
    def test_gate_latched(self):
        self.assertEqual(self.observe(2,0,latch="HTTP_429",failed=True)["state"],"TERMINAL_GATE_ACTIVE_OR_LATCHED")
    def test_missing_receipt(self):
        self.assertEqual(self.observe(2,0)["state"],"RECEIPT_COUNT_MISMATCH")
    def test_complete_never_executable(self):
        x=self.observe(4,3)
        self.assertEqual(x["state"],"TERMINAL_BATCH_COMPLETE_NEEDS_FULL_REPLAY")
        self.assertFalse(x["executable"])
    def test_failed_outcome(self):
        self.assertEqual(self.observe(2,0,failed=True)["state"],"TERMINAL_OPERATION_OR_RECEIPT_MISMATCH")
    def test_unmatched_prefix(self):
        self.review["previous_rows_sha256"]="0"*64
        self.write(self.d/"review.json",b.canon(self.review))
        self.assertEqual(self.observe(2,1)["state"],"NON_PRICE_OR_UNLINKED_TERMINAL_REVIEW")
    def test_preview_hold_contains_only_diagnostic(self):
        def worker(h,p):raise b.ReplayHold("COUNTRY_PRICE_BATCH_INCOMPLETE",{"state":"TERMINAL_PARTIAL_SUCCESS_PREFIX"})
        out,rc=result(Path("/notread"),Path("/notread"),worker=worker)
        self.assertEqual(rc,2);self.assertFalse(out["dispatch_allowed"])
        self.assertEqual(out["diagnostic"]["state"],"TERMINAL_PARTIAL_SUCCESS_PREFIX")
if __name__=="__main__":unittest.main()
