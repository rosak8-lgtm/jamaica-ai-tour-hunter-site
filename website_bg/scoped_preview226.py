"""Generate one held website discovery review from a FRESH pinned Oracle replay.
Only stdout; no claims, service changes, supplier traffic, or publication.
"""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
from website_bg.oracle_frontier import run,read,private_dir,readonly_guard,SAFE
from website_bg.scoped_dispatch226 import review,digest

def preview(home,package,*,worker=run,read_fn=read,clock=lambda:datetime.now(timezone.utc)):
    frontier=worker(home,package)
    path=home/".local/state/jamaica-multi-city-preflight/registry.json"
    registry=read_fn(path,8_000_000)
    candidate=review(frontier,registry,math.ceil(clock().timestamp()))
    return dict(status="SCOPED_REVIEW_READY" if candidate["request_cap"] else "NO_NON_IRKUTSK_DISCOVERY",
                classification="PRIVATE_NON_EXECUTABLE_REVIEW",
                known_reservations=frontier["ledger_rows"],
                registered_scopes=frontier["registered_scopes"],
                price_tasks=len(frontier["price_tasks"]),
                discovery_tasks=len(frontier["discovery_tasks"]),
                review_sha256=digest(candidate),review=candidate,
                requires_independent_provider_admission=True, **SAFE)

def main():
    sys.dont_write_bytecode=True
    sys.addaudithook(readonly_guard)
    try:
        home=Path.home()
        private_dir(home/".local/state/jamaica-multi-city-preflight")
        result=preview(home,Path(__file__).resolve().parent.parent)
        # print only the exact, non-executable review; registry/raw responses stay private.
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
        return 0
    except Exception as exc:
        # Exception strings might contain private paths or data.
        reason=str(exc)
        if not reason.isascii() or not reason.replace("_","").isalnum() or len(reason)>80:
            reason=type(exc).__name__
        print(json.dumps(dict(status="SCOPED_REVIEW_HOLD",reason=reason,**SAFE)))
        return 2

if __name__=="__main__":raise SystemExit(main())
