"""Independent private website snapshot. No supplier I/O or service control.

One atomic envelope binds rows and proofs. Expiry is never renewed on read.
Only the website-owned directory may be written by the CLI.
"""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
import stat
import tempfile
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from scripts.bg_scoped_evidence import instant
from scripts.bg_scoped_publisher_bridge import private_directory, private_json
from scripts.bot_visual_sidecar import empty_public, validate_public_feed
from website_bg.project_exports import project

LIMIT=32_000_000
FILENAME="snapshot.json"
SCHEMA="jamaica.website-bg-cache.v1"

def empty(now,reason):
    return {"schema":SCHEMA,"status":reason,"generated_at_utc":now.isoformat(),
            "source_valid_until_utc":now.isoformat(),"feed":{"schema":"jamaica.tour-previews.v1",
            "bookable":False,"quote_verified":False,"availability_verified":False,"previews":[]},
            "proof":empty_public(),"publication_allowed":False,"booking_allowed":False}

def current(obj,now):
    """Filter expired evidence without changing its original timestamps."""
    if not isinstance(now,datetime) or now.tzinfo is None:raise ValueError("CLOCK")
    if not isinstance(obj,dict) or obj.get("schema")!=SCHEMA or obj.get("publication_allowed") is not False or obj.get("booking_allowed") is not False:
        raise ValueError("CACHE_SCHEMA")
    start=instant(obj.get("generated_at_utc"));end=instant(obj.get("source_valid_until_utc"))
    if start is None or end is None or start>now+timedelta(seconds=30):raise ValueError("CACHE_CLOCK")
    if obj.get("status")!="READY":
        reason=obj.get("status")
        return empty(now,reason if reason in ("NO_FRESH_EVIDENCE","REGISTRY_NOT_CURRENT","DIRECTORY_NOT_CURRENT","HOLD_INPUT","HOLD_CACHE_LIMIT","HOLD_OR_SOURCE_EXPIRED") else "HOLD_CACHE_STATUS")
    if now>=end:return empty(now,"HOLD_OR_SOURCE_EXPIRED")
    if end>start+timedelta(days=1,seconds=60):raise ValueError("CACHE_SOURCE_CLOCK")
    feed,proof=obj["feed"],obj["proof"]
    if feed.get("schema")!="jamaica.tour-previews.v1" or any(feed.get(k) is not False for k in ("bookable","quote_verified","availability_verified")):raise ValueError("CACHE_FEED")
    rows,entries=feed["previews"],proof["entries"]
    if not isinstance(rows,list) or not isinstance(entries,list) or len(rows)!=len(entries) or len(rows)>10000:raise ValueError("CACHE_PAIRS")
    by_id={p["preview_id"]:p for p in entries}
    if len(by_id)!=len(entries) or len({r["id"] for r in rows})!=len(rows):raise ValueError("CACHE_DUPLICATE")
    kept=[];checks=[]
    for row in rows:
        p=by_id.get(row["id"])
        if p is None or row["price_observed_at_utc"]!=p["observed_at_utc"] or any(row.get(k) is not False for k in ("bookable","quote_verified","availability_verified","flight_verified")):raise ValueError("CACHE_PAIR")
        if row.get("status")!="REFERENCE_PRICE_LIST_ONLY" or row.get("price_reference_party")!="TWO_ADULTS" or row.get("price_source")!="BG_EXACT_SELECTED_GREEN_BROWSER" or type(row.get("price_reference_rub")) is not int or not 1000<=row["price_reference_rub"]<=10_000_000:raise ValueError("CACHE_PRICE")
        day=date.fromisoformat(row["depart_date"])
        seen=instant(p["observed_at_utc"])
        if seen is None or seen>now+timedelta(seconds=30):raise ValueError("CACHE_PROOF_CLOCK")
        if now-seen<=timedelta(seconds=870) and day>=now.astimezone(timezone.utc).date():
            kept.append(row);checks.append(p)
    result={**obj,"feed":{**feed,"previews":kept},"proof":{**proof,"entries":checks}}
    if not validate_public_feed(result["proof"],now=now):raise ValueError("CACHE_PROOF")
    if not kept:result["status"]="NO_FRESH_EVIDENCE"
    return result

@contextmanager
def snapshot_lock(root):
    """Serialize website cache replacement and staging against one inode."""
    root=Path(root)
    private_directory(root)
    if root.resolve()!=root.absolute() or root.name!="jamaica-website-engine":raise ValueError("WEBSITE_CACHE_PATH")
    fd=os.open(root/"refresh.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077 or st.st_nlink!=1:raise ValueError("CACHE_LOCK")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:os.close(fd)

def refresh(root,export_dir,registry_path,directory_path,*,clock=lambda:datetime.now(timezone.utc)):
    root=Path(root)
    with snapshot_lock(root):
        now=clock()
        try:
            with Path(directory_path).open("rb") as stream:raw=stream.read(24_000_001)
            if len(raw)>24_000_000:raise ValueError("DIRECTORY_SIZE")
            p=project(export_dir,json.loads(raw),registry_path,now=now)
            obj={"schema":SCHEMA,"status":"READY","generated_at_utc":p["generated_at_utc"],
                 "source_valid_until_utc":p["source_valid_until_utc"],"feed":p["feed"],"proof":p["proof"],
                 "publication_allowed":False,"booking_allowed":False}
            obj=current(obj,clock())
        except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError,RecursionError) as exc:
            reason=str(exc) if type(exc) is ValueError and str(exc) in {"REGISTRY_NOT_CURRENT","DIRECTORY_NOT_CURRENT"} else "HOLD_INPUT"
            obj=empty(clock(),reason)
        data=json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode("utf-8")
        if len(data)>LIMIT:
            obj=empty(clock(),"HOLD_CACHE_LIMIT")
            data=json.dumps(obj,separators=(",",":")).encode("utf-8")
        tmp_fd,tmp=tempfile.mkstemp(prefix=".snapshot-",dir=root)
        try:
            with os.fdopen(tmp_fd,"wb") as out:
                out.write(data);out.flush();os.fsync(out.fileno())
            os.replace(tmp,root/FILENAME)
            dfd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(dfd)
            finally:os.close(dfd)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
        return obj

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--export-dir",type=Path)
    p.add_argument("--registry",type=Path)
    p.add_argument("--directory",type=Path)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--refresh-private-cache",action="store_true")
    mode.add_argument("--read-private-cache",action="store_true")
    a=p.parse_args()
    root=Path.home()/".local/state/jamaica-website-engine"
    try:
        if root.parent.resolve()!=root.parent.absolute():raise ValueError("CACHE_PARENT")
        if a.refresh_private_cache:
            if not all((a.export_dir,a.registry,a.directory)):raise ValueError("INPUT_PATHS_REQUIRED")
            root.mkdir(mode=0o700,exist_ok=True)
            obj=refresh(root,a.export_dir,a.registry,a.directory)
        else:
            private_directory(root)
            obj=current(private_json(root/FILENAME,LIMIT)[0],datetime.now(timezone.utc))
        result={"status":obj["status"],"rows":len(obj["feed"]["previews"]),
                "provider_requests":0,"publication_allowed":False,"booking_allowed":False}
        print(json.dumps(result))
        return 0 if obj["status"]=="READY" else 2
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        print(json.dumps({"status":"HOLD_CACHE","provider_requests":0,"publication_allowed":False}))
        return 2

if __name__=="__main__":raise SystemExit(main())
