"""V91: load trusted scoped staging and append paired fresh public evidence.

No provider I/O, no private data in output. Missing or invalid scoped state
must not interrupt the existing Irkutsk catalog. Only the local bot can write
the owner-only staging contract; a search registry alone never yields cards.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import re
import stat

from scripts.bg_scoped_public_projection import prepare_projector
from scripts.bg_scoped_evidence import MAX_BYTES, instant
from scripts.bot_visual_sidecar import MAX_PUBLIC_RECORDS, validate_public_feed

NAME = re.compile(r"([0-9]{7,20})-([0-9]{7,20})\.json\Z")
MAX_FILES = 1000
MAX_READ_BYTES = 64_000_000
MAX_LOCAL_WORKERS = 3

def private_json(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o077 or info.st_nlink != 1
            or not 2 <= info.st_size <= limit):
            raise ValueError("SCOPED_PRIVATE_FILE_UNSAFE")
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("SCOPED_PRIVATE_FILE_OVERSIZE")
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError("SCOPED_PRIVATE_JSON_INVALID")
    return obj, len(raw)

def private_directory(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
        or info.st_mode & 0o077):
        raise ValueError("SCOPED_PRIVATE_DIRECTORY_UNSAFE")

def extend(published, visual, directory, registry_path, staging_root, *, now):
    """Return feed, proof, exact admitted ID->scope map, and safe counters.

    Existing public records have priority. Non-Irkutsk rows enter only as
    complete row/proof pairs from V90, with a 30 second publication reserve.
    Invalid scope files are isolated; duplicate IDs never overwrite a row.
    """
    if not isinstance(now, datetime) or now.tzinfo is None:
        raise ValueError("CLOCK_REQUIRED")
    now = now.astimezone(timezone.utc)
    stats = {"status":"NO_STAGING", "files":0, "rejected":0, "added":0,
             "reasons":{}}
    reasons=Counter()
    if not validate_public_feed(visual, now=now):
        raise ValueError("LEGACY_VISUAL_INVALID")
    root = Path(staging_root)
    try:
        private_directory(root)
    except FileNotFoundError:
        return published, visual, {}, stats
    except (OSError, ValueError):
        stats["status"] = "STAGING_UNSAFE"
        return published, visual, {}, stats
    try:
        rp = Path(registry_path)
        private_directory(rp.parent)
        registry, _ = private_json(rp, 4_000_000)
        # Same freshness gate as validated_registry_scope: avoid opening
        # staging files if every scope is already blocked.
        seen=instant(registry.get("observed_at_utc"))
        if registry.get("source")!="BG_FLTX":
            stats.update(status="REGISTRY_HOLD",reasons={"REGISTRY_SOURCE":1})
            return published, visual, {}, stats
        if seen is None or not -timedelta(minutes=1)<=now-seen<=timedelta(days=1):
            stats.update(status="REGISTRY_HOLD",reasons={"REGISTRY_EXPIRED":1})
            return published, visual, {}, stats
        entries = []
        with os.scandir(root) as scan:
            for item in scan:
                if not NAME.fullmatch(item.name):
                    continue
                if len(entries) >= MAX_FILES:
                    raise ValueError("SCOPED_FILE_LIMIT")
                info = item.stat(follow_symlinks=False)
                entries.append((info.st_mtime_ns, item.name))
    except (OSError, ValueError, TypeError):
        stats["status"] = "REGISTRY_OR_STAGING_HOLD"
        return published, visual, {}, stats
    stats["status"] = "SCANNED"
    rows = list(published["previews"])
    proofs = list(visual["entries"])
    used = {r["id"] for r in rows} | {p["preview_id"] for p in proofs}
    admitted = {}
    remaining = MAX_READ_BYTES
    ordered=sorted(entries,reverse=True)
    if not ordered or len(proofs)>=MAX_PUBLIC_RECORDS or len(rows)>=60_000:
        return published, visual, {}, stats
    try:
        projector=prepare_projector(directory)
    except (ValueError,TypeError,KeyError,AttributeError):
        stats.update(status="DIRECTORY_IDENTITY_HOLD",reasons={"directory_invalid":1})
        return published, visual, {}, stats
    def read_project(job):
        name,limit=job
        size=limit  # Failed reads conservatively charge the reserved budget.
        try:
            staged,size=private_json(root/name,limit)
            if (staged.get("origin_id"),staged.get("country_id"))!=NAME.fullmatch(name).groups():
                raise ValueError("SCOPED_FILENAME_MISMATCH")
            detail={}
            candidates,evidence=projector(staged,registry,now=now,diagnostics=detail)
            if not staged["records"]:detail["empty_files"]=1
            if len(candidates)!=len(evidence):raise ValueError("SCOPED_PAIR_MISMATCH")
            return size,candidates,evidence,detail,None
        except (OSError,ValueError,TypeError,KeyError,AttributeError,StopIteration,RecursionError) as exc:
            code=str(exc) if isinstance(exc,ValueError) else ""
            reason=code if code in {"REGISTRY_EXPIRED","REGISTRY_SOURCE","REGISTRY_TRANSPORT",
                "SCOPED_FILENAME_MISMATCH","SCOPED_LEDGER_INVALID","SCOPED_PRIVATE_FILE_UNSAFE",
                "SCOPED_RECORD_INVALID","SCOPED_DUPLICATE_ID","SCOPED_PAIR_MISMATCH"} else "file_invalid"
            return size,[],[],{},reason

    cursor=0
    # Bounded parallel local reads and pure projections; merge only on the
    # caller thread in the original newest-first order. No supplier I/O.
    with ThreadPoolExecutor(max_workers=MAX_LOCAL_WORKERS) as pool:
        while cursor<len(ordered) and len(proofs)<MAX_PUBLIC_RECORDS and len(rows)<60_000:
            if remaining<2:
                stats["status"]="READ_BUDGET_REACHED"
                break
            count=min(MAX_LOCAL_WORKERS,len(ordered)-cursor,max(1,remaining//MAX_BYTES))
            limit=min(MAX_BYTES,remaining//count)
            jobs=[(name,limit) for _,name in ordered[cursor:cursor+count]]
            cursor+=count
            for size,candidates,evidence,detail,error in pool.map(read_project,jobs):
                remaining-=size
                stats["files"]+=1
                if error is not None:
                    reasons[error]+=1
                    stats["rejected"]+=1
                    continue
                reasons.update(detail)
                for row,proof in zip(candidates,evidence):
                    ident=row["id"]
                    seen=instant(proof["observed_at_utc"])
                    if ident in used:
                        reasons["duplicate"]+=1
                        continue
                    if (ident!=proof["preview_id"] or seen is None
                        or row["price_observed_at_utc"]!=proof["observed_at_utc"]):
                        reasons["pair_invalid"]+=1
                        continue
                    if not -30<=(now-seen).total_seconds()<=870:
                        reasons["publication_reserve"]+=1
                        continue
                    if len(proofs)>=MAX_PUBLIC_RECORDS or len(rows)>=60_000:
                        break
                    rows.append(row)
                    proofs.append(proof)
                    used.add(ident)
                    admitted[ident]=(row["origin"],row["country"])
    stats["reasons"]=dict(sorted(reasons.items()))
    if not admitted:
        return published, visual, {}, stats
    result_visual = {**visual, "entries": proofs}
    if not validate_public_feed(result_visual, now=now):
        stats["status"] = "SCOPED_FINAL_PROOF_HOLD"
        return published, visual, {}, stats
    stats["added"] = len(admitted)
    counts = Counter(r["country"] for r in rows)
    result = {**published, "previews":rows,
              "indicative_two_adult_rub_count":sum(
                  r.get("price_source") == "BG_EXACT_SELECTED_GREEN_BROWSER"
                  for r in rows)}
    if isinstance(published.get("countries_status"), list):
        result["countries_status"] = [
            {**x,"previews":counts.get(x.get("country"),0)} if isinstance(x,dict) else x
            for x in published["countries_status"]]
    return result, result_visual, admitted, stats
