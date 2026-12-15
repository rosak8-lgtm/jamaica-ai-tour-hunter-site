"""Website-only offline planning. No provider I/O, bot imports, or dispatch.
Input is an explicitly supplied normalized calendar snapshot, not offers.
Every date/night pair must be observed together, never a Cartesian product.
"""
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
import json
import re
from pathlib import Path
import argparse

SCHEMA="jamaica.website-bg-calendar.v1"
MAX_BYTES=16_000_000
MAX_SCOPES=10_000
MAX_SLOTS=100_000
PRIORITY={"Вьетнам":0,"Таиланд":1,"Китай":2}

def timestamp(value,now,ttl):
    if not isinstance(value,str):raise ValueError("TIMESTAMP")
    t=datetime.fromisoformat(value.replace("Z","+00:00"))
    if t.tzinfo is None or not -timedelta(seconds=30)<=now-t<=ttl:
        raise ValueError("STALE_OR_FUTURE_SNAPSHOT")
    return t

def identifier(s):
    if not isinstance(s,str) or not re.fullmatch(r"[0-9]{7,20}",s):
        raise ValueError("SCOPE_ID")
    return s

def name(s):
    if not isinstance(s,str) or not 2<=len(s)<=100 or any(ord(c)<32 or c in "<>{}|" for c in s):
        raise ValueError("SCOPE_NAME")
    return s

def plan(snapshot,now):
    if not isinstance(now,datetime) or now.tzinfo is None:raise ValueError("CLOCK")
    if not isinstance(snapshot,dict) or snapshot.get("schema")!=SCHEMA or snapshot.get("source")!="BG" or snapshot.get("classification")!="OBSERVED_CALENDAR_NOT_OFFERS":
        raise ValueError("SCHEMA")
    seen=timestamp(snapshot.get("observed_at_utc"),now,timedelta(hours=24))
    scopes=snapshot.get("scopes")
    if not isinstance(scopes,list) or not 1<=len(scopes)<=MAX_SCOPES:raise ValueError("SCOPES")
    city_names={};country_names={};used=set();groups=defaultdict(list)
    unknown=empty=duplicates=expired=total=0
    today=now.astimezone(timezone.utc).date()
    for row in scopes:
        if not isinstance(row,dict):raise ValueError("SCOPE")
        o,c=identifier(row.get("origin_id")),identifier(row.get("country_id"))
        origin,country=name(row.get("origin")),name(row.get("country"))
        if (o,c) in used or city_names.setdefault(o,origin)!=origin or country_names.setdefault(c,country)!=country:
            raise ValueError("SCOPE_CONFLICT")
        used.add((o,c))
        slots=row.get("slots")
        if slots is None:
            unknown+=1
            continue
        if not isinstance(slots,list):raise ValueError("SLOTS")
        total+=len(slots)
        if total>MAX_SLOTS:raise ValueError("SLOT_LIMIT")
        try:t=timestamp(row.get("calendar_observed_at_utc"),now,timedelta(hours=2))
        except ValueError:
            expired+=1
            continue
        if t>seen+timedelta(seconds=30):raise ValueError("CALENDAR_AFTER_SNAPSHOT")
        exact=set()
        for slot in slots:
            if not isinstance(slot,list) or len(slot)!=2:raise ValueError("SLOT")
            d,n=slot
            if not isinstance(d,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",d) or type(n) is not int or not 3<=n<=180:
                raise ValueError("SLOT_VALUE")
            day=date.fromisoformat(d)
            if day<today:continue
            if (d,n) in exact:duplicates+=1
            exact.add((d,n))
        if not exact:
            empty+=1
            continue
        tasks=deque({"origin_id":o,"origin":origin,"country_id":c,"country":country,
                     "depart_date":d,"nights":n,"calendar_observed_at_utc":t.isoformat()}
                    for d,n in sorted(exact))
        groups[o].append((PRIORITY.get(country,3),c,tasks))
    # Round robin across cities, and across countries within each city.
    cities=deque((o,deque(item[2] for item in sorted(groups[o],key=lambda x:x[:2])))
                 for o in sorted(groups))
    tasks=[]
    while cities:
        o,queue=cities.popleft()
        scope=queue.popleft()
        tasks.append(scope.popleft())
        if scope:queue.append(scope)
        if queue:cities.append((o,queue))
    return {"classification":"WEBSITE_OFFLINE_PLAN_NOT_OFFERS",
            "status":"PLANNED" if tasks else "NO_FRESH_OBSERVED_SLOTS",
            "registered_cities":len(city_names),"registered_countries":len(country_names),
            "registered_scopes":len(used),"unknown_calendar_scopes":unknown,
            "empty_calendar_scopes":empty,"stale_calendar_scopes":expired,
            "duplicate_slots_removed":duplicates,"planned_tasks":len(tasks),
            "tasks":tasks,"provider_requests":0,"dispatch_allowed":False,
            "publication_allowed":False,"bookable":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--snapshot",required=True,type=Path)
    a=p.parse_args()
    try:
        with a.snapshot.open("rb") as f:raw=f.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:raise ValueError("INPUT_LIMIT")
        print(json.dumps(plan(json.loads(raw),datetime.now(timezone.utc)),ensure_ascii=False))
    except (OSError,ValueError,TypeError,OverflowError,RecursionError):
        print(json.dumps({"status":"HOLD_INPUT_REVIEW","dispatch_allowed":False,"provider_requests":0}))
        return 2
    return 0

if __name__=="__main__":raise SystemExit(main())
