"""Offline candidate only. No worker execution, activation or supplier I/O."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
from scripts.bg_worker_city_contract import read_worker, REVIEWED_WORKER

OLD = '''    """On one city lane in three prefer a proven non-core scope; retain wide lane."""
    if expansion_phase%3==0 and isinstance(registry,dict):'''
NEW = '''    """Reserve two city phases for wide coverage, one for productive routes."""
    # Phase two already explores the full registry via v97_pick.
    # Reuse the same validated selector on phase one, not a new search slot.
    if expansion_phase%3==1:
        scope=v96_wide_pick(registry,state,moment,validate)
        if scope is not None:return scope
    if expansion_phase%3==0 and isinstance(registry,dict):'''

def prepare(raw):
    if hashlib.sha256(raw).hexdigest()!=REVIEWED_WORKER:
        raise ValueError("WORKER_REVIEW_REQUIRED")
    source=raw.decode("utf-8")
    before=ast.parse(source)
    if source.count(OLD)!=1:raise ValueError("PATCH_CONTEXT")
    candidate=source.replace(OLD,NEW,1)
    after=ast.parse(candidate)
    def split(tree):
        targets=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="v104_pick"]
        if len(targets)!=1:raise ValueError("PATCH_TARGET")
        other=[ast.dump(n,include_attributes=False) for n in tree.body if n is not targets[0]]
        return targets[0],other
    a,rest_a=split(before);b,rest_b=split(after)
    if rest_a!=rest_b or ast.dump(a)==ast.dump(b):
        raise ValueError("PATCH_SCOPE")
    if candidate.replace(NEW,OLD,1)!=source:
        raise ValueError("PATCH_REVERSIBILITY")
    compile(candidate,"<s35-worker-candidate>","exec")
    return candidate.encode("utf-8")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    try:
        raw=read_worker(a.source)
        result=prepare(raw)
        # Exclusive creation in a separate local review directory. Never
        # overwrite a worker, source file or existing candidate.
        fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"wb") as f:
            f.write(result)
        print(json.dumps({"status":"S35_OFFLINE_CANDIDATE_READY",
            "old_sha256":hashlib.sha256(raw).hexdigest(),
            "candidate_sha256":hashlib.sha256(result).hexdigest(),
            "changed_functions":["v104_pick"],"provider_requests":0,
            "production_changed":False,"execution_allowed":False},indent=2))
    except (OSError,ValueError,SyntaxError,UnicodeError):
        print("S35_HOLD_SOURCE_OR_CANDIDATE_INVALID")
        return 2
    return 0

if __name__=="__main__":raise SystemExit(main())
