"""V90: pure, scope-bound projection of trusted multi-city BG staging.

Not an active publisher. No supplier requests, file writes or live activation.
Caller must read owner-only ledgers and the current official registry.
"""
from datetime import datetime,timedelta,timezone
from scripts.bg_scoped_evidence import (
    SCHEMA, MAX_RECORDS, build_record, validated_registry_scope, instant,
)
from scripts.catalog_property_identity import build_hotel_index, public_operator_name

from types import MappingProxyType

def _hotel_index(directory):
    hotels=build_hotel_index(directory)
    return MappingProxyType({
        str(h["id"]):(*hotels[str(h["id"])],public_operator_name(h.get("resort"))[:100])
        for h in directory["hotels"]})

def prepare_projector(directory):
    """One immutable validated directory snapshot for a local projection batch."""
    index=_hotel_index(directory)
    def prepared(staged,registry,*,now,diagnostics=None):
        return _project(staged,registry,lambda:index,now=now,diagnostics=diagnostics)
    return prepared

def project(staged,registry,directory,*,now,diagnostics=None):
    return _project(staged,registry,lambda:_hotel_index(directory),now=now,diagnostics=diagnostics)

def _project(staged,registry,get_hotels,*,now,diagnostics=None):
    """Return paired public rows/proofs, never internal source IDs or sessions."""
    if not isinstance(now,datetime) or now.tzinfo is None:
        raise ValueError("CLOCK_REQUIRED")
    now=now.astimezone(timezone.utc)
    if (not isinstance(staged,dict) or set(staged)!={"schema","classification","origin_id","country_id","records"}
        or staged["schema"]!=SCHEMA or staged["classification"]!="PRIVATE_ONLY_NOT_PUBLIC_OFFERS"
        or not isinstance(staged["records"],list) or len(staged["records"])>MAX_RECORDS):
        raise ValueError("SCOPED_LEDGER_INVALID")
    scope=validated_registry_scope(registry,staged["origin_id"],staged["country_id"],now)
    hotels=get_hotels()
    rows=[]; proofs=[]; seen=set()
    def count(key):
        if diagnostics is not None:
            diagnostics[key]=diagnostics.get(key,0)+1
    for raw in staged["records"]:
        count("records")
        if not isinstance(raw,dict) or set(raw)!={"preview","route","flight","price"}:
            raise ValueError("SCOPED_RECORD_INVALID")
        record=build_record(scope,raw["route"],raw["flight"],raw["preview"],raw["price"],now=now)
        if record is None:
            flight=raw["flight"]
            t=instant(flight.get("flight_checked_at_utc")) if isinstance(flight,dict) else None
            count("stale" if t is not None and now-t>timedelta(minutes=15) else "proof_invalid")
            continue
        p=record["preview"]; price=record["price"]; uid=p["id"]
        if uid in seen:
            raise ValueError("SCOPED_DUPLICATE_ID")
        seen.add(uid)
        try:
            day=datetime.strptime(p["depart_date"],"%Y-%m-%d").date()
        except (ValueError,TypeError):
            count("date_invalid")
            continue
        if not now.date()<=day<=now.date()+timedelta(days=730):
            count("date_invalid")
            continue
        hid=p["hotel_id"]
        if not isinstance(hid,str) or hid not in hotels or hotels[hid][1]!=scope.country:
            count("hotel_identity")
            continue
        if any(ord(c)<32 or c in "<>{}" for c in p["room"]):
            count("room_invalid")
            continue
        count("projected")
        rows.append({
            "id":uid,"hotel_id":hid,"hotel":hotels[hid][0],
            "country":scope.country,"origin":scope.origin,
            "resort":hotels[hid][2],
            "room":p["room"],"depart_date":p["depart_date"],"nights":p["nights"],
            "status":"REFERENCE_PRICE_LIST_ONLY",
            "price_reference_rub":price["price_total_rub"],
            "price_reference_party":"TWO_ADULTS",
            "price_source":"BG_EXACT_SELECTED_GREEN_BROWSER",
            "price_observed_at_utc":price["observed_at_utc"],
            "bookable":False,"quote_verified":False,"availability_verified":False,"flight_verified":False,
        })
        proofs.append({"preview_id":uid,"observed_at_utc":price["observed_at_utc"],
            "route_best_price_seen":True,"both_green_planes_seen":True})
    return rows,proofs
