"""Sanitized calendar discovery, never inventory or prices."""
from datetime import date,datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import re

TARGETS={"100420695633":"Абхазия","100410000047":"Египет","100410839865":"Индия",
"100410504525":"Индонезия","100410365967":"Мальдивы","100410510097":"Объединенные Арабские Эмираты",
"100410000050":"Россия","100431114060":"Сейшелы","100411293179":"Турция","100431114088":"Шри-Ланка"}
ORIGIN="100510397223"
CLASSIFICATION="SOURCE_CALENDAR_ONLY_NOT_OFFERS"
def stamp(s):
    if not isinstance(s,str):raise ValueError("STAMP")
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    if t.tzinfo is None:raise ValueError("STAMP")
    return t.astimezone(timezone.utc)

def project(x,cid,attempt,now):
    if (x.get("schema")!="jamaica.bg-api-calendar.v140" or x.get("classification")!=CLASSIFICATION
        or x.get("origin_id")!=ORIGIN or x.get("country_id")!=cid or cid not in TARGETS):
        raise ValueError("SCOPE")
    ts=stamp(x.get("observed_at_utc"))
    at=stamp(attempt.get("at"))
    if attempt.get("ok") is not True or not at<=ts<=now or ts-at>timedelta(minutes=10) or now-ts>timedelta(hours=2):
        raise ValueError("STALE_OR_UNLINKED")
    dates=x.get("dates"); lists=x.get("lists")
    if not isinstance(dates,list) or len(dates)>367 or not isinstance(lists,list) or len(lists)>25000:
        raise ValueError("SHAPE")
    def nights(ns):
        if not isinstance(ns,list) or not 1<=len(ns)<=180 or any(type(n) is not int or not 1<=n<=180 for n in ns) or len(set(ns))!=len(ns):
            raise ValueError("NIGHTS")
        return set(ns)
    clean={}
    for r in dates:
        d=r["date"]
        if not isinstance(d,str) or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}",d) or d in clean:
            raise ValueError("DATE")
        date.fromisoformat(d)
        clean[d]=nights(r["nights"])
    merged=defaultdict(set); seen=set()
    for r in lists:
        d=r["date"]; sid=r["id_price"]
        if d not in clean or not isinstance(sid,str) or not re.fullmatch(r"\d{7,25}",sid) or (d,sid) in seen:
            raise ValueError("LIST_SCOPE")
        seen.add((d,sid));merged[d].update(nights(r["nights"]))
    if dict(merged)!=clean or type(x.get("accepted_lists")) is not int or x["accepted_lists"]!=len(lists):
        raise ValueError("LIST_MISMATCH")
    today=now.astimezone(ZoneInfo("Asia/Irkutsk")).date()
    rows=[{"date":d,"nights":sorted(n for n in ns if n>=3)}
          for d,ns in sorted(clean.items()) if today<date.fromisoformat(d)<=today+timedelta(days=366)]
    return {"country":TARGETS[cid],"observed_at_utc":ts.isoformat(),
            "dates":[r for r in rows if r["nights"]]}

def collect(state_path,directory,read,now,*,diagnostics=None):
    out={"classification":CLASSIFICATION,"origin":"Иркутск","countries":[]}
    reasons={}
    pending={}
    try:
        state=read(state_path,1_000_000)
        attempts=state["v140_calendar_attempts"]
        if state.get("schema")!="jamaica.site-bot.v1" or not isinstance(attempts,dict):
            raise ValueError("STATE_SCHEMA")
        known={x.get("name") for x in directory["countries"] if isinstance(x,dict)}
        jobs=[]
        for cid,name in TARGETS.items():
            if name not in known:
                reasons[name]="NOT_IN_DIRECTORY";continue
            attempt=attempts.get(cid)
            if not isinstance(attempt,dict):
                reasons[name]="NO_ATTEMPT";continue
            if attempt.get("ok") is not True:
                reasons[name]="ATTEMPT_NOT_SUCCESSFUL";continue
            # An observation can follow its reserved attempt by at most
            # ten minutes. Beyond 130 minutes no linked calendar can be
            # fresh, regardless of the file contents. Avoid reading it.
            try:
                at=stamp(attempt.get("at"))
                if at>now:raise ValueError("STAMP")
                if now-at>timedelta(minutes=130):
                    reasons[name]="STALE_OR_UNLINKED";continue
            except (ValueError,TypeError,OverflowError):
                reasons[name]="STAMP";continue
            jobs.append((cid,name,dict(attempt)))

        def read_calendar(job):
            cid,name,attempt=job
            try:
                row=project(read(state_path.parent/f"api-calendar-v140-{cid}.json",8_000_000),cid,attempt,now)
                return cid,name,"FRESH" if row["dates"] else "NO_FUTURE_DATES",row
            except FileNotFoundError:return cid,name,"MISSING_CALENDAR",None
            except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError) as exc:
                code=str(exc) if isinstance(exc,ValueError) else ""
                reason=code if code in {"SCOPE","STAMP","STALE_OR_UNLINKED","SHAPE","NIGHTS","DATE","LIST_SCOPE","LIST_MISMATCH"} else "INVALID_CALENDAR"
                return cid,name,reason,None

        # Parallel local reads only. No supplier calls, no writes or new
        # operator sessions. Three workers bound raw in-flight reads to 24 MB.
        # executor.map preserves target order irrespective of completion order.
        if jobs:
            with ThreadPoolExecutor(max_workers=min(3,len(jobs))) as pool:
                for cid,name,reason,row in pool.map(read_calendar,jobs):
                    reasons[name]=reason
                    if reason=="FRESH":pending[cid]=row
        # A change to one country's attempt invalidates only that country's
        # projection. Still fail closed if the state cannot be verified.
        latest=read(state_path,1_000_000)
        current=latest.get("v140_calendar_attempts")
        if latest.get("schema")!="jamaica.site-bot.v1" or not isinstance(current,dict):
            raise ValueError("STATE_SCHEMA")
        for cid,row in pending.items():
            if current.get(cid)==attempts.get(cid):
                out["countries"].append(row)
            else:reasons[TARGETS[cid]]="ATTEMPT_CHANGED"
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        out["countries"]=[]
        reasons={name:"STATE_OR_DIRECTORY_HOLD" for name in TARGETS.values()}
    if diagnostics is not None:
        diagnostics.update(reasons)
    return out
