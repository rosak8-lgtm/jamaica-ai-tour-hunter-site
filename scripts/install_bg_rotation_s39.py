"""Owner-run deployment only, never refreshes registry or starts a search service.

Requires independently authorized normal BG operation, a fresh registry,
clear existing time gates, reviewed S38 bundle and S37 compatibility.
No change to state, registry, network controls or other operators.
"""
import argparse
import fcntl
import json
import os
import stat
import subprocess
import tempfile
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from scripts.bg_registry_health import registry_health,guard_health
from scripts.bg_scoped_publisher_bridge import private_directory,private_json
from scripts.bg_worker_city_contract import read_worker,REVIEWED_WORKER
from scripts.prepare_bg_refresh_s27 import digest,read_regular,REVIEWED_PUBLISHER
from scripts.prepare_bg_refresh_s37 import CANDIDATE
from scripts.prepare_bg_city_rotation_s35 import prepare
from scripts.prepare_bg_deployment_s38 import inspect_manifest,next_manifest

TIMER="jamaica-website-bg-bot-v1.timer"
SERVICE="jamaica-website-bg-bot-v1.service"

def pair(root):
    return (read_worker(root/"site_bot.py"),read_regular(root/"FILES.sha256"))

def contract(root,bundle):
    for p in (bundle,bundle/"rollback",bundle/"candidate"):private_directory(p)
    old=pair(bundle/"rollback");new=pair(bundle/"candidate")
    if digest(old[0])!=REVIEWED_WORKER or digest(new[0])!=CANDIDATE:
        raise ValueError("BUNDLE_WORKER_HASH")
    if prepare(old[0])!=new[0] or next_manifest(old[1])!=new[1]:
        raise ValueError("BUNDLE_PAIR_MISMATCH")
    if pair(root)!=old:raise ValueError("LIVE_PAIR_CHANGED")
    inspect_manifest(old[1],root)
    return old,new

def gates(home):
    rp=home/".local/state/jamaica-multi-city-preflight/registry.json"
    sp=home/".local/state/jamaica-site-bg-bot/state.json"
    for p in (rp,sp):private_directory(p.parent)
    reg,_=private_json(rp,4_000_000)
    state,_=private_json(sp,2_000_000)
    now=datetime.now(timezone.utc)
    if registry_health(reg,now)["status"]!="CURRENT":raise ValueError("REGISTRY_NOT_CURRENT")
    if guard_health(state,now)["status"]!="TIME_GATES_CLEAR_ONLY":
        raise ValueError("NETWORK_GUARD_NOT_CLEAR")
    pub=home/".local/opt/jamaica-oracle-catalog/oracle_site_publisher.py"
    if digest(read_worker(pub))!=REVIEWED_PUBLISHER:
        raise ValueError("PUBLISHER_CONTRACT_CHANGED")

