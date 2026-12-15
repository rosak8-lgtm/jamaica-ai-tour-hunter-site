"""Read-only BG route-registry health. Never authorizes or dispatches searches."""
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from collections import Counter
from scripts.bg_origin_scope import Scope

UTC=timezone.utc
def stamp(value):
    if not isinstance(value,str):raise ValueError("CLOCK")
    t=datetime.fromisoformat(value.replace("Z","+00:00"))
    if t.tzinfo is None:raise ValueError("CLOCK")
    return t.astimezone(UTC)

def registry_health(reg,now):
    if (reg.get("schema")!="jamaica.origin-registry.v1" or
        reg.get("classification")!="SEARCH_SCOPE_ONLY_NOT_OFFERS" or
        reg.get("source")!="BG_FLTX"):raise ValueError("REGISTRY_SCHEMA")
    seen=stamp(reg.get("observed_at_utc"))
    age=(now-seen).total_seconds()
    if age < -60:raise ValueError("REGISTRY_FUTURE")
    pairs=reg.get("pairs");cities=reg.get("cities");countries=reg.get("countries")
    if not isinstance(pairs,list) or not 1<=len(pairs)<=10000 or not isinstance(cities,dict) or not isinstance(countries,dict):
        raise ValueError("REGISTRY_SHAPE")
    used=set(); origins=set(); destinations=set(); irkutsk=set()
    for p in pairs:
        scope=Scope(p["origin_id"],p["origin"],p["country_id"],p["country"])
        key=(scope.origin_id,scope.country_id)
        if key in used or cities.get(scope.origin_id)!=scope.origin or countries.get(scope.country_id)!=scope.country:
            raise ValueError("REGISTRY_PAIR")
        if type(p.get("transport_indicator")) is not int or not 2<=p["transport_indicator"]<=255:
            raise ValueError("REGISTRY_TRANSPORT")
        used.add(key);origins.add(scope.origin_id);destinations.add(scope.country_id)
        if scope.origin=="Иркутск":irkutsk.add(scope.country_id)
    return {"status":"EXPIRED" if age>86400 else "CURRENT",
            "observed_at_utc":seen.isoformat(),"age_seconds":round(age),
            "expires_at_utc":(seen+timedelta(days=1)).isoformat(),
            "refresh_due":age>=43200,"pairs":len(used),"origins":len(origins),
            "destinations":len(destinations),"irkutsk_pairs":len(irkutsk)}

def guard_health(state,now):
    if state.get("schema")!="jamaica.site-bot.v1":raise ValueError("STATE_SCHEMA")
    hold=stamp(state["provider_hold_until_utc"]) if state.get("provider_hold_until_utc") is not None else None
    last=state.get("provider_last_hold")
    code=None
    if last is not None:
        if not isinstance(last,dict) or type(last.get("http_status")) is not int:
            raise ValueError("HOLD_METADATA")
        code=last["http_status"]; observed=stamp(last.get("observed_at_utc"))
        if hold is None or observed>hold or observed>now+timedelta(seconds=30):
            raise ValueError("HOLD_METADATA")
    quarantine=hold+timedelta(hours=24) if code in (429,503) else None
    out={"last_http_status":code,"hold_until_utc":hold.isoformat() if hold else None,
         "quarantine_until_utc":quarantine.isoformat() if quarantine else None}
    if code in (401,403):return dict(out,status="AUTH_REVIEW")
    if hold and now<hold:return dict(out,status="PROVIDER_HOLD")
    if quarantine and now<quarantine:return dict(out,status="RATE_QUARANTINE")
    def read(key):
        if key not in state:return None
        t=stamp(state[key])
        if t>now+timedelta(seconds=30):raise ValueError("FUTURE_CLOCK")
        return t
    start,end,legacy,exact=[read(k) for k in ("v108_network_started_utc","v108_network_ended_utc","last_completed_at_utc","v49_last_exact_api_attempt_utc")]
    if end is not None and (start is None or end<start):raise ValueError("NETWORK_ORDER")
    due=[x+timedelta(seconds=120) for x in (end,legacy,exact) if x is not None]
    if start is not None and end is None:due.append(start+timedelta(seconds=600))
    if not due:raise ValueError("NO_NETWORK_HISTORY")
    wait=max(0,math.ceil((max(due)-now).total_seconds()))
    return dict(out,status="SITE_COOLDOWN" if wait else "TIME_GATES_CLEAR_ONLY",wait_seconds=wait)

def report(reg,state,now):
    if now.tzinfo is None:raise ValueError("CLOCK")
    result={"classification":"READ_ONLY_DIAGNOSTIC_NOT_AUTHORIZATION","execution_allowed":False,
            "provider_requests":0,"checked_at_utc":now.isoformat()}
    for key,fn,data in (("registry",registry_health,reg),("guard",guard_health,state)):
        try:result[key]=fn(data,now)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            result[key]={"status":"INVALID_OR_MISSING"}
    r=result["registry"];g=result["guard"]
    if g["status"]!="TIME_GATES_CLEAR_ONLY":next_step="HOLD_OR_REVIEW_GUARDS"
    elif r["status"]=="INVALID_OR_MISSING":next_step="REVIEW_REGISTRY"
    elif r["refresh_due"]:next_step="REVIEW_AUTHORIZED_REFRESH_TOOL_CONTRACT"
    else:next_step="NO_DIRECTORY_REFRESH_DUE"
    result["next_step"]=next_step
    return result

def main():
    from scripts.bg_scoped_publisher_bridge import private_json, private_directory
    home=Path.home()
    def read(path,limit):
        try:
            if path.resolve()!=path.absolute():raise ValueError("PATH")
            private_directory(path.parent)
            return private_json(path,limit)[0]
        except (OSError,ValueError,TypeError,RecursionError):return {}
    reg=read(home/".local/state/jamaica-multi-city-preflight/registry.json",4_000_000)
    state=read(home/".local/state/jamaica-site-bg-bot/state.json",2_000_000)
    print(json.dumps(report(reg,state,datetime.now(UTC)),ensure_ascii=False,indent=2))
if __name__=="__main__":main()
