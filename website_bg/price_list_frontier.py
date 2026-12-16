"""Offline price-list frontier using observed BG v140 calendar data.

One task per exact origin/country/date/price-list identity, retaining every
advertised duration. This is a planning unit, not a proven HTTP request.
Never dispatch, acquire credentials, write bot state or publish.
"""
import argparse
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re

from scripts.bg_registry_health import registry_health
from scripts.bg_origin_scope import IRKUTSK_ID
from scripts.bg_scoped_publisher_bridge import private_directory, private_json
from website_bg.plan import PRIORITY, timestamp
from website_bg.minute_local import offline_guard
from website_bg.safety import INCIDENT_QUARANTINE

MAX_LISTS=100000
MAX_CALENDARS=10000
MAX_MEMBERSHIPS=2000000
SCHEMA="jamaica.bg-api-calendar.v140"

def days(value):
    if not isinstance(value,str) or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}",value):raise ValueError("DATE")
    return date.fromisoformat(value)

def nights(value):
    if not isinstance(value,list) or not 1<=len(value)<=180 or any(type(n) is not int or not 1<=n<=180 for n in value) or len(set(value))!=len(value):
        raise ValueError("NIGHTS")
    return set(value)

def plan(registry,observations,*,now):
    if not isinstance(now,datetime) or now.tzinfo is None:raise ValueError("CLOCK")
    now=now.astimezone(timezone.utc)
    health=registry_health(registry,now)
    if health["status"]!="CURRENT":raise ValueError("REGISTRY_NOT_CURRENT")
    if not isinstance(observations,list) or len(observations)>MAX_CALENDARS:raise ValueError("OBSERVATIONS")
    scope={(p["origin_id"],p["country_id"]):p for p in registry["pairs"]}
    groups=defaultdict(list);seen=set();stale=0;membership=0;slot_count=0;raw_count=0;raw_memberships=0;held=0
    for item in observations:
        c,a=item["calendar"],item["attempt"]
        key=(c["origin_id"],c["country_id"])
        if key not in scope or key in seen or c.get("schema")!=SCHEMA or c.get("classification")!="SOURCE_CALENDAR_ONLY_NOT_OFFERS":raise ValueError("SCOPE")
        seen.add(key)
        try:
            t=timestamp(c["observed_at_utc"],now,timedelta(hours=2))
            at=timestamp(a["at"],now,timedelta(hours=2,minutes=10))
            if a.get("ok") is not True or not at<=t<=now or t-at>timedelta(minutes=10):raise ValueError("LINK")
        except (ValueError,KeyError,TypeError):
            stale+=1;continue
        dates,lists=c["dates"],c["lists"]
        if not isinstance(dates,list) or len(dates)>367 or not isinstance(lists,list) or len(lists)>25000:raise ValueError("SHAPE")
        raw_count+=len(lists)
        if raw_count>MAX_LISTS:raise ValueError("LIST_LIMIT")
        expected={}
        for row in dates:
            d=row["date"];days(d)
            if d in expected:raise ValueError("DUPLICATE_DATE")
            expected[d]=nights(row["nights"])
        merged=defaultdict(set);ids=set();tasks=[];unique_slots=set()
        for row in lists:
            d,sid=row["date"],row["id_price"]
            if d not in expected or not isinstance(sid,str) or not re.fullmatch(r"[0-9]{7,25}",sid) or (d,sid) in ids:raise ValueError("LIST_IDENTITY")
            ids.add((d,sid));ns=nights(row["nights"]);merged[d].update(ns)
            raw_memberships+=len(ns)
            if raw_memberships>MAX_MEMBERSHIPS:raise ValueError("MEMBERSHIP_LIMIT")
            if days(d)<now.date():continue
            valid=sorted(n for n in ns if n>=3)
            if not valid:continue
            if (*key,sid,d) in INCIDENT_QUARANTINE:
                held+=1;continue
            p=scope[key]
            tasks.append({"origin_id":key[0],"origin":p["origin"],"country_id":key[1],"country":p["country"],
                          "depart_date":d,"id_price":sid,"advertised_nights":valid,
                          "calendar_observed_at_utc":t.isoformat()})
            membership+=len(valid)
            unique_slots.update((d,n) for n in valid)
        if dict(merged)!=expected or type(c.get("accepted_lists")) is not int or c["accepted_lists"]!=len(lists):raise ValueError("LIST_MISMATCH")
        slot_count+=len(unique_slots)
        if tasks:
            p=scope[key]
            groups[key[0]].append((PRIORITY.get(p["country"],3),key[1],deque(sorted(tasks,key=lambda x:(x["depart_date"],x["id_price"])))))
    # Fair across cities and countries; never remove an alternative price list.
    cities=deque(deque(q for _,_,q in sorted(groups[o],key=lambda x:x[:2])) for o in sorted(groups))
    tasks=[]
    while cities:
        city=cities.popleft();q=city.popleft();tasks.append(q.popleft())
        if q:city.append(q)
        if city:cities.append(city)
    return {"classification":"OFFLINE_PRICE_LIST_FRONTIER_NOT_OFFERS","registered_scopes":len(scope),
            "observed_scopes":len(seen),"unknown_scopes":len(scope)-len(seen),"stale_or_unlinked_scopes":stale,
            "list_tasks":len(tasks),"list_duration_memberships":membership,"distinct_date_night_slots":slot_count,
            "potential_grouped_units_saved":membership-len(tasks),"tasks":tasks,
            "historical_incident_tasks_held":held,
            "provider_requests":0,"dispatch_allowed":False,"publication_allowed":False,"bookable":False}

