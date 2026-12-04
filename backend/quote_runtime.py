"""Owner-controlled WSGI entry point for the automatic quote service.

No public deployment or supplier implementation is bundled. The private
adapter must be independently reviewed and provide authentication, an
authorized live supplier and the shared provider permit. No test adapters
are loaded by default. Preflight does not execute the adapter.
"""
import argparse
import hashlib
import json
import os
import re
import stat
import types
from pathlib import Path
from backend.customer_inquiry_catalog import LocalCatalog
from backend.preview_quote_composition import build_quote_app

SCHEMA = "jamaica.quote-runtime.v1"
KEYS = {"schema","enabled","catalog_root","db_path","adapter_sha256"}
MAX_ADAPTER = 512*1024

def private_dir(path):
    path=Path(path)
    if not path.is_absolute() or path.resolve()!=path:
        raise ValueError("PRIVATE_PATH_REQUIRED")
    st=path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077:
        raise ValueError("PRIVATE_DIRECTORY_REQUIRED")
    return path

def private_bytes(path,limit):
    private_dir(path.parent)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077 or st.st_nlink!=1 or not 1<=st.st_size<=limit:
            raise ValueError("PRIVATE_FILE_REQUIRED")
        with os.fdopen(fd,"rb",closefd=False) as stream:
            raw=stream.read(limit+1)
        if len(raw)>limit:
            raise ValueError("PRIVATE_FILE_LIMIT")
        return raw
    finally:
        os.close(fd)

def inspect(config_path):
    config_path=Path(config_path)
    private_dir(config_path.parent)
    config=json.loads(private_bytes(config_path,8192))
    if not isinstance(config,dict) or set(config)!=KEYS or config["schema"]!=SCHEMA or type(config["enabled"]) is not bool:
        raise ValueError("RUNTIME_CONFIG_INVALID")
    if not all(isinstance(config[k],str) for k in ("catalog_root","db_path","adapter_sha256")):
        raise ValueError("RUNTIME_CONFIG_INVALID")
    root=Path(config["catalog_root"])
    LocalCatalog(root)
    db=Path(config["db_path"])
    private_dir(db.parent)
    if db.resolve()!=db or db.is_relative_to(root) or not db.is_absolute():
        raise ValueError("PRIVATE_DB_OUTSIDE_CATALOG_REQUIRED")
    if db.exists():
        st=db.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077 or st.st_nlink!=1:
            raise ValueError("PRIVATE_DB_REQUIRED")
    if config_path.is_relative_to(root):
        raise ValueError("PRIVATE_CONFIG_OUTSIDE_CATALOG_REQUIRED")
    adapter_path=config_path.parent/"adapter.py"
    raw=private_bytes(adapter_path,MAX_ADAPTER)
    pin=config["adapter_sha256"]
    if not re.fullmatch(r"[a-f0-9]{64}",pin) or hashlib.sha256(raw).hexdigest()!=pin:
        raise ValueError("ADAPTER_PIN_MISMATCH")
    compiled=compile(raw,str(adapter_path),"exec")
    return config,compiled

def preflight(config_path):
    config,_=inspect(config_path)
    return {"status":"CONFIG_AND_ADAPTER_PIN_OK","enabled_requested":config["enabled"],
            "adapter_executed":False,"supplier_verified":False,"live_requests":0,
            "https_verified":False,"booking_enabled":False,"payment_enabled":False}

def create_application(config_path=None):
    config,code=inspect(config_path or os.environ.get("JAMAICA_QUOTE_RUNTIME_CONFIG",""))
    if config["enabled"] is not True:
        raise ValueError("QUOTE_RUNTIME_DISABLED")
    # Executed ONLY on explicit service start with owner-pinned code.
    # This is trusted private application code, not a sandbox.
    namespace=types.ModuleType("jamaica_private_quote_adapter")
    namespace.__file__=str(Path(config_path or os.environ["JAMAICA_QUOTE_RUNTIME_CONFIG"]).parent/"adapter.py")
    exec(code,namespace.__dict__)
    factory=getattr(namespace,"build_adapters",None)
    if not callable(factory):
        raise ValueError("ADAPTER_FACTORY_REQUIRED")
    adapters=factory()
    if not isinstance(adapters,dict) or set(adapters)!={"supplier","authenticate","permit"}:
        raise ValueError("ADAPTER_CONTRACT_INVALID")
    return build_quote_app(catalog_root=config["catalog_root"],db_path=config["db_path"],
                           enabled=True,**adapters)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--check",required=True,help="absolute private runtime JSON path")
    args=parser.parse_args()
    try:
        print(json.dumps(preflight(args.check),sort_keys=True))
    except (OSError,ValueError,TypeError,SyntaxError,KeyError):
        print(json.dumps({"status":"HOLD_RUNTIME_CONFIG","adapter_executed":False,"live_requests":0}))
        return 2
    return 0

if __name__=="__main__":
    raise SystemExit(main())
