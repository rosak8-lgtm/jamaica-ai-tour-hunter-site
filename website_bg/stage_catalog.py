"""Prepare a private Pages-compatible BG catalog bundle from the website cache.
No network, Git commands, service controls, publication, or booking.
A future publisher must recheck inputs, expiry and authorization at commit.
"""
import argparse
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from scripts.bg_registry_health import registry_health
from scripts.bg_origin_scope import Scope
from scripts.bg_scoped_evidence import instant
from scripts.bg_scoped_publisher_bridge import private_directory, private_json
from scripts.catalog_property_identity import build_hotel_index
from scripts.public_tour_eligibility import PUBLICATION_RULE, select_public_source_rows
from website_bg.cache import current, LIMIT, FILENAME, snapshot_lock
from website_bg.minute_local import offline_guard

FIELDS=frozenset("id hotel_id hotel country origin resort room depart_date nights status price_reference_rub price_reference_party quote_verified availability_verified flight_verified bookable price_source price_observed_at_utc".split())
ROOT_ROWS=8000
SHARD_ROWS=4000
SCHEMA="jamaica.website-bg-stage.v1"
STAGE="catalog-stage.json"

def encode(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()

def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()

def ordered(rows):
    groups=defaultdict(deque)
    for row in sorted(rows,key=lambda x:(x["depart_date"],x["price_reference_rub"],x["id"])):
        groups[(row["origin"],row["country"])].append(row)
    q=deque(groups[k] for k in sorted(groups))
    result=[]
    while q:
        group=q.popleft()
        result.append(group.popleft())
        if group:q.append(group)
    return result

def hold(now,reason):
    return {"schema":SCHEMA,"status":reason,"staged_at_utc":now.isoformat(),
            "valid_until_utc":now.isoformat(),"files":{},"file_sha256":{},
            "candidate_rows":0,"provider_requests":0,"publication_allowed":False,
            "booking_allowed":False}

def stage(snapshot,registry,directory,*,now):
    if not isinstance(now,datetime) or now.tzinfo is None:raise ValueError("CLOCK")
    now=now.astimezone(timezone.utc)
    health=registry_health(registry,now)
    if health["status"]!="CURRENT":return hold(now,"REGISTRY_NOT_CURRENT")
    stamp=instant(directory.get("updated_at_utc"))
    if directory.get("schema")!="jamaica.destination-directory.v1" or stamp is None or not -timedelta(seconds=30)<=now-stamp<=timedelta(days=7):
        return hold(now,"DIRECTORY_NOT_CURRENT")
    cache=current(snapshot,now)
    if cache["status"]!="READY":return hold(now,cache["status"])
    generated=instant(cache["generated_at_utc"])
    if generated is None or now-generated>timedelta(minutes=5):return hold(now,"CACHE_REFRESH_REQUIRED")
    hotels=build_hotel_index(directory)
    pairs={}
    for p in registry["pairs"]:
        key=(p["origin"],p["country"])
        if key in pairs:raise ValueError("AMBIGUOUS_SCOPE_NAME")
        pairs[key]=Scope(p["origin_id"],p["origin"],p["country_id"],p["country"])
    rows=cache["feed"]["previews"]
    for row in rows:
        if set(row)!=FIELDS:raise ValueError("ROW_FIELDS")
        scope=pairs.get((row["origin"],row["country"]))
        if not scope or hotels.get(row["hotel_id"])!=(row["hotel"],row["country"]):raise ValueError("ROW_IDENTITY")
        if type(row["nights"]) is not int or not 3<=row["nights"]<=180:raise ValueError("ROW_NIGHTS")
        if scope.preview_id(row["hotel_id"],row["depart_date"],row["nights"],row["room"])!=row["id"]:raise ValueError("ROW_ID")
        for key,cap in (("room",300),("resort",110),("hotel",110),("country",100),("origin",100)):
            val=row[key]
            if not isinstance(val,str) or len(val)>cap or any(ord(c)<32 or c in "<>{}" for c in val):raise ValueError("ROW_TEXT")
    proof=cache["proof"]
    eligible=select_public_source_rows(cache["feed"],proof,now=now)
    if len(eligible["previews"])!=len(rows):raise ValueError("ELIGIBILITY")
    until=min(instant(cache["source_valid_until_utc"]),instant(health["expires_at_utc"]),
              stamp+timedelta(days=7),generated+timedelta(minutes=5),
              *(instant(p["observed_at_utc"])+timedelta(seconds=870) for p in proof["entries"]))
    if until<=now:return hold(now,"EVIDENCE_RESERVE_EXHAUSTED")
    rows=ordered(rows)
    counts=Counter(row["country"] for row in rows)
    common={"refreshed_at_utc":generated.isoformat(),"bookable":False,"quote_verified":False,"availability_verified":False}
    root={**common,"schema":"jamaica.tour-previews.v1","classification":"PRELIMINARY_DETAILS_NOT_OFFERS",
          "publication_rule":PUBLICATION_RULE,"previews":rows[:ROOT_ROWS],
          "countries_status":[{"country":c,"previews":n} for c,n in sorted(counts.items())],
          "indicative_two_adult_rub_count":len(rows),"total_published_previews":len(rows),"shards":[]}
    files={"tour-previews.json":root,"tour-visual-evidence.json":proof}
    for i,offset in enumerate(range(ROOT_ROWS,len(rows),SHARD_ROWS),1):
        chunk=rows[offset:offset+SHARD_ROWS]
        path=f"tour-previews-shards/part-{i:03d}.json"
        root["shards"].append({"path":path,"count":len(chunk),"sha256":digest(chunk)})
        files[path]={**common,"schema":"jamaica.tour-preview-shard.v1","previews":chunk}
    if sum(len(encode(v)) for v in files.values())>LIMIT:raise ValueError("BUNDLE_SIZE")
    return {"schema":SCHEMA,"status":"CANDIDATE_READY","staged_at_utc":now.isoformat(),
            "valid_until_utc":until.isoformat(),"snapshot_sha256":digest(snapshot),
            "files":files,"file_sha256":{k:digest(v) for k,v in files.items()},
            "candidate_rows":len(rows),"provider_requests":0,"publication_allowed":False,"booking_allowed":False}

def save(root,bundle):
    private_directory(root)
    if root.resolve()!=root.absolute() or root.name!="jamaica-website-engine":raise ValueError("STAGE_PATH")
    raw=encode(bundle)
    if len(raw)>LIMIT+1_000_000:raise ValueError("STAGE_LIMIT")
    fd,tmp=tempfile.mkstemp(prefix=".stage-",dir=root)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,root/STAGE)
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def stage_snapshot(root,registry,directory,snapshot,*,clock=lambda:datetime.now(timezone.utc)):
    """Stage only the currently committed cache; never overwrite from a superseded tick."""
    with snapshot_lock(root):
        now=clock()
        try:
            latest=private_json(root/FILENAME,LIMIT)[0]
        except (OSError,ValueError,TypeError,RecursionError):
            bundle=hold(now,"HOLD_CACHE_UNAVAILABLE")
            save(root,bundle)
            return bundle
        if latest!=snapshot:
            # A concurrent refresh won. Leave its stage untouched; a stale
            # caller must not replace either newer candidates or newer holds.
            return hold(now,"HOLD_SNAPSHOT_SUPERSEDED")
        try:
            private_directory(registry.parent)
            with directory.open("rb") as stream:raw=stream.read(24_000_001)
            if len(raw)>24_000_000:raise ValueError("DIRECTORY_SIZE")
            bundle=stage(latest,private_json(registry,4_000_000)[0],json.loads(raw),now=now)
            if bundle["status"]=="CANDIDATE_READY" and clock()>=instant(bundle["valid_until_utc"]):
                bundle=hold(clock(),"EVIDENCE_RESERVE_EXHAUSTED")
        except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
            bundle=hold(now,"HOLD_STAGE_INPUT")
        save(root,bundle)
        return bundle