def inspect_existing(home,now):
    # The observed v140 file contract is Irkutsk-only. Do not invent other
    # cities or look at unrelated/private browser credentials.
    registry=home/".local/state/jamaica-multi-city-preflight/registry.json"
    state=home/".local/state/jamaica-site-bg-bot/state.json"
    for p in (registry,state):
        if p.resolve()!=p.absolute():raise ValueError("PATH")
        private_directory(p.parent)
    reg=private_json(registry,4000000)[0]
    health=registry_health(reg,now)
    if health["status"]!="CURRENT":return {"status":"REGISTRY_NOT_CURRENT","registered_scopes":health["pairs"],"provider_requests":0,"dispatch_allowed":False}
    s=private_json(state,2000000)[0]
    if s.get("schema")!="jamaica.site-bot.v1" or not isinstance(s.get("v140_calendar_attempts"),dict):raise ValueError("STATE")
    observations=[];missing=0;remaining=24000000
    for p in reg["pairs"]:
        if p["origin_id"]!=IRKUTSK_ID:continue
        cid=p["country_id"];a=s["v140_calendar_attempts"].get(cid)
        if not isinstance(a,dict) or a.get("ok") is not True:continue
        try:timestamp(a.get("at"),now,timedelta(hours=2,minutes=10))
        except ValueError:continue
        try:
            if remaining<2:raise ValueError("READ_BUDGET")
            c,size=private_json(state.parent/f"api-calendar-v140-{cid}.json",min(8000000,remaining))
            remaining-=size
            if c.get("origin_id")!=IRKUTSK_ID or c.get("country_id")!=cid:raise ValueError("CALENDAR_FILE_SCOPE")
        except (OSError,ValueError):missing+=1;continue
        observations.append({"calendar":c,"attempt":a})
    latest=private_json(state,2000000)[0]
    if latest.get("v140_calendar_attempts")!=s["v140_calendar_attempts"] or private_json(registry,4000000)[0]!=reg:raise ValueError("INPUT_CHANGED")
    result=plan(reg,observations,now=now)
    return {**result,"status":"PLANNED" if result["list_tasks"] else "NO_FRESH_LISTS","missing_or_invalid_files":missing}

def main():
    import sys
    sys.addaudithook(offline_guard)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inspect-existing",action="store_true",required=True)
    p.parse_args()
    try:
        r=inspect_existing(Path.home(),datetime.now(timezone.utc))
        print(json.dumps({k:v for k,v in r.items() if k!="tasks"},ensure_ascii=False))
        return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError,RuntimeError):
        print(json.dumps({"status":"HOLD_INPUT","provider_requests":0,"dispatch_allowed":False}))
        return 2
if __name__=="__main__":raise SystemExit(main())
