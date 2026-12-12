"""Read-only audit of installed worker source and city attempt history.
Never imports or executes the worker. Never reports raw source, secrets,
browser sessions, prices or supplier URLs. No provider calls.
"""
import ast
import hashlib
import json
import os
import stat
from datetime import datetime,timezone
from pathlib import Path
from scripts.bg_registry_health import registry_health,guard_health
from scripts.bg_scoped_evidence import instant
from scripts.bg_scoped_publisher_bridge import private_directory,private_json

REVIEWED_WORKER="0ad8da9656b839695ec98388a56fbf945f17c2205e859c58a693788fbe9bfb70"
TARGETS=frozenset(("OriginQueue","v84_pick","v84_record_attempt","v93_pick",
    "v96_wide_pick","v96_pick","v97_pick","v104_pick","v100_lane",
    "v115_select","v162_cooldown_age","save_staged_batch"))

def read_worker(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        info=os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid()
            or info.st_mode&0o022 or info.st_nlink!=1 or not 1<=info.st_size<=2_000_000):
            raise ValueError("UNSAFE_WORKER")
        data=stream.read(2_000_001)
        if len(data)!=info.st_size:raise ValueError("WORKER_CHANGED")
    return data

def inspect_source(raw):
    digest=hashlib.sha256(raw).hexdigest()
    tree=ast.parse(raw)
    definitions={n.name for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
    calls={}
    def scan(node,owner):
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
            owner=node.name
        if isinstance(node,ast.Call):
            target=node.func.id if isinstance(node.func,ast.Name) else (
                node.func.attr if isinstance(node.func,ast.Attribute) else None)
            if target in TARGETS:calls.setdefault(target,set()).add(owner)
        for child in ast.iter_child_nodes(node):scan(child,owner)
    scan(tree,"<module>")
    return {"sha256":digest,"reviewed_hash_matches":digest==REVIEWED_WORKER,
            "known_definitions":sorted(definitions&TARGETS),
            "static_callers":{k:sorted(v) for k,v in sorted(calls.items())},
            "classification":"STATIC_CALLS_NOT_RUNTIME_PROOF"}

def attempt_coverage(registry,state,now):
    health=registry_health(registry,now)
    if state.get("schema")!="jamaica.site-bot.v1":raise ValueError("STATE_SCHEMA")
    history=state.get("v84_city_attempts",{})
    if not isinstance(history,dict) or len(history)>10000:raise ValueError("HISTORY_SHAPE")
    cities={}
    scopes={}
    for row in registry["pairs"]:
        key=row["origin_id"]+"|"+row["country_id"]
        scopes[key]=row["origin"]
        city=cities.setdefault(row["origin"],{"registered_routes":0,"recorded_routes":0,
                     "attempted_within_2h":0,"attempted_within_24h":0})
        city["registered_routes"]+=1
    invalid=unknown=0
    for key,raw in history.items():
        if key not in scopes:
            unknown+=1
            continue
        stamp=instant(raw)
        if stamp is None or stamp>now:
            invalid+=1
            continue
        city=cities[scopes[key]]
        city["recorded_routes"]+=1
        age=(now-stamp).total_seconds()
        if age<=7200:city["attempted_within_2h"]+=1
        if age<=86400:city["attempted_within_24h"]+=1
    extra=[v for k,v in cities.items() if k!="Иркутск"]
    return {"registry_status":health["status"],"cities":cities,
            "extra_cities_registered":len(extra),
            "extra_cities_with_recorded_attempt_2h":sum(v["attempted_within_2h"]>0 for v in extra),
            "extra_cities_with_recorded_attempt_24h":sum(v["attempted_within_24h"]>0 for v in extra),
            "invalid_history_entries":invalid,"unknown_scope_entries":unknown,
            "history_entries":len(history),
            "classification":"RETAINED_ATTEMPT_HISTORY_NOT_SUCCESS_OR_INVENTORY"}

def main():
    home=Path.home()
    now=datetime.now(timezone.utc)
    result={"classification":"READ_ONLY_WORKER_AUDIT","checked_at_utc":now.isoformat(),
            "execution_allowed":False,"provider_requests":0}
    try:
        worker=home/".local/opt/jamaica-website-bg-bot-v1/site_bot.py"
        result["worker"]=inspect_source(read_worker(worker))
        rp=home/".local/state/jamaica-multi-city-preflight/registry.json"
        sp=home/".local/state/jamaica-site-bg-bot/state.json"
        for p in (rp,sp):private_directory(p.parent)
        registry,_=private_json(rp,4_000_000)
        state,_=private_json(sp,2_000_000)
        result["coverage"]=attempt_coverage(registry,state,now)
        result["guard"]=guard_health(state,now)
        result["status"]="COMPLETE"
    except (OSError,ValueError,TypeError,KeyError,AttributeError,SyntaxError,RecursionError,OverflowError):
        result["status"]="AUDIT_INCOMPLETE"
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