def main():
    import sys
    sys.addaudithook(offline_guard)
    p=argparse.ArgumentParser()
    p.add_argument("--stage-private",action="store_true")
    a=p.parse_args()
    home=Path.home();root=home/".local/state/jamaica-website-engine"
    registry=home/".local/state/jamaica-multi-city-preflight/registry.json"
    directory=home/".local/share/jamaica-oracle-catalog/site/destination-directory.json"
    now=datetime.now(timezone.utc)
    try:
        private_directory(root);private_directory(registry.parent)
        if a.stage_private:
            # Missing cache is handled under the same lock by stage_snapshot.
            try:snapshot=private_json(root/FILENAME,LIMIT)[0]
            except (OSError,ValueError,TypeError,RecursionError):snapshot=None
            obj=stage_snapshot(root,registry,directory,snapshot)
        else:
            try:
                with directory.open("rb") as f:raw=f.read(24_000_001)
                if len(raw)>24_000_000:raise ValueError("DIRECTORY_SIZE")
                obj=stage(private_json(root/FILENAME,LIMIT)[0],private_json(registry,4_000_000)[0],
                          json.loads(raw),now=now)
            except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
                obj=hold(now,"HOLD_STAGE_INPUT")
        print(json.dumps({k:v for k,v in obj.items() if k not in ("files","file_sha256")},ensure_ascii=False))
        return 0
    except (OSError,ValueError,TypeError,RuntimeError):
        print(json.dumps({"status":"HOLD_STAGE_WRITE","provider_requests":0,"publication_allowed":False}))
        return 2
if __name__=="__main__":raise SystemExit(main())
