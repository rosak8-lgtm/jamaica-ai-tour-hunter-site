import unittest
from datetime import datetime,timedelta,timezone
from scripts.bg_registry_health import report

class Tests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,12,9,tzinfo=timezone.utc)
        self.reg={"schema":"jamaica.origin-registry.v1","classification":"SEARCH_SCOPE_ONLY_NOT_OFFERS",
                  "source":"BG_FLTX","observed_at_utc":(self.now-timedelta(hours=25)).isoformat(),
                  "cities":{"100510397223":"Иркутск"},"countries":{"100410000047":"Египет"},
                  "pairs":[{"origin_id":"100510397223","origin":"Иркутск",
                            "country_id":"100410000047","country":"Египет","transport_indicator":2}]}
        self.state={"schema":"jamaica.site-bot.v1","last_completed_at_utc":(self.now-timedelta(minutes=3)).isoformat()}
    def run_report(self):
        return report(self.reg,self.state,self.now)
    def test_expired_registry_never_authorizes_refresh(self):
        r=self.run_report()
        self.assertEqual(r["registry"]["status"],"EXPIRED")
        self.assertEqual(r["registry"]["irkutsk_pairs"],1)
        self.assertEqual(r["guard"]["status"],"TIME_GATES_CLEAR_ONLY")
        self.assertFalse(r["execution_allowed"])
        self.assertEqual(r["provider_requests"],0)
        self.assertEqual(r["next_step"],"REVIEW_AUTHORIZED_REFRESH_TOOL_CONTRACT")
    def test_rate_quarantine_boundary(self):
        self.state.update(provider_hold_until_utc=(self.now-timedelta(hours=23)).isoformat(),
            provider_last_hold={"http_status":429,"observed_at_utc":(self.now-timedelta(hours=24)).isoformat()})
        self.assertEqual(self.run_report()["guard"]["status"],"RATE_QUARANTINE")
        self.state["provider_hold_until_utc"]=(self.now-timedelta(hours=24)).isoformat()
        self.assertEqual(self.run_report()["guard"]["status"],"TIME_GATES_CLEAR_ONLY")
    def test_auth_hold_never_auto_clears(self):
        self.state.update(provider_hold_until_utc=(self.now-timedelta(days=3)).isoformat(),
            provider_last_hold={"http_status":403,"observed_at_utc":(self.now-timedelta(days=4)).isoformat()})
        self.assertEqual(self.run_report()["guard"]["status"],"AUTH_REVIEW")
    def test_active_hold_and_cooldown(self):
        self.state["provider_hold_until_utc"]=(self.now+timedelta(minutes=2)).isoformat()
        self.assertEqual(self.run_report()["guard"]["status"],"PROVIDER_HOLD")
        del self.state["provider_hold_until_utc"]
        self.state["last_completed_at_utc"]=(self.now-timedelta(seconds=30)).isoformat()
        self.assertEqual(self.run_report()["guard"]["wait_seconds"],90)
    def test_unfinished_network_start_and_bad_clock(self):
        self.state["v108_network_started_utc"]=(self.now-timedelta(seconds=60)).isoformat()
        self.assertEqual(self.run_report()["guard"]["wait_seconds"],540)
        self.state["v108_network_started_utc"]="invalid"
        self.assertEqual(self.run_report()["guard"]["status"],"INVALID_OR_MISSING")
    def test_invalid_registry_duplicate_or_scope(self):
        self.reg["pairs"]*=2
        self.assertEqual(self.run_report()["registry"]["status"],"INVALID_OR_MISSING")
        self.reg["pairs"].pop()
        self.reg["pairs"][0]["country"]="Россия"
        self.assertEqual(self.run_report()["registry"]["status"],"INVALID_OR_MISSING")
    def test_current_registry_not_due(self):
        self.reg["observed_at_utc"]=(self.now-timedelta(hours=1)).isoformat()
        r=self.run_report()
        self.assertEqual(r["registry"]["status"],"CURRENT")
        self.assertEqual(r["next_step"],"NO_DIRECTORY_REFRESH_DUE")
    def test_missing_state_blocks_next_step(self):
        self.state={}
        self.assertEqual(self.run_report()["next_step"],"HOLD_OR_REVIEW_GUARDS")

if __name__=="__main__":unittest.main()
