"""Automatic offline projection of explicitly authorized BG exports.
No bot import, network, service control, Git operation, or production write.
The owner must establish export provenance/redistribution rights separately.
"""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
from scripts.bg_origin_scope import Scope, IRKUTSK_ID
from scripts.bg_registry_health import registry_health
from scripts.bg_scoped_evidence import instant
from scripts.bg_scoped_publisher_bridge import extend, private_json, private_directory
from scripts.bot_visual_sidecar import empty_public, validate_public_feed
from scripts.catalog_property_identity import build_hotel_index, public_operator_name
from backend.bg_route_first_visual_gate import route_first_pair_matches
from scripts.trusted_bot_receipt_sink import ROUTE_KEYS, FLIGHT_KEYS

LEGACY_FILES=(
    ("private-site-exact-source.json","jamaica.bg-site-exact-source.v1",20_000_000),
    ("private-bg-route-first-receipts.json","jamaica.bg-bot-private-receipts.v1",40_000_000),
    ("private-site-bot-dom-prices.json","jamaica.bg-site-dom-prices.v1",5_000_000),
)
MAX_RECORDS=10000
PRICE_KEYS={"preview_id","source_price_list_id","browser_session_digest","observed_at_utc","price_total_rub"}

def records(root,name,schema,limit):
    obj,_=private_json(root/name,limit)
    if set(obj)!={"schema","records"} or obj["schema"]!=schema or not isinstance(obj["records"],list) or len(obj["records"])>MAX_RECORDS:
        raise ValueError("EXPORT_SCHEMA")
    return obj["records"]

def unique_index(rows,key):
    index={}
    conflicts=set()
    for row in rows:
        if not isinstance(row,dict):continue
        ident=key(row)
        if not isinstance(ident,str):continue
        if ident in index and row!=index[ident]:conflicts.add(ident)
        index[ident]=row
    for ident in conflicts:index.pop(ident,None)
    return index

def legacy(root,directory,registry,now):
    sources,receipts,prices=[records(root,*spec) for spec in LEGACY_FILES]
    sources=unique_index(sources,lambda r:r.get("preview",{}).get("id") if isinstance(r.get("preview"),dict) else None)
    receipts=unique_index(receipts,lambda r:r.get("preview_id"))
    prices=unique_index(prices,lambda r:r.get("preview_id"))
    scopes={p["country"]:Scope(p["origin_id"],p["origin"],p["country_id"],p["country"])
            for p in registry["pairs"] if p["origin_id"]==IRKUTSK_ID}
    hotels=build_hotel_index(directory)
    resorts={str(h["id"]):public_operator_name(h.get("resort"))[:100] for h in directory["hotels"]}
    rows=[];proofs=[]
    for ident,rec in sources.items():
        if set(rec)!={"preview","source_price_list_id","observed_at_utc"}:continue
        p=rec["preview"];receipt=receipts.get(ident);price=prices.get(ident)
        if not receipt or set(receipt)!={"preview_id","route","flight"} or not price or set(price)!=PRICE_KEYS:continue
        r,f=receipt["route"],receipt["flight"]
        if not isinstance(r,dict) or not isinstance(f,dict) or set(r)!=ROUTE_KEYS or set(f)!=FLIGHT_KEYS:continue
        scope=scopes.get(p.get("country")) if isinstance(p.get("country"),str) else None
        if not scope or p.get("origin")!="Иркутск" or p.get("status")!="REFERENCE_PRICE_LIST_ONLY":continue
        if any(p.get(k) is not False for k in ("bookable","quote_verified","availability_verified","flight_verified")):continue
        hid,day,n,room=(p.get(k) for k in ("hotel_id","depart_date","nights","room"))
        if not isinstance(hid,str) or hotels.get(hid)!=(p.get("hotel"),scope.country):continue
        if not isinstance(day,str) or type(n) is not int or not 3<=n<=180 or not isinstance(room,str) or not 1<=len(room)<=300 or any(ord(c)<32 or c in "<>{}" for c in room):continue
        try:
            d=date.fromisoformat(day)
            if d.isoformat()!=day or not now.date()<=d<=now.date()+timedelta(days=730):continue
            if ident!=scope.preview_id(hid,day,n,room):continue
        except (ValueError,TypeError):continue
        if r.get("source_route_id")!=scope.country_id or not route_first_pair_matches(r,f,p,now=now):continue
        when=f["flight_checked_at_utc"];seen=instant(when)
        if seen is None or not -30<=(now-seen).total_seconds()<=870:continue
        if rec["observed_at_utc"]!=when or price["observed_at_utc"]!=when or rec["source_price_list_id"]!=r["source_price_list_id"] or price["source_price_list_id"]!=r["source_price_list_id"] or price["browser_session_digest"]!=r["browser_session_digest"]:continue
        amount=price["price_total_rub"]
        if type(amount) is not int or not 1000<=amount<=10_000_000:continue
        rows.append(dict(id=ident,hotel_id=hid,hotel=hotels[hid][0],country=scope.country,origin=scope.origin,
            resort=resorts[hid],room=room,depart_date=day,nights=n,status="REFERENCE_PRICE_LIST_ONLY",
            price_reference_rub=amount,price_reference_party="TWO_ADULTS",price_source="BG_EXACT_SELECTED_GREEN_BROWSER",
            price_observed_at_utc=when,bookable=False,quote_verified=False,availability_verified=False,flight_verified=False))
        proofs.append(dict(preview_id=ident,observed_at_utc=when,route_best_price_seen=True,both_green_planes_seen=True))
    return rows,proofs

