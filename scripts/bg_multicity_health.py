"""Read-only city diagnostics. No supplier calls, no publication, no writes."""
import json
import os
import stat
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from scripts.bg_registry_health import registry_health
from scripts.bg_scoped_evidence import SCHEMA,MAX_RECORDS,MAX_BYTES,instant
from scripts.bg_scoped_publisher_bridge import NAME,MAX_FILES,MAX_READ_BYTES,private_json,private_directory

def audit(registry,staging,*,now):
    health=registry_health(registry,now)
    cities={}
    scopes={}
    for p in registry["pairs"]:
        key=p["origin_id"],p["country_id"]
        scopes[key]=p["origin"]
        city=cities.setdefault(p["origin"],{"historical_routes":0,"staged_files":0,
             "records":0,"recent_timestamps":0,"expired_timestamps":0,"invalid_timestamps":0})
        city["historical_routes"]+=1
    result={"classification":"PRIVATE_DIAGNOSTIC_NOT_OFFERS",
            "execution_allowed":False,"provider_requests":0,
            "registry_status":health["status"],"cities":cities,
            "errors":{},"scan_status":"COMPLETE"}
    errors=Counter()
    remaining=MAX_READ_BYTES
    try:
        private_directory(staging)
        with os.scandir(staging) as scan:
            entries=[]
            for item in scan:
                m=NAME.fullmatch(item.name)
                if not m:continue
                if len(entries)>=MAX_FILES:
                    raise ValueError("STAGING_FILE_LIMIT")
                entries.append((item.stat(follow_symlinks=False).st_mtime_ns,item.name,m.groups()))
    except (OSError,ValueError):
        result["scan_status"]="STAGING_MISSING_OR_UNSAFE"
        return result
    for _,name,key in sorted(entries,reverse=True):
        if key not in scopes:
            errors["scope_not_in_registry"]+=1
            continue
        city=cities[scopes[key]]
        city["staged_files"]+=1
        limit=min(MAX_BYTES,remaining)
        if limit<2:
            result["scan_status"]="READ_BUDGET_REACHED"
            break
        try:
            data,size=private_json(staging/name,limit)
            remaining-=size
        except (OSError,ValueError,TypeError,RecursionError):
            remaining-=limit
            errors["unreadable_file"]+=1
            continue
        records=data.get("records")
        if (data.get("schema")!=SCHEMA or data.get("classification")!="PRIVATE_ONLY_NOT_PUBLIC_OFFERS"
            or (data.get("origin_id"),data.get("country_id"))!=key
            or not isinstance(records,list) or len(records)>MAX_RECORDS):
            errors["invalid_ledger"]+=1
            continue
        for record in records:
            city["records"]+=1
            flight=record.get("flight") if isinstance(record,dict) else None
            seen=instant(flight.get("flight_checked_at_utc")) if isinstance(flight,dict) else None
            age=(now-seen).total_seconds() if seen is not None else None
            field=("invalid_timestamps" if age is None or age< -30 else
                   "expired_timestamps" if age>900 else "recent_timestamps")
            city[field]+=1
    for name,city in cities.items():
        city["status"]=("LEGACY_SEPARATE_CONTOUR" if name=="Иркутск" else
            "REGISTRY_EXPIRED" if health["status"]=="EXPIRED" else
            "AUDIT_INCOMPLETE" if result["scan_status"]!="COMPLETE" or errors else
            "NO_STAGED_RECORDS" if not city["records"] else
            "RECENT_TIMESTAMPS_REQUIRE_STRICT_PROOF_CHECK" if city["recent_timestamps"] else
            "NO_RECENT_STAGED_TIMESTAMPS")
    result["errors"]=dict(errors)
    return result

def main():
    home=Path.home()
    p=home/".local/state/jamaica-multi-city-preflight/registry.json"
    try:
        private_directory(p.parent)
        reg,_=private_json(p,4_000_000)
        result=audit(reg,home/".local/share/jamaica-oracle-catalog/private-bg-scoped-staging",
                     now=datetime.now(timezone.utc))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError,OverflowError):
        result={"classification":"PRIVATE_DIAGNOSTIC_NOT_OFFERS","execution_allowed":False,
                "provider_requests":0,"scan_status":"REGISTRY_INVALID_OR_MISSING"}
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
