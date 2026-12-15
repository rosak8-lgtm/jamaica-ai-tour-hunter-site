"""Minute-local website refresh: no external networking and no bot writes.

Only consumes the existing owner-approved export contract. The original
provider process is not started, stopped, imported or modified.
"""
import json
import sys
from pathlib import Path

def offline_guard(event,args):
    if event.startswith("socket.") or event in ("subprocess.Popen","os.system","os.exec","os.posix_spawn","os.fork","os.forkpty"):
        raise RuntimeError("WEBSITE_LOCAL_ONLY")

def tick(home,refresh_fn=None,stage_fn=None):
    from website_bg.cache import refresh
    from website_bg.stage_catalog import stage_snapshot
    from scripts.bg_scoped_publisher_bridge import private_directory
    root=home/".local/state/jamaica-website-engine"
    if root.parent.resolve()!=root.parent.absolute():raise ValueError("CACHE_PARENT")
    root.mkdir(mode=0o700,exist_ok=True)
    private_directory(root)
    source=home/".local/share/jamaica-oracle-catalog"
    registry=home/".local/state/jamaica-multi-city-preflight/registry.json"
    directory=source/"site/destination-directory.json"
    obj=(refresh_fn or refresh)(root,source,registry,directory)
    staged=(stage_fn or stage_snapshot)(root,registry,directory,obj)
    return {"status":obj["status"],"candidate_rows":len(obj["feed"]["previews"]),
            "stage_status":staged["status"],"staged_rows":staged["candidate_rows"],
            "provider_requests":0,"bot_service_control":False,
            "publication_allowed":False,"booking_allowed":False}

def main():
    # Defence in depth for Python code, not a general-purpose OS sandbox.
    sys.addaudithook(offline_guard)
    try:
        out=tick(Path.home())
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,AttributeError,RecursionError):
        print(json.dumps({"status":"HOLD_LOCAL_IMPORT","provider_requests":0,
                          "publication_allowed":False}))
        return 2
    print(json.dumps(out))
    return 0

if __name__=="__main__":raise SystemExit(main())
