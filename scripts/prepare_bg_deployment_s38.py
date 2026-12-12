"""Prepare an offline deployment/rollback bundle for the reviewed S35 worker.

Use only a private, trusted operator-owned installation and output directory.
No service control, state writes, network calls or installation.
"""
import argparse
import json
import os
import re
import shutil
from pathlib import Path
from scripts.bg_worker_city_contract import read_worker, REVIEWED_WORKER
from scripts.prepare_bg_refresh_s27 import digest, read_regular
from scripts.prepare_bg_refresh_s37 import CANDIDATE
from scripts.prepare_bg_city_rotation_s35 import prepare
from scripts.verify_bg_city_rotation_s36 import verify

LINE=re.compile(rb"([a-f0-9]{64}) ([ *])((?:\./)?[A-Za-z0-9_.-]{1,100})")
MAX_FILES=100
MAX_TOTAL=32_000_000

def inspect_manifest(raw,root):
    """Validate every listed flat package file; reject unknown manifest syntax."""
    entries={}
    total=0
    for line in raw.splitlines():
        match=LINE.fullmatch(line)
        if not match:raise ValueError("MANIFEST_LINE")
        pin,_,name=match.groups()
        name=name.decode("ascii").removeprefix("./")
        if name in (".","..","FILES.sha256") or name in entries or len(entries)>=MAX_FILES:
            raise ValueError("MANIFEST_NAME")
        data=read_regular(root/name)
        total+=len(data)
        if total>MAX_TOTAL:raise ValueError("MANIFEST_BUDGET")
        if digest(data)!=pin.decode("ascii"):raise ValueError("MANIFEST_HASH")
        entries[name]=pin.decode("ascii")
    if entries.get("site_bot.py")!=REVIEWED_WORKER:
        raise ValueError("WORKER_MANIFEST_PIN")
    return entries

def next_manifest(raw):
    lines=raw.splitlines(keepends=True)
    changed=0
    for i,line in enumerate(lines):
        match=LINE.fullmatch(line.rstrip(b"\r\n"))
        if match and match.group(3).removeprefix(b"./")==b"site_bot.py":
            if match.group(1)!=REVIEWED_WORKER.encode():
                raise ValueError("WORKER_MANIFEST_PIN")
            lines[i]=CANDIDATE.encode()+line[64:]
            changed+=1
    if changed!=1:raise ValueError("WORKER_MANIFEST_ENTRY")
    return b"".join(lines)

def stage(worker,candidate,output):
    worker=Path(worker);candidate=Path(candidate);output=Path(output)
    if worker.name!="site_bot.py" or worker.parent.resolve()!=worker.parent.absolute():
        raise ValueError("WORKER_PATH")
    if output.resolve().is_relative_to(worker.parent.resolve()):
        raise ValueError("OUTPUT_INSIDE_INSTALLATION")
    original=read_worker(worker)
    proposed=read_worker(candidate)
    if digest(original)!=REVIEWED_WORKER or digest(proposed)!=CANDIDATE:
        raise ValueError("WORKER_HASH")
    if prepare(original)!=proposed:raise ValueError("CANDIDATE_BYTES")
    acceptance=verify(original)
    if acceptance.get("status")!="S36_ISOLATED_ACCEPTANCE_PASS":
        raise ValueError("ACCEPTANCE")
    manifest=worker.parent/"FILES.sha256"
    raw=read_regular(manifest)
    entries=inspect_manifest(raw,worker.parent)
    replacement=next_manifest(raw)
    if read_worker(worker)!=original or read_regular(manifest)!=raw:
        raise ValueError("INSTALLATION_CHANGED")
    output.mkdir(mode=0o700,exist_ok=False)
    try:
        for folder,code,index in (("rollback",original,raw),("candidate",proposed,replacement)):
            dst=output/folder
            dst.mkdir(mode=0o700)
            for name,data in (("site_bot.py",code),("FILES.sha256",index)):
                path=dst/name
                path.write_bytes(data)
                path.chmod(0o600)
        report={"status":"S38_OFFLINE_BUNDLE_READY","classification":"NOT_INSTALLED",
            "manifest_entries_verified":len(entries),"old_worker_sha256":digest(original),
            "new_worker_sha256":digest(proposed),"old_manifest_sha256":digest(raw),
            "new_manifest_sha256":digest(replacement),"acceptance":acceptance,
            "provider_requests":0,"production_changed":False,"execution_allowed":False}
        path=output/"report.json"
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        path.chmod(0o600)
        return report
    except Exception:
        shutil.rmtree(output)
        raise

def main():
    p=argparse.ArgumentParser()
    for name in ("worker","candidate","output"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    try:print(json.dumps(stage(a.worker,a.candidate,a.output),ensure_ascii=False,indent=2))
    except (OSError,ValueError,TypeError,SyntaxError,UnicodeError):
        print("S38_HOLD_BUNDLE_CONTRACT")
        return 2
    return 0
if __name__=="__main__":raise SystemExit(main())
