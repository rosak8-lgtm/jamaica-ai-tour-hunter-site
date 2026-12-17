"""One-shot read-side review; bounded wait for existing writer, no provider calls."""
from functools import partial
import json
from pathlib import Path
import re
import sys
from website_bg.oracle_frontier import run, private_dir, readonly_guard, SAFE, ReplayHold
from website_bg.scoped_preview226 import preview

WAIT_SECONDS = 480

def result(home,package,*,worker=None):
    try:
        return preview(home,package,worker=worker or partial(run,wait_seconds=WAIT_SECONDS)),0
    except Exception as exc:
        reason=str(exc)
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,80}",reason):
            reason=type(exc).__name__
        return dict(status="SCOPED_REVIEW_HOLD",reason=reason,
                    diagnostic=exc.diagnostic if isinstance(exc,ReplayHold) else None,
                    **SAFE),2

def main():
    sys.dont_write_bytecode=True
    sys.addaudithook(readonly_guard)
    home=Path.home()
    try:
        private_dir(home/".local/state/jamaica-multi-city-preflight")
        out,rc=result(home,Path(__file__).resolve().parent.parent)
    except Exception:
        out,rc=dict(status="SCOPED_REVIEW_HOLD",reason="REGISTRY_STATE_UNAVAILABLE",**SAFE),2
    print(json.dumps(out,ensure_ascii=False,allow_nan=False))
    return rc

if __name__=="__main__":raise SystemExit(main())
