"""Offline acceptance of three reviewed selection functions only.

No installed worker import, top-level execution, state mutation, network,
publication or activation. Dependency stubs intentionally isolate broad
rotation from positive-history refresh and ordinary fallback.
"""
import argparse
import ast
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime,timedelta,timezone
from pathlib import Path
from scripts.bg_origin_scope import IRKUTSK_ID
from scripts.bg_scoped_evidence import validated_registry_scope
from scripts.bg_worker_city_contract import read_worker
from scripts.prepare_bg_city_rotation_s35 import prepare

TARGETS={"v96_wide_pick","v97_pick","v104_pick"}
BUILTINS={x.__name__:x for x in (isinstance,dict,list,set,str,int,type,len,all,max,map,
    sorted,range,ValueError,TypeError,KeyError,StopIteration,AttributeError)}

def age(raw,now):
    try:
        stamp=datetime.fromisoformat(raw)
        seconds=(now-stamp).total_seconds()
        return seconds if 0<=seconds<=86400 else None
    except (ValueError,TypeError,AttributeError):return None

def selectors(raw):
    tree=ast.parse(raw)
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in TARGETS]
    if len(nodes)!=3 or {n.name for n in nodes}!=TARGETS:
        raise ValueError("SELECTOR_CONTRACT")
    for node in nodes:
        if node.decorator_list or any(isinstance(n,(ast.Import,ast.ImportFrom,ast.Global,ast.Nonlocal))
                                       for n in ast.walk(node)):
            raise ValueError("SELECTOR_CONTRACT")
    # Only the three reviewed function definitions; the input must be
    # authenticated by prepare() before this private helper is called.
    ns={"__builtins__":BUILTINS,"datetime":datetime,"defaultdict":defaultdict,
        "CITY_ID":IRKUTSK_ID,"V96_PAIR":re.compile(r"[0-9]{7,20}\|[0-9]{7,20}"),
        "CORE_V77":("Китай","Вьетнам","Таиланд"),"V84_COUNTRIES":("Египет",),
        "_v77_age":age,"v96_positive_history":lambda *_:{},
        "v84_pick":lambda *_:None}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),"<reviewed-selectors>","exec"),ns)
    return ns["v104_pick"]

def fixture(now):
    cities={str(100510398000+i):"Тестовый город "+str(i) for i in range(59)}
    cities[IRKUTSK_ID]="Иркутск"
    countries={"100410000051":"Таиланд","100410000047":"Египет"}
    return {"schema":"jamaica.origin-registry.v1","classification":"SEARCH_SCOPE_ONLY_NOT_OFFERS",
            "source":"BG_FLTX","observed_at_utc":now.isoformat(),"cities":cities,"countries":countries,
            "pairs":[{"origin_id":oid,"origin":origin,"country_id":cid,"country":country,
                      "transport_indicator":3}
                     for oid,origin in cities.items() for cid,country in countries.items()]}

def exercise(pick,reg,now):
    state={"cycle":0,"v84_city_attempts":{}}
    selected=[]
    for i in range(90):
        moment=now+timedelta(seconds=180*i)
        scope=pick(reg,state,moment,validated_registry_scope,expansion_phase=i%3)
        if scope is not None:
            if scope.origin_id==IRKUTSK_ID:raise ValueError("LEGACY_SCOPE")
            selected.append(scope.origin_id)
            state["v84_city_attempts"][scope.origin_id+"|"+scope.country_id]=moment.isoformat()
    return {"wide_selections":len(selected),"unique_cities":len(set(selected)),
            "first_59_distinct":len(set(selected[:59]))==59}

def verify(raw):
    candidate=prepare(raw)
    original=selectors(raw)
    proposed=selectors(candidate)
    now=datetime(2026,12,12,0,tzinfo=timezone.utc)
    reg=fixture(now)
    old=exercise(original,reg,now);new=exercise(proposed,reg,now)
    if old["wide_selections"]!=30 or new["wide_selections"]!=60 or not new["first_59_distinct"]:
        raise ValueError("WIDE_COVERAGE_REGRESSION")
    expired=now+timedelta(hours=25)
    for pick in (original,proposed):
        for phase in range(3):
            if pick(reg,{},expired,validated_registry_scope,expansion_phase=phase) is not None:
                raise ValueError("EXPIRED_REGISTRY_ADMITTED")
    state={"v84_city_attempts":{p["origin_id"]+"|"+p["country_id"]:now.isoformat() for p in reg["pairs"]}}
    for phase in (1,2):
        if proposed(reg,state,now,validated_registry_scope,expansion_phase=phase) is not None:
            raise ValueError("COOLDOWN_REGRESSION")
    return {"status":"S36_ISOLATED_ACCEPTANCE_PASS","classification":"SYNTHETIC_NOT_LIVE_SEARCH",
            "original_sha256":hashlib.sha256(raw).hexdigest(),
            "candidate_sha256":hashlib.sha256(candidate).hexdigest(),
            "synthetic_city_slots":90,"original":old,"candidate":new,
            "expired_registry_rejected":True,"recent_attempts_blocked":True,
            "dependency_stubs":["positive_history","ordinary_fallback","history_age"],
            "provider_requests":0,"production_changed":False,"execution_allowed":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path,required=True)
    a=p.parse_args()
    try:print(json.dumps(verify(read_worker(a.source)),ensure_ascii=False,indent=2))
    except (OSError,ValueError,TypeError,KeyError,AttributeError,SyntaxError,UnicodeError):
        print("S36_HOLD_ACCEPTANCE_FAILED")
        return 2
    return 0
if __name__=="__main__":raise SystemExit(main())
