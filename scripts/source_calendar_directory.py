"""V144: minimal public calendar metadata, NEVER tour availability or price proof.
Only opt in after operator permission for public display of schedule metadata.
No network, no provider URLs, IDs, price amounts, receipts or personal data.
"""
import json, os, re, stat
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

FILENAME="source-calendar-directory.json"
SCHEMA="jamaica.source-calendar-directory.v1"
CLASSIFICATION="SOURCE_CALENDAR_ONLY_NOT_OFFERS"
ORIGIN_ID="100510397223"
ORIGIN="Иркутск"
TTL=7200
MAX_BYTES=1_000_000

def private_read(path,limit=12_000_000):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077
                or st.st_size>limit or st.st_nlink!=1):
            raise ValueError("PRIVATE_FILE_UNSAFE")
        with os.fdopen(fd,"rb",closefd=False) as f:
            data=f.read(limit+1)
        if len(data)>limit:raise ValueError("PRIVATE_FILE_TOO_LARGE")
        return json.loads(data)
    finally:os.close(fd)

def age(stamp,now):
    if not isinstance(stamp,str) or not re.search(r"(Z|[+-][0-9]{2}:[0-9]{2})$",stamp):return None
    try:
        n=datetime.fromisoformat(stamp.replace("Z","+00:00"))
        if n.tzinfo is None:return None
        return (now-n).total_seconds()
    except (ValueError,TypeError,OverflowError):return None

def safe_name(s):
    return isinstance(s,str) and 2<=len(s)<=100 and s==s.strip() and not re.search(r"[<>{}|\x00-\x1f\x7f]",s)

def build(registry,directory,calendars,now=None):
    now=now or datetime.now(timezone.utc)
    out={"schema":SCHEMA,"classification":CLASSIFICATION,"routes":[]}
    if not isinstance(registry,dict) or not isinstance(directory,dict):return out
    if (registry.get("schema")!="jamaica.origin-registry.v1" or registry.get("source")!="BG_FLTX" or
        registry.get("classification")!="SEARCH_SCOPE_ONLY_NOT_OFFERS" or
        not isinstance(registry.get("cities"),dict) or registry["cities"].get(ORIGIN_ID)!=ORIGIN or
        not isinstance(registry.get("countries"),dict)):return out
    a=age(registry.get("observed_at_utc"),now)
    if a is None or not -60<=a<=86400:return out
    pairs=registry.get("pairs");rows=directory.get("countries")
    if not isinstance(pairs,list) or len(pairs)>10000 or not isinstance(rows,list) or len(rows)>1000:return out
    pc=Counter(p.get("country_id") for p in pairs if isinstance(p,dict) and p.get("origin_id")==ORIGIN_ID and isinstance(p.get("country_id"),str))
    dc=Counter(str(r.get("id")) for r in rows if isinstance(r,dict))
    by_id={str(r.get("id")):r for r in rows if isinstance(r,dict)}
    today=(now+timedelta(hours=8)).date()
    names=set()
    for p in pairs:
        if not isinstance(p,dict) or p.get("origin_id")!=ORIGIN_ID or p.get("origin")!=ORIGIN:continue
        cid=p.get("country_id");name=p.get("country");transport=p.get("transport_indicator")
        if not isinstance(cid,str) or not re.fullmatch(r"[0-9]{7,20}",cid) or pc[cid]!=1 or dc[cid]!=1 or not safe_name(name):continue
        r=by_id[cid]
        if registry["countries"].get(cid)!=name or r.get("name")!=name or r.get("has_tour_catalog") is not True or type(transport) is not int or not 2<=transport<=255:continue
        c=calendars.get(cid)
        if not isinstance(c,dict) or c.get("schema")!="jamaica.bg-api-calendar.v140" or c.get("classification")!=CLASSIFICATION or c.get("origin_id")!=ORIGIN_ID or c.get("country_id")!=cid:continue
        a=age(c.get("observed_at_utc"),now)
        if a is None or not -60<=a<=TTL:continue
        ds=c.get("dates")
        if not isinstance(ds,list) or len(ds)>367:continue
        days={}
        for d in ds:
            if not isinstance(d,dict):continue
            raw=d.get("date");ns=d.get("nights")
            if not isinstance(raw,str) or not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}",raw):continue
            try:day=datetime.strptime(raw,"%Y-%m-%d").date()
            except ValueError:continue
            if not today<=day<=today+timedelta(days=366) or not isinstance(ns,list) or not ns or len(ns)>180 or any(type(n) is not int or not 1<=n<=180 for n in ns):continue
            days.setdefault(raw,set()).update(ns)
        if not days:continue
        if name.casefold() in names:return {"schema":SCHEMA,"classification":CLASSIFICATION,"routes":[]}
        names.add(name.casefold())
        out["routes"].append({"origin":ORIGIN,"country":name,"observed_at_utc":c["observed_at_utc"],"dates":[{"date":d,"nights":sorted(n)} for d,n in sorted(days.items())]})
    out["routes"].sort(key=lambda r:r["country"])
    return out

def project(directory,*,state=None,registry_path=None,now=None):
    state=Path(state or Path.home()/".local/state/jamaica-site-bg-bot")
    registry_path=Path(registry_path or Path.home()/".local/state/jamaica-multi-city-preflight/registry.json")
    try:registry=private_read(registry_path,4_000_000)
    except (OSError,ValueError,UnicodeError):registry=None
    calendars={}
    if isinstance(registry,dict) and isinstance(registry.get("pairs"),list) and len(registry["pairs"])<=10000:
        for p in registry["pairs"]:
            if not isinstance(p,dict) or p.get("origin_id")!=ORIGIN_ID:continue
            cid=p.get("country_id")
            if not isinstance(cid,str) or not re.fullmatch(r"[0-9]{7,20}",cid) or cid in calendars:continue
            try:calendars[cid]=private_read(state/("api-calendar-v140-"+cid+".json"))
            except (OSError,ValueError,UnicodeError):continue
    payload=build(registry,directory,calendars,now)
    data=json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode()+b"\n"
    if len(data)>MAX_BYTES:raise ValueError("SOURCE_CALENDAR_TOO_LARGE")
    return payload
