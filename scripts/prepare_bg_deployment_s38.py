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

# Exact installed manifest observed in the S40 Oracle report (2026-12-12).
# Capture pin independently recorded in V145_WORKER_INSTALL_PASS (2026-11-29).
# The V158 recovery retained all non-worker lines from the original archive.
LEGACY_MANIFEST="5b6d8b925b909736fec4be54c75de8e1d9edcbf2e5ec34bdd9e423c722d10542"
REVIEWED_CAPTURE="873ceabd46eebd4f2aa2f823fe23ad72b2a990e7b17d3f73987d151e5e2ad04a"
ARCHIVE_ONLY=frozenset(("test_site_bot.py","run_from_lenovo.sh","README_RU.md"))
LEGACY_FILES=ARCHIVE_ONLY|{"site_bot.py","bg_browser_v148.py","bg_catalog_v148.py",
                           "capture_bg_v148.js","visual_bridge_v148.py","install_on_oracle.sh"}

def legacy_manifest(raw):
    return digest(raw)==LEGACY_MANIFEST

class BundleHold(ValueError):
    def __init__(self,code,*,line=None,entry=None):
        super().__init__(code)
        self.code=code
        self.line=line
        self.entry=entry

def hold_report(exc):
    # Only explicit safe codes and validated flat manifest names. Never
    # print exception text, arbitrary paths, source or file contents.
    safe={"WORKER_PATH","OUTPUT_INSIDE_INSTALLATION","UNSAFE_WORKER","WORKER_CHANGED",
          "WORKER_HASH","CANDIDATE_BYTES","ACCEPTANCE","WORKER_REVIEW_REQUIRED",
          "PATCH_CONTEXT","PATCH_TARGET","PATCH_SCOPE","PATCH_REVERSIBILITY",
          "SELECTOR_CONTRACT","WIDE_COVERAGE_REGRESSION","EXPIRED_REGISTRY_ADMITTED",
          "COOLDOWN_REGRESSION","LEGACY_SCOPE","UNSAFE_PACKAGE_FILE","PACKAGE_CHANGED",
          "MANIFEST_LINE","MANIFEST_NAME","MANIFEST_BUDGET","MANIFEST_HASH",
          "MANIFEST_FILE_MISSING","MANIFEST_FILE_UNSAFE","MANIFEST_FILE_IO",
          "WORKER_MANIFEST_PIN","WORKER_MANIFEST_ENTRY","INSTALLATION_CHANGED",
          "LEGACY_MANIFEST_LAYOUT","ARCHIVE_FILE_PRESENT","CAPTURE_REVIEW_REQUIRED"}
    if isinstance(exc,FileNotFoundError):reason="FILE_MISSING"
    elif isinstance(exc,FileExistsError):reason="OUTPUT_EXISTS"
    elif isinstance(exc,PermissionError):reason="PERMISSION_DENIED"
    elif isinstance(exc,UnicodeError):reason="INVALID_ENCODING"
    elif isinstance(exc,SyntaxError):reason="SOURCE_SYNTAX"
    elif isinstance(exc,OSError):reason="LOCAL_IO"
    elif isinstance(exc,ValueError) and str(exc) in safe:reason=str(exc)
    else:reason="UNCLASSIFIED_CONTRACT"
    report={"status":"S38_HOLD_BUNDLE_CONTRACT","reason":reason,
            "provider_requests":0,"production_changed":False,"execution_allowed":False}
    if isinstance(exc,BundleHold):
        if type(exc.line) is int:report["manifest_line"]=exc.line
        if isinstance(exc.entry,str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}",exc.entry):
            report["manifest_entry"]=exc.entry
    return report

def inspect_manifest(raw,root,*,worker_pin=None):
    """Strict validation, with one exact historical archive migration."""
    legacy=legacy_manifest(raw)
    entries={}
    seen=set()
    total=0
    for number,line in enumerate(raw.splitlines(),1):
        match=LINE.fullmatch(line)
        if not match:raise BundleHold("MANIFEST_LINE",line=number)
        pin,_,name=match.groups()
        name=name.decode("ascii").removeprefix("./")
        if name in (".","..","FILES.sha256") or name in seen or len(seen)>=MAX_FILES:
            raise BundleHold("MANIFEST_NAME",line=number,entry=name)
        seen.add(name)
        if legacy and name in ARCHIVE_ONLY:
            # An absent archive-only file is not a verified installed file.
            # Even a dangling symlink counts as present and stops migration.
            try:(root/name).lstat()
            except FileNotFoundError:continue
            raise BundleHold("ARCHIVE_FILE_PRESENT",line=number,entry=name)
        try:data=read_regular(root/name)
        except FileNotFoundError:raise BundleHold("MANIFEST_FILE_MISSING",line=number,entry=name) from None
        except ValueError:raise BundleHold("MANIFEST_FILE_UNSAFE",line=number,entry=name) from None
        except OSError:raise BundleHold("MANIFEST_FILE_IO",line=number,entry=name) from None
        total+=len(data)
        if total>MAX_TOTAL:raise BundleHold("MANIFEST_BUDGET",line=number)
        expected=REVIEWED_CAPTURE if legacy and name=="capture_bg_v148.js" else pin.decode("ascii")
        if digest(data)!=expected:
            raise BundleHold("CAPTURE_REVIEW_REQUIRED" if legacy and name=="capture_bg_v148.js" else "MANIFEST_HASH",line=number,entry=name)
        entries[name]=expected
    if legacy and seen!=LEGACY_FILES:raise ValueError("LEGACY_MANIFEST_LAYOUT")
    if entries.get("site_bot.py")!=(REVIEWED_WORKER if worker_pin is None else worker_pin):
        raise ValueError("WORKER_MANIFEST_PIN")
    return entries

def next_manifest(raw):
    lines=raw.splitlines(keepends=True)
    legacy=legacy_manifest(raw)
    changed=0
    for i,line in enumerate(lines):
        match=LINE.fullmatch(line.rstrip(b"\r\n"))
        name=match.group(3).removeprefix(b"./").decode("ascii") if match else None
        if legacy and name in ARCHIVE_ONLY:
            lines[i]=b""
        elif legacy and name=="capture_bg_v148.js":
            lines[i]=REVIEWED_CAPTURE.encode()+line[64:]
        elif name=="site_bot.py":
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
            "manifest_entries_verified":len(entries),
            "legacy_manifest_migration":legacy_manifest(raw),
            "archive_only_absent":sorted(ARCHIVE_ONLY) if legacy_manifest(raw) else [],
            "capture_pin_source":"V145_INSTALL_REPORT" if legacy_manifest(raw) else "EXISTING_MANIFEST",
            "old_worker_sha256":digest(original),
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
    except (OSError,ValueError,TypeError,SyntaxError,UnicodeError) as exc:
        print(json.dumps(hold_report(exc),ensure_ascii=False,indent=2))
        return 2
    return 0
if __name__=="__main__":raise SystemExit(main())
