"""Regression for the data-only FLTX worker's import boundary."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RegistryImportBoundary(unittest.TestCase):
    def test_reference_import_without_publisher(self):
        code = r'''
import sys
import importlib.abc
from datetime import datetime, timedelta, timezone
sys.path.insert(0, sys.argv[1])
class BlockPublisher(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "scripts.bg_scoped_publisher_bridge":
            raise ImportError("publisher not present in controller")
sys.meta_path.insert(0, BlockPublisher())
from scripts import bg_registry_health as health
from website_bg import fltx_reference as ref
now = datetime(2026, 12, 15, tzinfo=timezone.utc)
matrix = {"flt": [[100410000051, {"n": "Таиланд"}]],
          "flt2": [[100510397223, {"n": "Иркутск", "t": [2]}]]}
old = ref.build_registry(matrix, now - timedelta(days=11))
guard = {"schema": "jamaica.site-bot.v1",
         "last_completed_at_utc": (now - timedelta(minutes=10)).isoformat()}
assert health.registry_health(old, now)["status"] == "EXPIRED"
spec = ref.request_spec(old, guard, now=now)
assert spec["status"] == "NEEDS_COMMON_ADMISSION"
assert spec["dispatch_allowed"] is False
guard["provider_hold_until_utc"] = (now + timedelta(minutes=10)).isoformat()
assert ref.request_spec(old, guard, now=now)["status"] == "SITE_GUARD_HOLD"
assert "scripts.bg_scoped_publisher_bridge" not in sys.modules
try:
    health.main()
except ImportError:
    pass
else:
    raise AssertionError("CLI must still require its genuine file reader")
'''
        result = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(ROOT)],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
