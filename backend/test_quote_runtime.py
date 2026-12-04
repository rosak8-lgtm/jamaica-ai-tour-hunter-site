import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from backend.quote_runtime import preflight,create_application,SCHEMA

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.catalog=self.root/"catalog";self.catalog.mkdir(mode=0o700)
        self.private=self.root/"private";self.private.mkdir(mode=0o700)
        self.adapter=self.private/"adapter.py"
        self.config=self.private/"runtime.json"
        self.data={"schema":SCHEMA,"enabled":False,"catalog_root":str(self.catalog),
                   "db_path":str(self.private/"quotes.sqlite"),"adapter_sha256":""}
        self.write_adapter('raise RuntimeError("must not execute during preflight")\n')
    def write_adapter(self,source):
        self.adapter.write_text(source);self.adapter.chmod(0o600)
        self.data["adapter_sha256"]=hashlib.sha256(self.adapter.read_bytes()).hexdigest()
        self.write_config()
    def write_config(self):
        self.config.write_text(json.dumps(self.data));self.config.chmod(0o600)
    def test_preflight_never_executes(self):
        result=preflight(self.config)
        self.assertFalse(result["adapter_executed"])
        self.assertFalse(result["supplier_verified"])
        self.assertFalse((self.private/"quotes.sqlite").exists())
    def test_disabled(self):
        with self.assertRaisesRegex(ValueError,"QUOTE_RUNTIME_DISABLED"):
            create_application(self.config)
    def test_pin(self):
        self.adapter.write_text("pass\n")
        with self.assertRaisesRegex(ValueError,"ADAPTER_PIN_MISMATCH"):
            preflight(self.config)
    def test_public_db(self):
        self.data["db_path"]=str(self.catalog/"quotes.sqlite");self.write_config()
        with self.assertRaises(ValueError):
            preflight(self.config)
    def test_permission(self):
        self.adapter.chmod(0o644)
        with self.assertRaises(ValueError):
            preflight(self.config)
    def test_symlink(self):
        self.adapter.unlink();self.adapter.symlink_to(self.config)
        with self.assertRaises(OSError):
            preflight(self.config)
    def test_missing_factory(self):
        self.data["enabled"]=True
        self.write_adapter("pass\n")
        with self.assertRaisesRegex(ValueError,"ADAPTER_FACTORY_REQUIRED"):
            create_application(self.config)
    def test_valid_factory_offline(self):
        self.data["enabled"]=True
        self.write_adapter("class Supplier:\n def check_preview(self,*args): raise RuntimeError('offline test')\ndef build_adapters():\n return {'supplier':Supplier(),'authenticate':lambda t:None,'permit':lambda *args:None}\n")
        app=create_application(self.config)
        self.assertTrue(callable(app))
        self.assertTrue((self.private/"quotes.sqlite").is_file())
