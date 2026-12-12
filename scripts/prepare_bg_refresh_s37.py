"""Offline package for the exact S35 candidate reported by Oracle.
The active S27 package remains valid only for V163. This new package
must NOT be used unless the candidate is independently accepted and
installed with its matching manifest. No installation or supplier calls.
"""
import argparse
import ast
import json
from pathlib import Path
from scripts import prepare_bg_refresh_s27 as s27
from scripts.bg_worker_city_contract import REVIEWED_WORKER

CANDIDATE="39503f51fb9477f028335249c1ca62eb8dfcdaa37319b0459385d4e342767e46"
WORKER_PATH=".local/opt/jamaica-website-bg-bot-v1/site_bot.py"
PUBLISHER_PATH=".local/opt/jamaica-oracle-catalog/oracle_site_publisher.py"

def expected_candidate(source,publisher):
    files=s27.read_package(source,publisher)
    shared=files["shared_refresh.py"]
    old=REVIEWED_WORKER.encode()
    new=CANDIDATE.encode()
    pub=s27.REVIEWED_PUBLISHER.encode()
    if shared.count(pub)!=1 or shared.count(old)!=1 or new in shared:
        raise ValueError("S27_PIN_CONTRACT")
    restored=shared.replace(pub,s27.OLD_PUBLISHER.encode())
    if s27.digest(restored) not in s27.REVIEWED_SHARED:
        raise ValueError("S27_SOURCE_REVIEW_REQUIRED")
    changed=shared.replace(old,new,1)
    if changed.replace(new,old,1)!=shared:
        raise ValueError("PIN_DIFF")
    tree=ast.parse(changed)
    pins=[n for n in tree.body if isinstance(n,ast.Assign) and
          any(isinstance(t,ast.Name) and t.id=="PINS" for t in n.targets)]
    if len(pins)!=1 or ast.literal_eval(pins[0].value)!={
        WORKER_PATH:CANDIDATE,PUBLISHER_PATH:s27.REVIEWED_PUBLISHER}:
        raise ValueError("PINS_AST_CONTRACT")
    compile(changed,"<refresh-candidate>","exec")
    files["shared_refresh.py"]=changed
    return files

def prepare(source,output,publisher):
    files=expected_candidate(source,publisher)
    s27.write_package(output,files)
    return {"status":"S37_OFFLINE_PACKAGE_READY",
        "classification":"CANDIDATE_ONLY_NOT_AUTHORIZATION",
        "worker_sha256":CANDIDATE,"publisher_sha256":s27.REVIEWED_PUBLISHER,
        "changed_source_files":["shared_refresh.py"],"files":len(files),
        "provider_requests":0,"production_changed":False,
        "execution_allowed":False}

def audit(source,output,publisher):
    """Read-only comparison against the reviewed source transformation.
    This proves package equivalence, not authorization or provenance of
    every unchanged support file in the original source package.
    """
    if source.resolve()==output.resolve():raise ValueError("PACKAGE_NOT_SEPARATE")
    expected=expected_candidate(source,publisher)
    actual=s27.read_package(output,publisher)
    if expected.keys()!=actual.keys():raise ValueError("CANDIDATE_FILE_SET")
    if any(actual[name]!=raw for name,raw in expected.items()):
        raise ValueError("CANDIDATE_FILE_CONTENT")
    # Reject files outside the manifest, including hidden files and symlinks.
    for directory,files in ((source,expected),(output,actual)):
        if {p.name for p in directory.iterdir()}!=set(files)|{"FILES.sha256"}:
            raise ValueError("UNMANIFESTED_PACKAGE_ENTRY")
    return {"status":"S49_REFRESH_PACKAGE_EQUIVALENCE_PASS",
        "classification":"OFFLINE_COMPARISON_NOT_AUTHORIZATION",
        "files_verified":len(actual),"changed_source_files":["shared_refresh.py"],
        "worker_sha256":CANDIDATE,"publisher_sha256":s27.REVIEWED_PUBLISHER,
        "provider_requests":0,"production_changed":False,"execution_allowed":False}

def main():
    p=argparse.ArgumentParser()
    for name in ("source","output","publisher"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--audit-only",action="store_true")
    a=p.parse_args()
    action=audit if a.audit_only else prepare
    try:print(json.dumps(action(a.source,a.output,a.publisher),indent=2))
    except (OSError,ValueError,TypeError,SyntaxError,UnicodeError):
        print("S37_HOLD_PACKAGE_OR_PIN_INVALID")
        return 2
    return 0

if __name__=="__main__":raise SystemExit(main())