@contextmanager
def existing_lock(path):
    fd=os.open(path,os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        a=os.fstat(f.fileno());b=path.lstat()
        if (not stat.S_ISREG(a.st_mode) or a.st_uid!=os.geteuid() or
            a.st_mode&0o077 or a.st_nlink!=1 or
            (a.st_dev,a.st_ino)!=(b.st_dev,b.st_ino)):
            raise ValueError("UNSAFE_SITE_LOCK")
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        b=path.lstat()
        if (a.st_dev,a.st_ino)!=(b.st_dev,b.st_ino):raise ValueError("SITE_LOCK_CHANGED")
        yield

def atomic_write(path,data):
    info=path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or
        info.st_nlink!=1 or info.st_mode&0o022):
        raise ValueError("UNSAFE_INSTALL_FILE")
    fd,tmp=tempfile.mkstemp(prefix=".s39-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),stat.S_IMODE(info.st_mode))
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
        d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def validate_installed_pair(root,expected):
    if pair(root)!=expected:raise ValueError("INSTALL_VERIFY")
    inspect_manifest(expected[1],root,worker_pin=digest(expected[0]))

def verified_pair(root,expected):
    try:
        validate_installed_pair(root,expected)
        return True
    except (OSError,ValueError,TypeError):
        return False

def replace_pair(root,old,new,*,write=atomic_write,verify=None):
    if pair(root)!=old:raise ValueError("LIVE_PAIR_CHANGED")
    try:
        write(root/"site_bot.py",new[0])
        write(root/"FILES.sha256",new[1])
        if pair(root)!=new:raise ValueError("INSTALL_VERIFY")
        if verify is not None:verify()
    except BaseException:
        # Restore only code and its manifest, NEVER supplier or search state.
        write(root/"site_bot.py",old[0])
        write(root/"FILES.sha256",old[1])
        if pair(root)!=old:raise ValueError("ROLLBACK_VERIFY")
        raise

def ctl(*args):
    return subprocess.run(["systemctl","--user",*args],check=True,
                          capture_output=True,text=True,timeout=30).stdout.strip()

def install(home,bundle,*,control=ctl,gate=gates):
    root=home/".local/opt/jamaica-website-bg-bot-v1"
    old,new=contract(root,bundle)
    gate(home)
    if control("show",TIMER,"-p","Unit","--value")!=SERVICE:
        raise ValueError("TIMER_UNIT_MISMATCH")
    if str(root/"site_bot.py") not in control("show",SERVICE,"-p","ExecStart","--value"):
        raise ValueError("SERVICE_PATH_MISMATCH")
    if control("is-active",TIMER)!="active":raise ValueError("TIMER_NOT_ACTIVE")
    safe_to_resume=False
    stopped=False
    try:
        control("stop",TIMER)
        stopped=True
        # Do not interrupt an in-flight provider request.
        if control("show",SERVICE,"-p","ActiveState","--value")!="inactive":
            safe_to_resume=verified_pair(root,old)
            raise ValueError("SERVICE_NOT_IDLE")
        lock=home/".local/state/jamaica-site-bg-bot/lock"
        with existing_lock(lock):
            try:
                gate(home)
                if control("show",SERVICE,"-p","ActiveState","--value")!="inactive":
                    raise ValueError("SERVICE_NOT_IDLE")
                if contract(root,bundle)!=(old,new):raise ValueError("BUNDLE_CHANGED")
                replace_pair(root,old,new,verify=lambda:validate_installed_pair(root,new))
            finally:
                # A failed or interrupted pair write must not resume the timer
                # unless the exact old/new pair can be read back.
                safe_to_resume=verified_pair(root,old) or verified_pair(root,new)
        return {"status":"S39_CODE_INSTALLED","worker_sha256":CANDIDATE,
                "production_code_changed":True,"provider_requests_by_installer":0,
                "forced_service_start":False,"live_search_verified":False}
    finally:
        if stopped and not safe_to_resume:
            # Lock contention or a failure before writes may leave old pair.
            safe_to_resume=verified_pair(root,old)
        if stopped and safe_to_resume:
            control("start",TIMER)
            if control("is-active",TIMER)!="active":raise ValueError("TIMER_RESTORE")
        elif stopped:
            print("S39_TIMER_LEFT_STOPPED_PAIR_REVIEW_REQUIRED")

def install_stopped(home,bundle,*,control=ctl,gate=gates):
    """Explicit owner-approved cold deployment after the same normal gates.
    Never starts, stops, enables or unmasks any unit. An external concurrent
    administrator must not operate these units during the maintenance window.
    """
    root=home/".local/opt/jamaica-website-bg-bot-v1"
    old,new=contract(root,bundle)
    gate(home)
    def idle():
        if control("show",TIMER,"-p","Unit","--value")!=SERVICE:
            raise ValueError("TIMER_UNIT_MISMATCH")
        if str(root/"site_bot.py") not in control("show",SERVICE,"-p","ExecStart","--value"):
            raise ValueError("SERVICE_PATH_MISMATCH")
        if control("show",TIMER,"-p","ActiveState","--value")!="inactive":
            raise ValueError("TIMER_NOT_INACTIVE")
        if control("show",SERVICE,"-p","ActiveState","--value")!="inactive":
            raise ValueError("SERVICE_NOT_IDLE")
    idle()
    lock=home/".local/state/jamaica-site-bg-bot/lock"
    with existing_lock(lock):
        gate(home)
        idle()
        if contract(root,bundle)!=(old,new):raise ValueError("BUNDLE_CHANGED")
        def verify():
            validate_installed_pair(root,new)
            idle()
        replace_pair(root,old,new,verify=verify)
    return {"status":"S48_CODE_INSTALLED_TIMER_LEFT_INACTIVE",
            "worker_sha256":CANDIDATE,"production_code_changed":True,
            "provider_requests_by_installer":0,"service_control_performed":False,
            "forced_service_start":False,"live_search_verified":False}

def preflight(home,bundle,*,control=ctl,gate=gates):
    """Read-only deployment diagnostics; never authorizes an operation."""
    root=home/".local/opt/jamaica-website-bg-bot-v1"
    checks={}
    safe_codes={"BUNDLE_WORKER_HASH","BUNDLE_PAIR_MISMATCH","LIVE_PAIR_CHANGED",
                "REGISTRY_NOT_CURRENT","NETWORK_GUARD_NOT_CLEAR",
                "PUBLISHER_CONTRACT_CHANGED","TIMER_UNIT_MISMATCH",
                "SERVICE_PATH_MISMATCH","TIMER_NOT_ACTIVE","SERVICE_NOT_IDLE"}
    def check(name,fn):
        try:
            fn()
            checks[name]="PASS"
        except (OSError,ValueError,TypeError,KeyError,AttributeError,
                SyntaxError,RecursionError,OverflowError,subprocess.SubprocessError) as exc:
            checks[name]=str(exc) if type(exc) is ValueError and str(exc) in safe_codes else "REVIEW_REQUIRED"
    def require(condition,code):
        if not condition:raise ValueError(code)
    check("bundle",lambda:contract(root,bundle))
    check("local_gates",lambda:gate(home))
    check("timer_unit",lambda:require(
        control("show",TIMER,"-p","Unit","--value")==SERVICE,"TIMER_UNIT_MISMATCH"))
    check("service_path",lambda:require(
        str(root/"site_bot.py") in control("show",SERVICE,"-p","ExecStart","--value"),
        "SERVICE_PATH_MISMATCH"))
    check("timer_active",lambda:require(
        control("show",TIMER,"-p","ActiveState","--value")=="active","TIMER_NOT_ACTIVE"))
    check("service_idle",lambda:require(
        control("show",SERVICE,"-p","ActiveState","--value")=="inactive","SERVICE_NOT_IDLE"))
    return {"status":"S44_CHECKS_PASS_NOT_AUTHORIZATION" if all(v=="PASS" for v in checks.values())
            else "S44_HOLD", "classification":"READ_ONLY_NOT_AUTHORIZATION",
            "checks":checks,"execution_allowed":False,"provider_requests":0,
            "production_changed":False,"service_control_performed":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--bundle",type=Path,required=True)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--apply-reviewed",action="store_true")
    mode.add_argument("--check-only",action="store_true")
    mode.add_argument("--apply-reviewed-stopped",action="store_true")
    a=p.parse_args()
    if a.check_only:
        print(json.dumps(preflight(Path.home(),a.bundle),indent=2))
        return 0
    if not (a.apply_reviewed or a.apply_reviewed_stopped):
        print("S39_EXPLICIT_DEPLOYMENT_REQUIRED")
        return 2
    try:
        action=install_stopped if a.apply_reviewed_stopped else install
        print(json.dumps(action(Path.home(),a.bundle),indent=2))
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):
        print("S39_HOLD_REVIEW_LOCAL_PAIR_AND_TIMER")
        return 2
    return 0
if __name__=="__main__":raise SystemExit(main())
