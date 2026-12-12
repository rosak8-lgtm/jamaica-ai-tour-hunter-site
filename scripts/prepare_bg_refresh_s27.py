"""Offline compatibility preparation only; never sends operator requests.

Create a NEW local package. Preserve the original V164/V165 package and
all authorization/locking/cooldown checks. A changed publisher or shared
refresh source requires another review, not automatic repinning.
"""
import argparse
import hashlib
import json
import re
import shutil
import stat
from pathlib import Path

OLD_PUBLISHER="da4f1edd9d982755ce28b3f4657dd240709d2cc9af9970a6a30df48283e523d3"
REVIEWED_PUBLISHER="12e2e432d85c5d3998246ceebabcc5c95adcd30d2d94148f50d5f33e08488bfb"
REVIEWED_SHARED={
    "e86da2c4e5816d50085319dc187ef28d51975a55cedc8b2f594a949aafe8fd02",
    "a16f32584e0c8a3278985e8bac2165b37f8109393cde3a3cb420f54b3bc9cf8a",
}
MAX_FILE=4_000_000
MAX_TOTAL=24_000_000
NAME=re.compile(r"[A-Za-z0-9_.-]{1,100}\Z")
HEX=re.compile(r"[a-f0-9]{64}\Z")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def read_regular(path):
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_size>MAX_FILE:
        raise ValueError("UNSAFE_PACKAGE_FILE")
    data=path.read_bytes()
    if len(data)!=info.st_size:raise ValueError("PACKAGE_CHANGED")
    return data

def read_package(source,publisher):
    source=Path(source);publisher=Path(publisher)
    if not source.is_dir() or source.is_symlink():raise ValueError("SOURCE_DIRECTORY")
    if digest(read_regular(publisher))!=REVIEWED_PUBLISHER:
        raise ValueError("PUBLISHER_REVIEW_REQUIRED")
    manifest=read_regular(source/"FILES.sha256").decode("utf-8")
    files={};total=0
    for line in manifest.splitlines():
        parts=line.split(maxsplit=1)
        if len(parts)!=2 or not HEX.fullmatch(parts[0]):raise ValueError("MANIFEST")
        name=parts[1].lstrip("*").removeprefix("./")
        if not NAME.fullmatch(name) or name in (".","..","FILES.sha256") or name in files:
            raise ValueError("MANIFEST_NAME")
        raw=read_regular(source/name)
        if digest(raw)!=parts[0]:raise ValueError("MANIFEST_HASH")
        total+=len(raw)
        if total>MAX_TOTAL or len(files)>=100:raise ValueError("PACKAGE_BUDGET")
        files[name]=raw
    required={"shared_refresh.py","refresh.py","coverage_audit.py","run_from_lenovo.sh","test_shared_refresh.py"}
    if not required<=files.keys():raise ValueError("PACKAGE_INCOMPLETE")
    return files

def write_package(output,files):
    output=Path(output)
    # Never overwrite an existing directory or touch the live server.
    output.mkdir(mode=0o700,exist_ok=False)
    try:
        for name,raw in files.items():
            (output/name).write_bytes(raw)
            (output/name).chmod(0o600)
        (output/"FILES.sha256").write_text("".join(
            digest(raw)+"  "+name+"\n" for name,raw in files.items()),encoding="utf-8")
        (output/"FILES.sha256").chmod(0o600)
    except Exception:
        shutil.rmtree(output)
        raise

def prepare(source,output,publisher):
    files=read_package(source,publisher)
    shared=files["shared_refresh.py"]
    if digest(shared) not in REVIEWED_SHARED:raise ValueError("SHARED_REFRESH_REVIEW_REQUIRED")
    if shared.count(OLD_PUBLISHER.encode())!=1:raise ValueError("OLD_PIN")
    replacement=shared.replace(OLD_PUBLISHER.encode(),REVIEWED_PUBLISHER.encode())
    # Prove that the exact old source is recoverable by undoing the single pin.
    if replacement.replace(REVIEWED_PUBLISHER.encode(),OLD_PUBLISHER.encode())!=shared:
        raise ValueError("PIN_DIFF")
    files["shared_refresh.py"]=replacement
    write_package(output,files)
    return {"status":"S27_LOCAL_PACKAGE_PREPARED","files":len(files),
            "changed_source_files":["shared_refresh.py"],"publisher_sha256":REVIEWED_PUBLISHER,
            "provider_requests":0,"production_changed":False,"execution_allowed":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--publisher",type=Path,required=True)
    a=p.parse_args()
    try:print(json.dumps(prepare(a.source,a.output,a.publisher),ensure_ascii=False,indent=2))
    except (OSError,ValueError,UnicodeError):
        print("S27_HOLD_PACKAGE_OR_CONTRACT_INVALID")
        return 2
    return 0
if __name__=="__main__":raise SystemExit(main())