def project(root,directory,registry_path,*,now):
    if not isinstance(now,datetime) or now.tzinfo is None:raise ValueError("CLOCK")
    now=now.astimezone(timezone.utc)
    root=Path(root);registry_path=Path(registry_path)
    private_directory(root)
    private_directory(registry_path.parent)
    registry,_=private_json(registry_path,4_000_000)
    health=registry_health(registry,now)
    if health["status"]!="CURRENT":raise ValueError("REGISTRY_NOT_CURRENT")
    stamp=instant(directory.get("updated_at_utc"))
    if directory.get("schema")!="jamaica.destination-directory.v1" or stamp is None or not -timedelta(seconds=30)<=now-stamp<=timedelta(days=7):raise ValueError("DIRECTORY_NOT_CURRENT")
    if not isinstance(directory.get("hotels"),list) or not 1<=len(directory["hotels"])<=120000:raise ValueError("DIRECTORY_SIZE")
    build_hotel_index(directory)
    rows=[];proofs=[];legacy_status="VALIDATED"
    try:rows,proofs=legacy(root,directory,registry,now)
    except FileNotFoundError:legacy_status="EXPORT_MISSING"
    except (ValueError,OSError,TypeError,KeyError,AttributeError,RecursionError):legacy_status="EXPORT_HOLD"
    base={"schema":"jamaica.tour-previews.v1","bookable":False,"quote_verified":False,
          "availability_verified":False,"previews":rows}
    visual={**empty_public(),"entries":proofs}
    feed,proof,_,stats=extend(base,visual,directory,registry_path,root/"private-bg-scoped-staging",now=now)
    if not validate_public_feed(proof,now=now) or len(feed["previews"])!=len(proof["entries"]):raise ValueError("FINAL_PAIR")
    lookup={x["preview_id"]:x for x in proof["entries"]}
    for row in feed["previews"]:
        if row["id"] not in lookup or row["price_observed_at_utc"]!=lookup[row["id"]]["observed_at_utc"]:raise ValueError("FINAL_PAIR")
    return {"schema":"jamaica.website-bg-projection.v1","classification":"PRIVATE_CANDIDATE_NOT_PUBLICATION_AUTHORIZATION",
        "generated_at_utc":now.isoformat(),
        "source_valid_until_utc":min(instant(registry["observed_at_utc"])+timedelta(days=1),stamp+timedelta(days=7)).isoformat(),
        "legacy_status":legacy_status,"legacy_rows":len(rows),
        "scoped":stats,"candidate_rows":len(feed["previews"]),"provider_requests":0,
        "production_changed":False,"publication_allowed":False,"booking_allowed":False,
        "feed":feed,"proof":proof}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--export-dir",required=True,type=Path)
    p.add_argument("--registry",required=True,type=Path)
    p.add_argument("--directory",required=True,type=Path)
    p.add_argument("--candidate",action="store_true",help="Print private candidate instead of aggregate report")
    a=p.parse_args()
    try:
        with a.directory.open("rb") as stream:raw=stream.read(24_000_001)
        if len(raw)>24_000_000:raise ValueError("DIRECTORY_SIZE")
        directory=json.loads(raw)
        result=project(a.export_dir,directory,a.registry,now=datetime.now(timezone.utc))
        if not a.candidate:
            result={k:v for k,v in result.items() if k not in ("feed","proof")}
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (ValueError,OSError,TypeError,KeyError,AttributeError,OverflowError,RecursionError) as exc:
        safe={"REGISTRY_NOT_CURRENT","DIRECTORY_NOT_CURRENT","DIRECTORY_SIZE","FINAL_PAIR"}
        reason=str(exc) if type(exc) is ValueError and str(exc) in safe else "INPUT_OR_PERMISSIONS_REVIEW"
        print(json.dumps({"status":"HOLD_INPUT_REVIEW","reason":reason,"provider_requests":0,"publication_allowed":False}))
        return 2
    return 0

if __name__=="__main__":raise SystemExit(main())
